/** Real headless Chrome + authenticated console/API + isolated SQLite. No interception. */
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdtemp,readFile,writeFile,rm,mkdir} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const python=process.argv[2],work=process.argv[3];
assert(python&&work,'Supply the actual Python interpreter and an external work directory');
assert(!path.resolve(work).startsWith(root+path.sep),'Browser data must stay outside source');
await mkdir(work,{recursive:true});
const tmp=await mkdtemp(path.join(work,'browser-'));
const pause=ms=>new Promise(r=>setTimeout(r,ms));
const py=`
import sys,json,threading,socket,time
from pathlib import Path
r=Path(sys.argv[1]);w=Path(sys.argv[2]);sys.path[:0]=[str(r/'metamemory/src'),str(r/'metamemory'),str(r)]
import bootstrap,uvicorn
from metamemory.config import MetaMemoryConfig,StorageConfig
from api.app import create_app
from metamemory_console.server import serve
c=bootstrap.build_composition(config=MetaMemoryConfig(storage=StorageConfig(data_dir=str(w/'data'))))
keys={name:c['keys'].create('qa-'+name,'personal',name,role='admin') for name in ('alice','bob','carol')}
c['worker'].start()
keys['alice-agent']=c['keys'].create('qa-alice','personal','alice-agent',role='agent',owner_actor='alice')
s=socket.socket();s.bind(('127.0.0.1',0));port=s.getsockname()[1]
a=uvicorn.Server(uvicorn.Config(create_app(c),log_level='critical'));t=threading.Thread(target=a.run,kwargs={'sockets':[s]},daemon=True);t.start()
end=time.monotonic()+5
while not a.started and time.monotonic()<end:time.sleep(.02)
assert a.started
console=serve(port=0,api_url='http://127.0.0.1:'+str(port))
print(json.dumps({'url':'http://127.0.0.1:'+str(console.server_port)+'/social','keys':keys,'agent_key_id':__import__('hashlib').sha256(keys['alice-agent'].encode()).hexdigest()}),flush=True)
try:console.serve_forever()
except KeyboardInterrupt:pass
finally:
 console.server_close();a.should_exit=True;t.join(timeout=5);s.close();bootstrap.close_composition(c)
`;
let server,chrome,ws;const checks=[];const pending=new Map();let id=0;
try {
 server=spawn(python,['-u','-c',py,root,tmp],{stdio:['ignore','pipe','pipe'],env:{...process.env,PYTHONDONTWRITEBYTECODE:'1'}});
 let serverErrors='';server.stderr.on('data',b=>serverErrors+=b.toString());
 const ready=await new Promise((resolve,reject)=>{let buf='';const timer=setTimeout(()=>reject(new Error('Preview startup timed out: '+serverErrors)),15000);server.stdout.on('data',b=>{buf+=b;const n=buf.indexOf('\n');if(n>=0){clearTimeout(timer);try{resolve(JSON.parse(buf.slice(0,n)))}catch(e){reject(e)}}});server.on('exit',code=>{clearTimeout(timer);reject(new Error('Preview exited '+code+': '+serverErrors))});});
 const profile=path.join(tmp,'chrome');
 chrome=spawn(process.env.MM_CHROME||'google-chrome',['--headless=new','--no-sandbox','--disable-gpu','--disable-dev-shm-usage','--disable-background-networking','--disable-component-update','--disable-sync','--disable-extensions','--no-first-run','--no-default-browser-check','--remote-debugging-address=127.0.0.1','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{stdio:'ignore'});
 chrome.on('error',error=>{console.error('Chrome could not start: '+error.message)});
 let portFile;for(let n=0;n<150;n++){try{portFile=await readFile(path.join(profile,'DevToolsActivePort'),'utf8');break;}catch{} await pause(50);}
 assert(portFile,'Chrome did not expose a local debugging endpoint');
 const [port,endpoint]=portFile.trim().split('\n');ws=new WebSocket('ws://127.0.0.1:'+port+endpoint);
 await new Promise((resolve,reject)=>{ws.addEventListener('open',resolve,{once:true});ws.addEventListener('error',reject,{once:true});});
 ws.addEventListener('message',event=>{const m=JSON.parse(event.data);if(pending.has(m.id)){const p=pending.get(m.id);pending.delete(m.id);clearTimeout(p.timer);m.error?p.reject(new Error(m.error.message)):p.resolve(m.result)}});
 async function send(method,params={},sessionId){const n=++id;return await new Promise((resolve,reject)=>{const timer=setTimeout(()=>{pending.delete(n);reject(new Error('Browser command timed out: '+method))},15000);pending.set(n,{resolve,reject,timer});ws.send(JSON.stringify({id:n,method,params,...(sessionId?{sessionId}:{})}));});}
 const target=await send('Target.createTarget',{url:'about:blank'});const {sessionId}=await send('Target.attachToTarget',{targetId:target.targetId,flatten:true});
 const cmd=(m,p={})=>send(m,p,sessionId);
 async function evaluate(expression){const r=await cmd('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw new Error(r.exceptionDetails.text+' '+JSON.stringify(r.exceptionDetails.exception));return r.result.value;}
 async function until(expression,label){for(let n=0;n<150;n++){if(await evaluate(expression))return;await pause(50);}throw new Error('UI did not reach '+label+': '+await evaluate('document.body.innerText'));}
 const fill=(selector,value)=>evaluate(`document.querySelector(${JSON.stringify(selector)}).value=${JSON.stringify(value)}`);
 const submit=selector=>evaluate(`document.querySelector(${JSON.stringify(selector)}).requestSubmit()`);
 await cmd('Page.enable');await cmd('Page.navigate',{url:ready.url});await until('!!document.querySelector("#credential")','login page');

 const password='Account browser fixture 2026!';const username='browser-'+Date.now().toString(36);
 await until("!document.querySelector('#login').hidden",'anonymous account form');
 await fill('#account-mode','register');await evaluate("document.querySelector('#account-mode').dispatchEvent(new Event('change'))");
 await fill('#username',username);await fill('#password',password);await fill('#password-confirm',password);await submit('#account-form');
 await until("!document.querySelector('#workspace').hidden && document.querySelector('#notice').textContent.includes('已连接')",'real registration');
 checks.push('self_service_registration_enters_stable_private_space');
 assert.equal(await evaluate("document.cookie.includes('mm_session')"),false);
 assert.equal(await evaluate("localStorage.length+sessionStorage.length"),0);checks.push('http_only_cookie_without_browser_storage');
 const address=await evaluate("document.querySelector('#address').textContent");
 await fill('#intent-content','accountbrowserfixture 我希望记录产品设计交流。');await submit('#intent-form');
 await until("document.querySelector('#memory-task').dataset.state==='succeeded' && document.querySelector('#intents').textContent.includes('accountbrowserfixture')",'browser NLP receipt with actual worker');checks.push('browser_source_nlp_receipt_real_worker');
 await fill('#agent-note','浏览器测试助手');await submit('#agent-create-form');
 await until("!document.querySelector('#agent-secret').hidden && document.querySelector('#agent-secret-value').value.startsWith('mm_')",'delegated Agent issue');
 const agent=await evaluate("document.querySelector('#agent-secret-value').value");
 const delegated=await evaluate(`fetch('/api/identity',{credentials:'omit',headers:{Authorization:'Bearer '+${JSON.stringify(agent)}}}).then(r=>r.json())`);
 assert.equal(delegated.principal_kind,'agent');checks.push('agent_one_time_secret_separate_identity');
 await evaluate("document.querySelector('#close-agent-secret').click()");assert.equal(await evaluate("document.querySelector('#agent-secret-value').value"),'');
 await cmd('Page.reload');await until("!document.querySelector('#workspace').hidden && document.querySelector('#notice').textContent.includes('已连接')",'Cookie session restoration');
 assert.equal(await evaluate("document.querySelector('#address').textContent"),address);assert.equal(await evaluate("document.querySelector('#agent-secret-value').value"),'');checks.push('reload_restores_session_without_recovering_secret');
 await evaluate("document.querySelector('#session-info button').click()");await until("!document.querySelector('#login').hidden",'server logout');
 assert.equal(await evaluate(`fetch('/api/identity',{credentials:'omit',headers:{Authorization:'Bearer '+${JSON.stringify(agent)}}}).then(r=>r.status)`),200);checks.push('logout_does_not_revoke_independent_agent');
 await fill('#account-mode','login');await evaluate("document.querySelector('#account-mode').dispatchEvent(new Event('change'))");await fill('#username',username);await fill('#password',password);await submit('#account-form');await until("!document.querySelector('#workspace').hidden && document.querySelector('#notice').textContent.includes('已连接')",'returning login');
 assert.equal(await evaluate("document.querySelector('#address').textContent"),address);
 await evaluate("[...document.querySelectorAll('#agents-list button')].find(b=>b.textContent==='撤销此凭证').click()");await until("document.querySelector('#agents-list').textContent.includes('还没有')",'Agent revoke');
 assert.equal(await evaluate(`fetch('/api/identity',{credentials:'omit',headers:{Authorization:'Bearer '+${JSON.stringify(agent)}}}).then(r=>r.status)`),401);checks.push('agent_revocation_stops_real_http_access');
 const desktop=await cmd('Page.captureScreenshot',{format:'png'});await writeFile(path.join(work,'accounts-desktop.png'),Buffer.from(desktop.data,'base64'));
 await cmd('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});await pause(50);assert(await evaluate('document.documentElement.scrollWidth<=window.innerWidth+1'));const mobile=await cmd('Page.captureScreenshot',{format:'png'});await writeFile(path.join(work,'accounts-mobile.png'),Buffer.from(mobile.data,'base64'));checks.push('responsive_account_and_agent_controls');
 await evaluate("document.querySelector('#logout-all').click()");await until("!document.querySelector('#login').hidden",'all-browser logout');assert.equal(await evaluate("document.querySelector('#intents').textContent"),'');checks.push('all_browser_logout_clears_private_page');
 console.log(JSON.stringify({ok:true,checks,mode:'real headless Chrome, actual Cookie/CSRF HTTP, Scrypt and isolated SQLite worker'}));
} finally {
 if(ws)ws.close();for(const p of pending.values()){clearTimeout(p.timer);p.reject(new Error('Browser verification ended'));}pending.clear();
 if(chrome){chrome.kill('SIGTERM');await Promise.race([new Promise(r=>chrome.once('exit',r)),pause(1500)]);}
 if(server){server.kill('SIGINT');await Promise.race([new Promise(r=>server.once('exit',r)),pause(2000)]);if(server.exitCode===null)server.kill('SIGKILL');}
 await rm(tmp,{recursive:true,force:true});
}
