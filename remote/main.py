"""Read-only Gate 0 probe. No production customer data or write actions."""
import hashlib, json, os, re, sqlite3, time, uuid
from datetime import datetime, timezone
from contextlib import closing
from pathlib import Path
import httpx, jwt
from fastapi import FastAPI, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

JWKS = 'https://forge.cdn.prod.atlassian-dev.net/.well-known/jwks.json'
ISSUER = 'forge/invocation-token'
ISSUE = re.compile(r'(?:[0-9]{1,20}|[A-Z][A-Z0-9_]{0,30}-[0-9]{1,20})\Z')
BASE = re.compile(r'https://api\.atlassian\.com/ex/jira/[0-9a-fA-F-]{36}\Z')
APP_ID = re.compile(r'ari:cloud:ecosystem::app/[0-9a-fA-F-]{36}\Z')
MAX_LINKS = 10

def validate_fit(raw, app_id, key):
    claims = jwt.decode(raw, key, algorithms=['RS256'], audience=app_id, issuer=ISSUER,
                        options={'require':['exp','iat','iss','aud']})
    app = claims.get('app', {})
    if app.get('id') != app_id: raise ValueError('app mismatch')
    installation = app.get('installationId') or app.get('installation',{}).get('id')
    base = app.get('apiBaseUrl','')
    if not isinstance(installation,str) or not installation.startswith('ari:cloud:ecosystem::installation/') or not BASE.fullmatch(base):
        raise ValueError('invalid context')
    return claims, installation, base

def production_verify(raw, app_id):
    key = jwt.PyJWKClient(JWKS, timeout=5).get_signing_key_from_jwt(raw).key
    return validate_fit(raw,app_id,key)

class Jira:
    def __init__(self, base, token):
        self.base, self.token = base, token
        self.deadline = time.monotonic()+28
    def get(self, path, params=None):
        remaining = self.deadline-time.monotonic()
        if remaining <= 0: raise HTTPException(503,'UPSTREAM_BUDGET_EXHAUSTED')
        try:
            r = httpx.get(self.base+path, params=params, headers={'Authorization':'Bearer '+self.token,'Accept':'application/json'}, timeout=min(4,remaining), follow_redirects=False)
        except httpx.HTTPError: raise HTTPException(503,'UPSTREAM_UNAVAILABLE')
        if r.status_code in (401,403,404): raise HTTPException(r.status_code,'RESOURCE_UNAVAILABLE')
        if r.status_code != 200: raise HTTPException(503,'UPSTREAM_UNAVAILABLE')
        try: return r.json()
        except ValueError: raise HTTPException(503,'UPSTREAM_INVALID')
    def actor(self):
        actor = self.get('/rest/api/3/myself').get('accountId')
        if not isinstance(actor,str) or not actor: raise HTTPException(403,'ACTOR_UNVERIFIED')
        return actor
    def inspect(self, key):
        if not isinstance(key,str) or not ISSUE.fullmatch(key): raise HTTPException(400,'INVALID_ISSUE')
        record = self.get('/rest/api/3/issue/'+key, {'fields':'status,issuelinks,fixVersions'})
        fields=record.get('fields',{})
        links=fields.get('issuelinks'); versions=fields.get('fixVersions')
        if not isinstance(links,list) or not isinstance(versions,list): raise HTTPException(503,'INCOMPLETE_JIRA_FIELDS')
        ids = set(); malformed = False
        for link in links:
            for direction in ('inwardIssue','outwardIssue'):
                linked=link.get(direction)
                if linked is not None:
                    val=linked.get('id','')
                    if isinstance(val,str) and ISSUE.fullmatch(val): ids.add(val)
                    else: malformed=True
        verified=[]; unknown=0
        for val in sorted(ids)[:MAX_LINKS]:
            try:
                item=self.get('/rest/servicedeskapi/request/'+val)
                verified.append({'issueKey':item.get('issueKey', 'verified request')})
            except HTTPException as e:
                if e.status_code not in (403,404): raise
                unknown+=1
        release=[]
        for v in versions[:MAX_LINKS]:
            vid=v.get('id','')
            if not isinstance(vid,str) or not vid.isdigit(): malformed=True; continue
            try:
                rv=self.get('/rest/api/3/version/'+vid)
                release.append({'id':vid,'released':rv.get('released') is True})
            except HTTPException as e:
                if e.status_code not in (403,404): raise
                malformed=True
        return {'issueKey':record.get('key',key),'status':fields.get('status',{}).get('name'),
                'verifiedJsm':verified,'unclassifiedLinks':unknown,'versions':release,
                'readScope':'visible direct links only','partial':bool(unknown or malformed or len(ids)>MAX_LINKS or len(versions)>MAX_LINKS),
                'decision':'NOT_EVALUATED','note':'Release publication is not customer availability. Gate 0 is read-only.'}

class Ledger:
    # Gate 0 only: durable probe IDs, no ticket bodies, OAuth tokens or customer evidence.
    def __init__(self,path): self.path=path
    def connect(self):
        Path(self.path).parent.mkdir(parents=True,exist_ok=True)
        c=sqlite3.connect(self.path,timeout=5)
        c.execute('CREATE TABLE IF NOT EXISTS tasks (tenant TEXT, actor TEXT, mid TEXT, id TEXT, ctx TEXT, issue TEXT, stamp TEXT, PRIMARY KEY(tenant,actor,mid), UNIQUE(tenant,actor,id))')
        return c
    def create(self,tenant,actor,mid,issue):
        with closing(self.connect()) as c, c:
            c.execute('INSERT OR IGNORE INTO tasks VALUES (?,?,?,?,?,?,?)',(tenant,actor,mid,str(uuid.uuid4()),str(uuid.uuid4()),issue,datetime.now(timezone.utc).isoformat()))
            row=c.execute('SELECT id,ctx,issue,stamp FROM tasks WHERE tenant=? AND actor=? AND mid=?',(tenant,actor,mid)).fetchone()
            if row[2]!=issue: raise HTTPException(409,'MESSAGE_CONFLICT')
            return row
    def get(self,tenant,actor,tid):
        with closing(self.connect()) as c, c: return c.execute('SELECT id,ctx,issue,stamp FROM tasks WHERE tenant=? AND actor=? AND id=?',(tenant,actor,tid)).fetchone()

def task(row):
    tid,ctx,_,stamp=row
    return {'id':tid,'contextId':ctx,'status':{'state':'TASK_STATE_COMPLETED','timestamp':stamp,'message':{'role':'ROLE_AGENT','messageId':str(uuid.uuid5(uuid.NAMESPACE_URL,tid)),'taskId':tid,'contextId':ctx,'parts':[{'text':'FIXBACK Gate 0: authorized Jira read completed. Open the FIXBACK panel to inspect visible linked requests. Customer availability has not been evaluated.'}]}}}

def create_app(verify=production_verify, jira_factory=Jira, db_path=None, app_id=None):
    app=FastAPI(title='FIXBACK Gate 0',docs_url=None,redoc_url=None,openapi_url=None)
    ledger=Ledger(db_path or os.getenv('FIXBACK_DB','data/gate0.sqlite'))
    def auth(req):
        configured=app_id or os.getenv('FORGE_APP_ID','')
        if not APP_ID.fullmatch(configured): raise HTTPException(503,'APP_NOT_CONFIGURED')
        header=req.headers.get('authorization','')
        if not header.startswith('Bearer '): raise HTTPException(401,'FIT_REQUIRED')
        try: claims,tenant,base=verify(header[7:],configured)
        except Exception: raise HTTPException(401,'FIT_INVALID')
        token=req.headers.get('x-forge-oauth-user')
        if not token: raise HTTPException(403,'USER_TOKEN_REQUIRED')
        jira=jira_factory(base,token)
        actor=jira.actor()
        if claims.get('principal') and claims['principal']!=actor: raise HTTPException(403,'ACTOR_MISMATCH')
        return tenant,actor,jira
    @app.get('/health')
    def health(): return {'service':'fixback','version':'0.0.1','mode':'read-only','configured':bool(APP_ID.fullmatch(app_id or os.getenv('FORGE_APP_ID','')))}
    @app.post('/probe')
    async def probe(req:Request):
        tenant,actor,jira=await run_in_threadpool(auth,req)
        try: body=await req.json()
        except ValueError: raise HTTPException(400,'INVALID_JSON')
        if not isinstance(body,dict): raise HTTPException(400,'INVALID_BODY')
        return await run_in_threadpool(jira.inspect,body.get('issueKey'))
    @app.post('/a2a/json-rpc')
    async def rpc(req:Request):
        tenant,actor,jira=await run_in_threadpool(auth,req)
        try: body=await req.json()
        except ValueError: return {'jsonrpc':'2.0','id':None,'error':{'code':-32700,'message':'Parse error'}}
        rid=body.get('id') if isinstance(body,dict) else None
        def error(code,msg): return {'jsonrpc':'2.0','id':rid,'error':{'code':code,'message':msg}}
        def result(data): return {'jsonrpc':'2.0','id':rid,'result':data}
        if not isinstance(body,dict) or body.get('jsonrpc')!='2.0' or rid is None: return error(-32600,'Invalid request')
        p=body.get('params',{}); method=body.get('method')
        if not isinstance(p,dict): return error(-32602,'Invalid params')
        if method=='SendMessage':
            m=p.get('message');
            if not isinstance(m,dict) or m.get('role')!='ROLE_USER' or not isinstance(m.get('parts'),list): return error(-32602,'Invalid message')
            mid=m.get('messageId'); data=[v['data'] for v in m['parts'] if isinstance(v,dict) and isinstance(v.get('data'),dict)]
            if not isinstance(mid,str) or not mid or len(mid)>200 or len(data)!=1: return error(-32602,'Gate 0 requires an initial work item invocation')
            d=data[0]; issue=d.get('issue')
            if d.get('userAccountId')!=actor: return error(-32602,'Actor mismatch')
            if d.get('invocationType')!='ISSUE_ASSIGNMENT' or not isinstance(issue,dict): return error(-32602,'Only assignment supported in Gate 0')
            key=issue.get('id'); await run_in_threadpool(jira.inspect,key)
            row=ledger.create(tenant,actor,mid,key)
            return result({'task':task(row)})
        if method in ('GetTask','CancelTask'):
            tid=p.get('id');
            if not isinstance(tid,str) or len(tid)>100: return error(-32602,'Invalid task ID')
            row=ledger.get(tenant,actor,tid)
            if not row: return error(-32001,'Task not found')
            await run_in_threadpool(jira.inspect,row[2]) # fresh permission check, no cached customer data
            if method=='CancelTask': return error(-32002,'Task already completed')
            return result(task(row))
        return error(-32601,'Method not found')
    return app

app=create_app()
