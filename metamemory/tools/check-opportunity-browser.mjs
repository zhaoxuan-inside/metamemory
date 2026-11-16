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

 const password='Opportunity fixture password 2026!';const suffix=Date.now().toString(36),alice='opp-a-'+suffix,bob='opp-b-'+suffix;
 async function account(name,register=false){if(register){await fill('#account-mode','register');await evaluate("document.querySelector('#account-mode').dispatchEvent(new Event('change'))");}else{assert.equal(await evaluate("document.querySelector('#account-mode').value"),'login');assert.equal(await evaluate("document.querySelector('#password-confirm').required"),false);}await fill('#username',name);await fill('#password',password);if(register)await fill('#password-confirm',password);await submit('#account-form');await until("!document.querySelector('#workspace').hidden && document.querySelector('#notice').textContent.includes('已连接')",'account '+name);}
 async function exit(){await evaluate("document.querySelector('#session-info button').click()");await until("!document.querySelector('#login').hidden",'logout');assert.equal(await evaluate("document.querySelector('#account-mode').value"),'login');assert.equal(await evaluate("document.querySelector('#password-confirm').required"),false);assert.equal(await evaluate("document.querySelector('#password-confirm-label').hidden"),true);}
 const clickText=(selector,text)=>evaluate(`(()=>{const b=[...document.querySelectorAll(${JSON.stringify(selector)})].find(n=>n.textContent===${JSON.stringify(text)});if(!b)throw Error('Missing action');b.click()})()`);
 async function discover(hit,query='opportunitybrowser 产品设计'){await fill('#opportunity-query',query);await fill('#opportunity-kind','need');await submit('#opportunity-form');await until("document.querySelector('#opportunity-results').dataset.state==='done'",'opportunity response');assert.equal(await evaluate("!!document.querySelector('#opportunity-results article')"),hit);}
 await account(bob,true);
 const ownAddress=await evaluate("document.querySelector('#address').textContent");
 await fill('#intent-content','opportunityprivate 一段本人的产品经历，未对外分享的原始记录。');await submit('#intent-form');await until("document.querySelector('#memory-task').dataset.state==='succeeded'",'real raw source NLP');
 await fill('#profile-content','opportunitybrowser 产品设计服务，我愿意交流产品界面设计。');await evaluate("document.querySelector('#profile-sources input').checked=true");await submit('#profile-form');await until("!!document.querySelector('[data-layer=profile]')",'profile draft');
 await evaluate("(()=>{const f=document.querySelector('[data-layer=profile] .profile-setting');f.querySelector('select').value='public';f.querySelector('input').checked=true;f.requestSubmit()})()");await until("document.querySelector('[data-layer=profile]').textContent.includes('已启用')",'public profile');
 const profileId=await evaluate("document.querySelector('[data-layer=profile]').dataset.memoryId");
 assert.equal(await evaluate("document.querySelector('[data-layer=profile] .opportunity-settings').textContent.includes('尚未参与')"),true);
 await exit();await account(alice,true);await discover(false);checks.push('published_profile_is_not_opportunity_consent');
 await exit();await account(bob);await clickText('[data-layer=profile] .opportunity-settings button','预览并设置供需发现');await until("!!document.querySelector('.opportunity-setting-form')",'actual preview');
 assert.equal(await evaluate("document.querySelector('.opportunity-preview').textContent.includes(document.querySelector('#address').textContent)"),true);
 assert.equal(await evaluate("document.querySelector('.opportunity-setting-form input').checked"),false);assert.equal(await evaluate("document.querySelector('.opportunity-setting-form select[aria-label=参与供需发现的期限]').value"),'7');
 await evaluate("(()=>{const f=document.querySelector('.opportunity-setting-form');f.querySelector('select').value='offer';f.querySelector('input').checked=true;f.requestSubmit()})()");await until("document.querySelector('[data-layer=profile] .opportunity-settings').textContent.includes('参与供需发现 · 我提供')",'explicit consent');checks.push('owner_previews_real_profile_address_and_separately_enables_seven_days');
 await exit();await account(alice);await discover(true);
 const resultText=await evaluate("document.querySelector('#opportunity-results').textContent");assert(resultText.includes('未经核验'));assert(resultText.includes('重合词语'));assert(!resultText.includes('opportunityprivate'));assert(resultText.includes(ownAddress));
 assert.equal(await evaluate("document.querySelector('#contacts').textContent.includes('还没有连接')"),true);checks.push('complementary_profile_match_without_raw_source_or_automatic_contact');
 await cmd('Network.enable');await cmd('Network.emulateNetworkConditions',{offline:true,latency:0,downloadThroughput:0,uploadThroughput:0});await submit('#opportunity-form');await until("document.querySelector('#opportunity-results').dataset.state==='error'",'actual network failure');assert.equal(await evaluate("!!document.querySelector('#opportunity-results article')"),false);await until("document.querySelector('#notice').textContent.includes('连接')",'human network failure');await cmd('Network.emulateNetworkConditions',{offline:false,latency:0,downloadThroughput:-1,uploadThroughput:-1});checks.push('failed_discovery_clears_old_results');await discover(true);
 await clickText('#opportunity-results button','查看当前画像');await until("!document.querySelector('#opportunity-results').textContent.includes('查看当前画像')",'current detail');checks.push('detail_revalidates_current_opportunity');
 await evaluate("document.querySelector('#opportunity-form').closest('section').scrollIntoView()");assert.equal(await evaluate("document.querySelector('#notice').classList.contains('error')"),false);
 const desktop=await cmd('Page.captureScreenshot',{format:'png'});await writeFile(path.join(work,'opportunity-desktop.png'),Buffer.from(desktop.data,'base64'));
 await cmd('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});await evaluate("document.querySelector('#opportunity-form').closest('section').scrollIntoView()");assert(await evaluate('document.documentElement.scrollWidth<=window.innerWidth+1'));const mobile=await cmd('Page.captureScreenshot',{format:'png'});await writeFile(path.join(work,'opportunity-mobile.png'),Buffer.from(mobile.data,'base64'));await cmd('Emulation.clearDeviceMetricsOverride');checks.push('responsive_opportunity_controls');
 await clickText('#opportunity-results button','发起连接邀请');await until("document.querySelector('#contacts').textContent.includes('等待对方接受')",'real explicit invitation');
 await exit();await account(bob);await until("document.querySelector('#contacts').textContent.includes('邀请你连接')",'recipient sees invitation');checks.push('only_explicit_click_creates_real_pending_contact_invitation');
 await clickText('[data-layer=profile] .opportunity-settings button','预览并设置供需发现');await until("!!document.querySelector('.opportunity-setting-form')",'withdraw preview');await clickText('.opportunity-setting-form button','关闭供需发现');await until("document.querySelector('[data-layer=profile] .opportunity-settings').textContent.includes('尚未参与')",'disabled opportunity');
 assert.equal(await evaluate("document.querySelector('#contacts').textContent.includes('邀请你连接')"),true);checks.push('withdrawing_opportunity_keeps_existing_invitation');
 await exit();await account(alice);await discover(false);
 const unavailable=await evaluate(`api('/api/opportunities/'+${JSON.stringify(profileId)}).then(()=>false).catch(()=>true)`);assert.equal(unavailable,true);
 await fill('#query','opportunitybrowser');await fill('#search-scope','network');await submit('#search-form');await until("document.querySelector('#search-results').dataset.state==='done'",'ordinary profile search');assert.equal(await evaluate("document.querySelector('#search-results').textContent.includes('opportunitybrowser')"),true);checks.push('withdrawal_stops_discovery_and_detail_but_not_ordinary_profile_search');
 await exit();assert.equal(await evaluate("document.querySelector('#opportunity-results').textContent"),'');assert.equal(await evaluate("document.querySelector('#opportunity-query').value"),'');checks.push('logout_clears_opportunity_results_and_transient_query');checks.push('registration_logout_restores_natural_login_without_confirmation_field');
 console.log(JSON.stringify({ok:true,checks,mode:'real headless Chrome, two synthetic accounts, actual Cookie/CSRF HTTP, SQLite worker and no model calls'}));
} finally {
 if(ws)ws.close();for(const p of pending.values()){clearTimeout(p.timer);p.reject(new Error('Browser verification ended'));}pending.clear();
 if(chrome){chrome.kill('SIGTERM');await Promise.race([new Promise(r=>chrome.once('exit',r)),pause(1500)]);}
 if(server){server.kill('SIGINT');await Promise.race([new Promise(r=>server.once('exit',r)),pause(2000)]);if(server.exitCode===null)server.kill('SIGKILL');}
 await rm(tmp,{recursive:true,force:true});
}
