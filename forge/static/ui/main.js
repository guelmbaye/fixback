import {view, invokeRemote} from '@forge/bridge';
const issue=document.querySelector('#issue'), result=document.querySelector('#result'), button=document.querySelector('#run');
let key;
try {
  await view.theme.enable();
} catch { /* Theme availability is not a probe requirement. */ }
try {
  const ctx=await view.getContext();
  key=ctx.extension?.issue?.key;
  issue.textContent=key?`Work item: ${key}`:'No Jira issue context';
  button.disabled=!key;
} catch { issue.textContent='Jira context unavailable'; }
button.addEventListener('click',async()=>{
  button.disabled=true; result.textContent='Checking permissions and visible links…';
  try {
    const response=await invokeRemote({path:'/probe',method:'POST',body:{issueKey:key}});
    result.textContent=JSON.stringify(response.body ?? {status:response.status},null,2);
  } catch {result.textContent='Probe blocked or unavailable. Check Forge and remote configuration.';}
  finally {button.disabled=false;}
});
