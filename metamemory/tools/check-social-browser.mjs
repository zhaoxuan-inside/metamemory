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
 async function login(name){await evaluate("document.querySelector('#advanced-login').open=true");await fill('#credential',ready.keys[name]);await submit('#login-form');await until(`!document.querySelector('#workspace').hidden && document.querySelector('#session-info').textContent.includes(${JSON.stringify(name)}) && document.querySelector('#notice').textContent.includes('已连接')`,'login '+name);}
 async function logout(){await evaluate("document.querySelector('#session-info button').click()");await until("!document.querySelector('#login').hidden",'logout');assert.equal(await evaluate("document.querySelector('#intents').textContent"),'');assert.equal(await evaluate("document.querySelector('#credential').value"),'');}
 const sensitive='layersensitive 浏览器合成敏感记录 <img src=x onerror="window.qaInjected=true">';
 const factual='layerfactual 浏览器合成实际记录，未作事实核实';
 const profileText='layerprofile 我愿意交流产品设计合作';
 async function search(query,mode='search',scope='network',expectHit=false){
   await fill('#query',query);await fill('#search-mode',mode);await fill('#search-scope',scope);await submit('#search-form');
   await until("document.querySelector('#search-results').dataset.state==='done'",'search response');
   const text=await evaluate("[...document.querySelectorAll('#search-results .content')].map(n=>n.textContent).join(' ')");assert.equal(text.includes(query),expectHit,text);
 }
 const clickText=(selector,text)=>evaluate(`(()=>{const b=[...document.querySelectorAll(${JSON.stringify(selector)})].find(b=>b.textContent===${JSON.stringify(text)});if(!b)throw Error('Missing button');b.click()})()`);
 const ownAgentProbe=async(query)=>evaluate(`(async()=>{const r=await fetch('/api/search?'+new URLSearchParams({q:${JSON.stringify(query)},scope:'self',purpose:'search'}),{headers:{Authorization:'Bearer '+${JSON.stringify(ready.keys['alice-agent'])}}});const d=await r.json();if(!r.ok)throw Error(JSON.stringify(d));return JSON.stringify(d.items||[]).includes(${JSON.stringify(query)})})()`);
 await login('alice');assert.equal(await evaluate("document.querySelector('#memory-layer').value"),'sensitive');
 await fill('#intent-content',sensitive);await submit('#intent-form');await until("document.querySelector('#memory-task').dataset.state==='succeeded' && document.querySelector('#intents').textContent.includes('layersensitive')",'sensitive saved through actual worker');
 assert.equal(await evaluate("!!document.querySelector('#intents img')"),false);assert.equal(await evaluate('window.qaInjected===true'),false);checks.push('default_sensitive_and_safe_untrusted_content_rendering');
 await fill('#memory-layer','factual');await fill('#intent-content',factual);await submit('#intent-form');await until("document.querySelector('#memory-task').dataset.state==='succeeded' && document.querySelector('#intents').textContent.includes('layerfactual')",'factual saved through actual worker');assert.equal(await evaluate("api('/api/social/intents').then(result=>result.items.length)"),0);checks.push('ordinary_memory_actual_async_worker_without_intent_ttl');
 assert.equal(await ownAgentProbe('layerfactual'),true);assert.equal(await ownAgentProbe('layersensitive'),false);checks.push('own_agent_defaults_to_factual_not_sensitive');
 await fill('#contact-address','mm://qa-bob/personal/bob');await submit('#invite-form');await until("document.querySelector('#contacts').textContent.includes('等待对方接受')",'invite');
 await logout();await login('bob');await clickText('#contacts button','接受连接');await until("document.querySelector('#contacts').textContent.includes('已连接')",'accept');
 await search('layersensitive','search','network',false);await search('layerfactual','agent-context','network',false);checks.push('relationship_never_exposes_original_layers');
 await logout();await login('alice');await fill('#profile-content',profileText);
 await evaluate("[...document.querySelectorAll('#profile-sources label')].find(n=>n.textContent.includes('layersensitive')).querySelector('input').checked=true");
 await submit('#profile-form');await until("document.querySelector('#intents').textContent.includes('layerprofile')",'profile draft');
 assert.equal(await evaluate("document.querySelector('[data-layer=profile]').textContent.includes('草稿，未对外')"),true);
 await logout();await login('bob');await search('layerprofile','search','network',false);checks.push('profile_draft_not_external');
 await logout();await login('alice');
 async function publish(audience){await evaluate(`(()=>{const f=document.querySelector('[data-layer=profile] .profile-setting');f.querySelector('select').value=${JSON.stringify(audience)};f.querySelector('input[type=checkbox]').checked=true;f.requestSubmit()})()`);await until("document.querySelector('[data-layer=profile]').textContent.includes('已启用')",'enabled profile');}
 await publish('contacts');
 await cmd('Emulation.setDeviceMetricsOverride',{width:1280,height:1000,deviceScaleFactor:1,mobile:false});await pause(100);const desktop=await cmd('Page.captureScreenshot',{format:'png'});const desktopPath=path.join(work,'social-desktop.png');await writeFile(desktopPath,Buffer.from(desktop.data,'base64'));
 await cmd('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});await pause(100);assert(await evaluate('document.documentElement.scrollWidth <= window.innerWidth+1'),'Mobile page overflows horizontally');const mobile=await cmd('Page.captureScreenshot',{format:'png'});const mobilePath=path.join(work,'social-mobile.png');await writeFile(mobilePath,Buffer.from(mobile.data,'base64'));checks.push('responsive_layer_controls');await cmd('Emulation.clearDeviceMetricsOverride');
 await logout();await login('bob');await search('layerprofile','search','network',true);await search('layerprofile','agent-context','network',true);
 const externalText=await evaluate("document.querySelector('#search-results').textContent");assert(!externalText.includes('layersensitive'));assert(!externalText.includes('layerfactual'));checks.push('contacts_only_profile_search_context_without_raw_sources');
 await cmd('Network.enable');await cmd('Network.emulateNetworkConditions',{offline:true,latency:0,downloadThroughput:0,uploadThroughput:0});await fill('#search-mode','search');await submit('#search-form');await until("document.querySelector('#search-results').dataset.state==='error'",'offline result');assert.equal(await evaluate("!!document.querySelector('#search-results .content')"),false);await cmd('Network.emulateNetworkConditions',{offline:false,latency:0,downloadThroughput:-1,uploadThroughput:-1});checks.push('failure_clears_previous_purpose_results');
 await logout();await login('carol');await search('layerprofile','search','network',false);checks.push('noncontact_cannot_read_contacts_profile');
 await logout();await login('alice');await clickText('[data-layer=profile] button','停用此画像');await until("document.querySelector('[data-layer=profile]').textContent.includes('已停用')",'withdrawn');
 await logout();await login('bob');await search('layerprofile','search','network',false);await search('layerprofile','agent-context','network',false);checks.push('disable_stops_new_profile_search_context');
 await logout();await login('alice');await publish('public');
 await logout();await login('carol');await search('layerprofile','search','network',true);checks.push('owner_explicit_public_audience_works');
 await logout();await login('alice');
 await evaluate(`(()=>{const card=[...document.querySelectorAll('#intents article')].find(n=>n.dataset.layer==='sensitive'&&n.textContent.includes('layersensitive'));card.querySelector('details:last-child').open=true;const f=card.querySelector('.sensitive-grant');f.querySelector('.agent-key-select').value=${JSON.stringify(ready.agent_key_id)};f.querySelector('input[type=checkbox]').checked=true;f.requestSubmit()})()`);
 await until("document.querySelector('#intents .authorization button')",'sensitive authorization');assert.equal(await ownAgentProbe('layersensitive'),true);checks.push('explicit_per_memory_own_agent_sensitive_authorization');
 await clickText('#intents .authorization button','撤回此敏感授权');await until("document.querySelector('#notice').textContent.includes('此敏感授权已撤回')",'sensitive revoked');assert.equal(await ownAgentProbe('layersensitive'),false);checks.push('sensitive_revocation_stops_new_agent_reads');
 await clickText('[data-layer=profile] button','停用此画像');await until("document.querySelector('[data-layer=profile]').textContent.includes('已停用')",'profile disabled before contact publication');await publish('contacts');
 await clickText('#contacts button','结束关系');await until("document.querySelector('#notice').textContent.includes('关系已结束')",'relationship ended');
 await logout();await login('bob');await search('layerprofile','search','network',false);checks.push('ending_contact_blocks_contacts_profile');
 await logout();checks.push('logout_clears_session_content_and_credentials');
 console.log(JSON.stringify({ok:true,checks,desktop:desktopPath,mobile:mobilePath,mode:'real headless Chrome, synthetic isolated identities, actual authenticated HTTP and SQLite'}));
} finally {
 if(ws)ws.close();for(const p of pending.values()){clearTimeout(p.timer);p.reject(new Error('Browser verification ended'));}pending.clear();
 if(chrome){chrome.kill('SIGTERM');await Promise.race([new Promise(r=>chrome.once('exit',r)),pause(1500)]);}
 if(server){server.kill('SIGINT');await Promise.race([new Promise(r=>server.once('exit',r)),pause(2000)]);if(server.exitCode===null)server.kill('SIGKILL');}
 await rm(tmp,{recursive:true,force:true});
}
