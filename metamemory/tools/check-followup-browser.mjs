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
const started=Date.now();let server,chrome,ws;const checks=[];const pending=new Map();let id=0;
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
 async function login(name){await evaluate("document.querySelector('#advanced-login').open=true");await fill('#credential',ready.keys[name]);await submit('#login-form');await until("!document.querySelector('#workspace').hidden && document.querySelector('#notice').textContent.includes('已连接')",'advanced login '+name);}
 async function logout(){await evaluate("document.querySelector('#session-info button').click()");await until("!document.querySelector('#login').hidden",'logout');}
 const clickText=(selector,text)=>evaluate(`(()=>{const b=[...document.querySelectorAll(${JSON.stringify(selector)})].find(n=>n.textContent===${JSON.stringify(text)});if(!b)throw Error('Missing action '+${JSON.stringify(text)});b.click()})()`);
 async function discover(hit){await fill('#opportunity-query','followupbrowser');await fill('#opportunity-kind','need');await submit('#opportunity-form');await until("document.querySelector('#opportunity-results').dataset.state==='done'",'discover');assert.equal(await evaluate("!!document.querySelector('#opportunity-results article')"),hit);}
 async function state(value){await fill('#followup-state',value);await evaluate("document.querySelector('#followup-state').dispatchEvent(new Event('change'))");await until("document.querySelector('#followup-results').dataset.state==='done'",'private list '+value);}
 await login('bob');await fill('#intent-content','followupsource 一段本人的原始记录');await submit('#intent-form');await until("document.querySelector('#memory-task').dataset.state==='succeeded'",'real worker');
 await fill('#profile-content','followupbrowser 我提供设计服务，欢迎交流');await evaluate("document.querySelector('#profile-sources input').checked=true");await submit('#profile-form');await until("!!document.querySelector('[data-layer=profile]')",'profile');
 await evaluate("(()=>{const f=document.querySelector('[data-layer=profile] .profile-setting');f.querySelector('select').value='public';f.querySelector('input').checked=true;f.requestSubmit()})()");await until("document.querySelector('[data-layer=profile]').textContent.includes('已启用')",'published');
 await clickText('[data-layer=profile] .opportunity-settings button','预览并设置供需发现');await until("!!document.querySelector('.opportunity-setting-form')",'opportunity preview');await evaluate("(()=>{const f=document.querySelector('.opportunity-setting-form');f.querySelector('select').value='offer';f.querySelector('input').checked=true;f.requestSubmit()})()");await until("document.querySelector('[data-layer=profile] .opportunity-settings').textContent.includes('参与供需发现 · 我提供')",'consent');
 await logout();await login('alice');assert.equal(await evaluate("document.querySelector('#followup-panel').hidden"),false);await discover(true);await clickText('#opportunity-results button','保存线索');await until("document.querySelector('#followup-results').textContent.includes('followupbrowser')",'saved private current profile');checks.push('visible_opportunity_saved_as_private_current_reference');
 const profileId=await evaluate("document.querySelector('#followup-results article').dataset.profileId");
 await clickText('#followup-results button','查看当前详情');await until("!!document.querySelector('#followup-results code')",'current detail');checks.push('saved_detail_revalidates_current_content');
 await clickText('#followup-results button','不相关');await until("document.querySelector('#notice').textContent.includes('已标记不相关')",'dismiss');await discover(false);await state('dismissed');assert.equal(await evaluate("document.querySelector('#followup-results').textContent.includes('followupbrowser')"),true);checks.push('dismissed_hidden_from_own_discovery_but_manageable');
 await clickText('#followup-results button','清除不相关标记');await until("document.querySelector('#followup-results').textContent.includes('还没有')",'clear dismissed');await discover(true);checks.push('clearing_dismissal_restores_current_eligible_discovery');
 await clickText('#opportunity-results button','保存线索');await until("document.querySelector('#notice').textContent.includes('已保存')",'saved again');await state('saved');
 await logout();await login('bob');assert.equal(await evaluate("document.querySelector('#followup-results').textContent.includes('followupbrowser')"),false);checks.push('another_owner_cannot_see_private_followups');
 await clickText('[data-layer=profile] .opportunity-settings button','预览并设置供需发现');await until("!!document.querySelector('.opportunity-setting-form')",'close preview');await clickText('.opportunity-setting-form button','关闭供需发现');await until("document.querySelector('[data-layer=profile] .opportunity-settings').textContent.includes('尚未参与')",'opportunity disabled');
 await logout();await login('alice');await state('saved');await until("document.querySelector('#followup-results').textContent.includes('当前不可用')",'saved unavailable');
 assert.equal(await evaluate("!!document.querySelector('#followup-results .content')"),false);assert.equal(await evaluate("!!document.querySelector('#followup-results code')"),false);assert.equal(await evaluate("document.querySelector('#followup-results').textContent.includes('followupbrowser')"),false);checks.push('unavailable_reference_has_no_old_content_address_or_owner');
 await clickText('#followup-results button','清除保存');await until("document.querySelector('#followup-results').textContent.includes('还没有')",'clear unavailable');checks.push('unavailable_private_reference_can_still_be_cleared');
 // Real HTTP fixtures create eleven eligible profiles and private references; UI paginates them.
 const fixtures=await evaluate(`(async()=>{
   const bob=${JSON.stringify(ready.keys.bob)},alice=${JSON.stringify(ready.keys.alice)};
   async function raw(key,path,body){const response=await fetch(path,{method:body===undefined?'GET':'POST',credentials:'omit',headers:{Authorization:'Bearer '+key,'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});const data=await response.json();if(!response.ok)throw Error(JSON.stringify(data));return data;}
   const all=await raw(bob,'/api/protocol',{action:'layer_list',body:{}}),source=all.memories.find(row=>row.memory_layer!=='profile');const rows=[];
   for(let n=0;n<11;n++){
     const draft=await raw(bob,'/api/protocol',{action:'layer_profile_create',body:{content:'paginationfixture '+n+' 当前可见的设计画像',source_ids:[source.memory_id]}});
     const shown=await raw(bob,'/api/protocol',{action:'layer_profile_set',body:{memory_id:draft.memory_id,enabled:true,audience:'public',expected_revision:draft.revision}});
     const setting=await raw(bob,'/api/opportunities/settings?'+new URLSearchParams({profile_id:draft.memory_id}));
     const active=await raw(bob,'/api/opportunities/settings',{profile_id:draft.memory_id,enabled:true,expected_revision:setting.revision,profile_revision:shown.revision,kind:'offer',days:7,confirm:true});
     await raw(alice,'/api/opportunities/followups',{profile_id:draft.memory_id,state:'saved',expected_revision:0});rows.push({id:draft.memory_id,revision:active.revision});
   }return rows;
 })()`);
 await state('saved');assert.equal(await evaluate("document.querySelectorAll('#followup-results article').length"),10);assert.equal(await evaluate("document.querySelector('#more-followups').hidden"),false);
 const firstId=await evaluate("document.querySelector('#followup-results article').dataset.profileId");const first=fixtures.find(row=>row.id===firstId);assert(first);
 await evaluate(`fetch('/api/opportunities/settings',{method:'POST',credentials:'omit',headers:{Authorization:'Bearer '+${JSON.stringify(ready.keys.bob)},'Content-Type':'application/json'},body:JSON.stringify({profile_id:${JSON.stringify(first.id)},enabled:false,expected_revision:${first.revision}})}).then(async r=>{if(!r.ok)throw Error(await r.text())})`);
 await evaluate("document.querySelector('#more-followups').click()");await until("document.querySelector('#followup-results').dataset.state==='done'",'more revalidates previous page');
 assert.equal(await evaluate("document.querySelectorAll('#followup-results article').length"),11);
 const unavailable=await evaluate(`(()=>{const row=[...document.querySelectorAll('#followup-results article')].find(row=>row.dataset.profileId===${JSON.stringify(firstId)});return {text:row.textContent,content:!!row.querySelector('.content'),address:!!row.querySelector('code')}})()`);
 assert(unavailable.text.includes('当前不可用'));assert.equal(unavailable.content,false);assert.equal(unavailable.address,false);checks.push('loading_more_revalidates_old_page_after_real_owner_withdrawal');
 await logout();await login('alice-agent');assert.equal(await evaluate("document.querySelector('#followup-panel').hidden"),true);
 const forbidden=await evaluate(`api('/api/opportunities/followups?state=saved').then(()=>false).catch(()=>true)`);assert.equal(forbidden,true);checks.push('agent_surface_hidden_and_real_followup_api_rejects');
 await logout();assert.equal(await evaluate("document.querySelector('#followup-results').textContent"),'');checks.push('logout_clears_private_followup_surface');
 console.log(JSON.stringify({ok:true,checks,elapsed_ms:Date.now()-started,mode:'real headless Chrome, synthetic isolated identities, actual authenticated HTTP and SQLite'}));
} finally {
 if(ws)ws.close();for(const p of pending.values()){clearTimeout(p.timer);p.reject(new Error('Browser verification ended'));}pending.clear();
 if(chrome){chrome.kill('SIGTERM');await Promise.race([new Promise(r=>chrome.once('exit',r)),pause(1500)]);}
 if(server){server.kill('SIGINT');await Promise.race([new Promise(r=>server.once('exit',r)),pause(2000)]);if(server.exitCode===null)server.kill('SIGKILL');}
 await rm(tmp,{recursive:true,force:true});
}
