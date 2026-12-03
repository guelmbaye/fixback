# FIXBACK Gate 0 — native feasibility probe (v0.0.1)

**LOCAL_PASS only. Native G0a/G0b/G0c are BLOCKED until run on a real development site.** Use only synthetic test work items. No customer messages, no issue writes, no model inference, no READY decisions. This is a probe, not the MVP. The UI is vanilla JavaScript for minimal setup; React, PostgreSQL/RLS, lifecycle integration, comprehensive discovery, the decision engine and MCP are later work. SQLite stores minimal task IDs for this single development instance. Delete its development volume after the experiment. Do not deploy to real customer sites.

## 1. Windows local verification
From the extracted `fixback_gate0` directory:

```powershell
py -3 tools/verify_package.py
py -3.12 -m venv .venv
$PY = '.\.venv\Scripts\python.exe'
& $PY -m pip install -r remote/requirements-dev.txt
& $PY -m pip check
& $PY -m pytest remote/tests -q --junitxml=evidence/user-local-pytest.xml
```

Expected: 20 passed. The tests sign synthetic FITs with a locally generated RSA key; API responses are simulated. No Atlassian credentials are needed. No production auth bypass or fake API switch exists in the server.

## 2. Atlassian preparation
- Obtain a Codegeist development site (Jira, Jira Service Management and Rovo), use a test site admin who is also an app contributor. Create synthetic Jira software issue and JSM request; link them through the standard Jira issue link. Give the test user JSM agent permissions. Create a fix version, attach it to the software issue, and release it. This is not proof of customer deployment.
- Use Node 22 LTS and current Forge CLI (at least 13.3 for connector deployment approval). Install from PowerShell: `npm install -g @forge/cli@latest`; `forge --version`; `forge login` (follow interactive instructions, never paste credentials into a chat). Review official docs and capture exact installed versions.
- Register once from `forge/`: `forge register`. It replaces the placeholder ID. Copy the full generated `app.id` ARI to the remote configuration. Never re-register an existing test app accidentally.
- Replace `https://replace-me.invalid` in `forge/manifest.yml` with your own public HTTPS origin, e.g. a subdomain you configure for FIXBACK (not provisioned by this package). Retain `read:app-user-token` and read-only Jira/JSM scopes; no system-token or write scopes.
- Install UI packages from `forge/static/ui`: `npm install --save-exact @forge/bridge`; `npm install --save-dev --save-exact vite`; `npm run build`. Capture resulting lockfile and exact versions. Initial versions are resolved on your machine because npm/Forge were not exercised here.

## 3. Remote deployment (VPS/Plesk)
Copy the package to a private folder on a Docker-capable VPS. Set `FORGE_APP_ID` to the real registered ARI; never include Atlassian OAuth tokens in `.env`. In the VPS shell from the package root:

```bash
export FORGE_APP_ID='ari:cloud:ecosystem::app/REPLACE-WITH-REGISTERED-UUID'
docker compose -f ops/compose.yml up -d --build
curl --fail http://127.0.0.1:8765/health
```

Configure an HTTPS reverse proxy on your chosen subdomain forwarding `/health`, `/probe`, `/a2a/json-rpc` to `http://127.0.0.1:8765`. Preserve Authorization and x-forge-oauth-user headers. Set request body limit 128 KiB, timeout at least 50s, rate limits, TLS certificate; do not expose the container port or log request bodies/headers. Public `/health` reports only version/mode/configured. Verify public HTTPS health, then POST to `/probe` without authentication and expect HTTP 401 (once configured). Use only a private development tenant; do not expose to third-party installations yet. No API token needs to be sent to the remote.

## 4. Deploy Forge and test G0a
From `forge/` after registration, UI build and remote configuration:

```powershell
forge lint
forge deploy --environment development
forge install --environment development
```

Select Jira and your development site when prompted. If already installed and scopes changed, use `forge install --upgrade --environment development`. Capture CLI output without credentials. Open software work item; find FIXBACK in the issue panel (may require clicking app icon). Click **Inspect linked requests**. Expected: status, verified JSM request key, release metadata, `decision: NOT_EVALUATED`. The probe inspects up to 10 visible direct linked IDs and 10 versions only. Inaccessible/non-JSM links are ambiguous, flagged partial, not assumed resolved. Links not visible to the user cannot be counted. No global completeness claim or release-to-deployment inference.

## 5. G0b — real agent assignment
Assign that same synthetic software work item to FIXBACK via Jira assignee selector. A real `SendMessage` with `ISSUE_ASSIGNMENT` and structured issue ID is required. The service uses the user token to verify `/myself`, read the issue and inspect its visible linked requests. It returns a synchronous terminal A2A Task with a neutral message (no restricted customer details in shared Jira artifacts). Capture the visible Jira result and task ID if accessible through platform diagnostics. The implementation supports GetTask and returns not-cancelable for an already completed task; asynchronous active cancellation, chat, follow-up and streaming are deferred. If assignment fails, inspect Forge developer console metrics and redacted remote logs. Non-production invoking users may need to be app contributors. No simulated invocation qualifies as a native pass.

## 6. G0c — permission checks and evidence
- Use a second test user without access to the linked JSM request: UI should show partial/no verified request for that record, never expose its contents. Remove access to the software issue itself and repeat: request must fail. Re-test after revocation. If available, test a second install and task ID isolation through controlled native diagnostics; do not use customer tenants.
- Verify real user token presence and FIT validation by successful native call; missing token must fail, no system fallback. Test the negative controls in local suite; these alone are not proof of real platform enforcement. Do not collect raw headers or tokens.
- Duplicate delivery is covered locally using same message ID; native repeat assignment may produce a new message ID and is not proof of retransmission. Cancellation of active work is outside this synchronous probe.
- Fill `evidence/native-checklist.md` with PASS/FAIL/BLOCKED and sanitized screenshot/CLI references. Do not mark G0 complete if a required check remains blocked. Record exact versions, site products, app version and commit.

## 7. Known limits / decisions
No live Forge install, dependency resolution for npm, real JWKS retrieval, native API calls, Plesk deployment, lifecycle/uninstall event or PostgreSQL migration was executed in the authoring environment. The manifest follows current official references but must pass real `forge lint`. JWT verifier pins RS256 and production Atlassian Jira API host; if a legitimate native FIT differs, inspect documented claims/keys without logging secrets and revise safely, never disable signature/issuer/audience validation. The body is untrusted: assignment actor is checked against `/myself`, issue authorization is evaluated on each request, message text is ignored, no write routes. This dev-only probe does not yet establish production connector-origin binding, full lifecycle isolation, quotas, retention automation or durable task orchestration. Read-only authorization and synthetic data restrict risk. SQLite task metadata is bound to installation and actor; migrate to PostgreSQL before broader use. To reset synthetic data: stop Compose, then remove the named Gate 0 volume with `docker compose -f ops/compose.yml down -v` (destructive to this test ledger only).

## Sources
- https://developer.atlassian.com/platform/forge/remote-agents-in-jira/
- https://developer.atlassian.com/platform/forge/manifest-reference/modules/rovo-agent-connector/
- https://developer.atlassian.com/platform/forge/remote/essentials/
- https://developer.atlassian.com/platform/forge/apis-reference/ui-api-bridge/invokeRemote/
- https://developer.atlassian.com/platform/forge/remote/calling-product-apis/
- https://developer.atlassian.com/platform/forge/cli-reference/register/
- https://developer.atlassian.com/platform/forge/cli-reference/install/
