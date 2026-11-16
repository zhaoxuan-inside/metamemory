'use strict';
let token = '', identity = null, epoch = 0, relations = [], intents = [], agentKeys = [], contactCursor = null, intentCursor = null, searchVersion = 0, pendingMemoryTask = null, authMode = 'session', csrfToken = '', sessionUser = null, opportunityVersion = 0, followupVersion = 0, followupCursor = null, followupRows = [];
const $ = id => document.getElementById(id);
function displayTime(value) { const date=new Date(value); return Number.isNaN(date.getTime())?'时间待核实':new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).format(date); }
function notice(message, error = false) { $('notice').textContent = message; $('notice').className = 'status' + (error ? ' error' : ''); $('notice').hidden = false; }
function el(tag, text, className) { const node = document.createElement(tag); if (text !== undefined) node.textContent = text; if (className) node.className = className; return node; }
function address(person) { return 'mm://' + ['tenant_id','domain_id','actor'].map(k => encodeURIComponent(person[k])).join('/'); }
function same(a,b) { return ['tenant_id','domain_id','actor'].every(k => a[k] === b[k]); }
function logout() { followupVersion++;followupCursor=null;followupRows=[];$('followup-panel').hidden=true;$('more-followups').hidden=true;epoch++;opportunityVersion++; searchVersion++; pendingMemoryTask=null; csrfToken=''; sessionUser=null; $('account-settings').hidden=true; $('agents-panel').hidden=true; hideAgentSecret(); $('cancel-memory-task').hidden=true; $('memory-task').replaceChildren(); $('memory-task').dataset.state='idle'; $('check-memory-task').hidden=true;$('cancel-memory-task').hidden=true; token = ''; identity = null; relations = []; intents = []; agentKeys = []; contactCursor = intentCursor = null; $('workspace').hidden = true; $('login').hidden = false; $('session-info').replaceChildren(el('span','本机试用'));  ['contacts','intents','search-results','address','profile-sources','agents-list','opportunity-results','followup-results'].forEach(id => $(id).replaceChildren()); document.querySelectorAll('form').forEach(form => form.reset());$('account-mode').dispatchEvent(new Event('change')); }
async function api(path, body, method) {
  const session = epoch; const controller = new AbortController(); const timeout = setTimeout(() => controller.abort(),15000);
  try {
    const headers={'Content-Type':'application/json'};if(authMode==='key')headers.Authorization='Bearer '+token;else if(csrfToken)headers['X-CSRF-Token']=csrfToken;
    const response = await fetch(path, {method:method||(body===undefined?'GET':'POST'), headers, credentials:authMode==='key'?'omit':'same-origin', redirect:'error', cache:'no-store', body:body===undefined?undefined:JSON.stringify(body), signal:controller.signal});
    const data = await response.json();
    if (session !== epoch) throw new Error('账号已切换，结果未显示；请在原账号核对操作状态。');
    if (!response.ok) { if (response.status === 401 && identity) logout(); const detail=data.detail || data; throw new Error((typeof detail === 'string' ? detail : detail.reason || detail.error) || '操作未完成，请重试。'); }
    return data;
  } catch(error) {
    if(error.name==='TypeError')throw new Error('网络连接未完成，请刷新核对操作状态。');
    if(error.name==='SyntaxError')throw new Error('暂时无法读取服务响应，请稍后重试。');
    throw error;
  } finally { clearTimeout(timeout); }
}
async function busy(button, task) { if (button) button.disabled = true; try { await task(); } catch(error) { notice(error.name==='AbortError' ? '请求超时，操作可能已生效，请刷新核对。' : error.message, true); } finally { if (button) button.disabled = false; applyRole(); } }
function applyRole() { document.querySelectorAll('.write-action').forEach(button => { button.disabled = !identity || identity.role !== 'admin' || button.dataset.unavailable==='true'; }); }
function button(text, handler, style='secondary') { const b = el('button',text,style); b.type='button'; b.addEventListener('click',() => busy(b,handler)); return b; }
function otherParty(rel) { return same(rel.party_a,identity) ? rel.party_b : rel.party_a; }
async function loadContacts(more=false) {
  const result=await api('/api/relationships?limit=50' + (more && contactCursor ? '&after='+encodeURIComponent(contactCursor) : ''));
  relations=more ? relations.concat(result.items) : result.items; contactCursor=result.next_cursor;
  $('more-contacts').hidden=!contactCursor; renderContacts(); renderIntents();
}
function protocol(action,body={}) { return api('/api/protocol',{action,body}); }
async function loadIntents(more=false) {
  const result=await protocol('layer_list',{limit:50,...(more && intentCursor ? {after:intentCursor} : {})});
  intents=more ? intents.concat(result.memories) : result.memories; intentCursor=result.next_cursor;
  $('more-intents').hidden=!intentCursor; renderIntents();
}
async function loadAgentKeys() {
  agentKeys=[];
  if(identity.role!=='admin')return;
  try { const result=await api('/api/keys'); agentKeys=result.keys.filter(key=>key.role==='agent');renderAgentKeys(); }
  catch(error) { if(!identity)throw error; notice('暂未获取 Agent 凭证列表，请刷新重试。'+error.message,true); }
}

function renderContacts() {
  const root=$('contacts'); root.replaceChildren(); root.className='';
  if (!relations.length) return root.append(el('p','还没有连接。把你的联系地址交给对方，或发送第一份邀请。','empty'));
  for (const rel of relations) {
    const card=el('div',undefined,'card'), person=otherParty(rel), incoming=!same(rel.inviter,identity);
    const row=el('div',undefined,'item-head'); row.append(el('strong',person.actor),el('span',({pending:incoming?'邀请你连接':'等待对方接受',accepted:'已连接',revoked:'已结束'})[rel.state], 'pill'));
    card.append(row,el('code',address(person)));
    if (identity.role==='admin' && rel.state!=='revoked') {
      const actions=el('div',undefined,'row');
      if (rel.state==='pending' && incoming) actions.append(button('接受连接',async()=>{await api('/api/relationships/'+rel.relationship_id+'/respond',{decision:'accept'}); await loadContacts();notice('已建立连接。仅联系人画像需由本人另行启用，原始记忆不会分享。');}));
      actions.append(button(rel.state==='accepted'?'结束关系':incoming?'拒绝':'撤回邀请',async()=>{await api('/api/relationships/'+rel.relationship_id+'/respond',{decision:'revoke'});await loadContacts();await loadIntents();clearSearch();clearOpportunities();notice('关系已结束，对方不再因这段关系读取仅联系人画像；全公开画像不受影响。');},'danger'));
      card.append(actions);
    }
    if (rel.state==='revoked') card.append(el('p','当前试用版暂不支持重新建立已结束的关系。','meta'));
    root.append(card);
  }
}
function writeButton(text,handler,style='secondary') {
  const b=button(text,handler,style); b.classList.add('write-action'); return b;
}
function field(form,title,node) { const label=el('label',title);label.append(node);form.append(label);return node; }
function renderIntents() {
  const root=$('intents'),sources=$('profile-sources'); root.replaceChildren();sources.replaceChildren();root.className='';
  if (!intents.length) { root.append(el('p','还没有记忆，先保存一段自己的记录。','empty'));sources.append(el('p','先保存记忆，再选择来源。','meta')); }
  for (const item of intents) {
    const card=el('article',undefined,'card');card.dataset.memoryId=item.memory_id;card.dataset.layer=item.memory_layer;
    const isProfile=item.memory_layer==='profile';
    card.append(el('span',({sensitive:'敏感',factual:'实际',profile:'画像'})[item.memory_layer]||'待分类','pill'),el('p',item.content,'content'));
    if(isProfile) {
      card.append(el('p','画像状态：'+({draft:'草稿，未对外',published:'已启用',withdrawn:'已停用',stale:'来源已变化，需重新整理'})[item.profile_state]+' · 受众：'+(item.profile_audience==='public'?'全公开':'仅联系人'),'meta'));
    } else {
      const label=el('label');const check=el('input');check.type='checkbox';check.value=item.memory_id;check.name='profile-source';label.append(check,document.createTextNode(' '+item.content.slice(0,55)));sources.append(label);
      card.append(el('p',item.memory_layer==='sensitive'?'自己可读；自己的 Agent 需要本条目授权。':'自己与自己的 Agent 可用；不代表平台已核实。','meta'));
    }
    const detail=el('details');detail.append(el('summary','编号与版本'),el('code',item.memory_id),el('p','修订 '+item.revision,'meta'));card.append(detail);
    if(identity.role==='admin' && isProfile) {
      const form=el('form',undefined,'profile-setting');
      const audience=el('select');audience.setAttribute('aria-label','画像受众');audience.append(new Option('仅联系人','contacts'),new Option('全公开','public'));audience.value=item.profile_audience||'contacts';
      field(form,'画像受众',audience);
      const confirm=el('input');confirm.type='checkbox';confirm.required=true;field(form,'我确认将这段画像按所选受众对外提供',confirm);
      const publish=el('button','启用此画像','write-action');publish.type='submit';form.append(publish);
      form.addEventListener('submit',event=>{event.preventDefault();busy(publish,async()=>{if(!confirm.checked)throw new Error('请确认画像内容与受众。');await protocol('layer_profile_set',{memory_id:item.memory_id,enabled:true,audience:audience.value,expected_revision:item.revision});clearSearch();clearOpportunities();await loadIntents();notice('画像已启用，请以卡片显示的实际状态和受众为准。');});});
      form.append(writeButton('停用此画像',async()=>{await protocol('layer_profile_set',{memory_id:item.memory_id,enabled:false,audience:item.profile_audience||'contacts',expected_revision:item.revision});clearSearch();clearOpportunities();await loadIntents();notice('画像已停用，停止平台后续提供；无法收回已经看到或导出的内容。');},'danger'));
      if(item.profile_state==='stale') {publish.disabled=true;publish.dataset.unavailable='true';form.append(el('p','来源变化后的画像不能直接重新启用；请重新创建并确认草稿。','meta'));}
      card.append(form);
      renderOpportunitySettings(card,item);
    } else if(identity.role==='admin' && ['sensitive','factual'].includes(item.memory_layer)) {
      const controls=el('details');controls.append(el('summary','调整层级与本人 Agent 授权'));
      const classify=el('form',undefined,'classify-form');const target=item.memory_layer==='sensitive'?'factual':'sensitive';
      const confirm=el('input');confirm.type='checkbox';confirm.required=true;field(classify,'我确认改为'+(target==='factual'?'实际层，允许自己的 Agent 默认使用':'敏感层，自己的 Agent 需授权'),confirm);
      const save=el('button','确认调整层级','write-action');save.type='submit';classify.append(save);
      classify.addEventListener('submit',event=>{event.preventDefault();busy(save,async()=>{if(!confirm.checked)throw new Error('请确认层级调整。');await protocol('layer_classify',{memory_id:item.memory_id,memory_layer:target,confirm:true});clearSearch();clearOpportunities();await loadIntents();notice('层级已调整，依赖该来源的画像需重新核对。');});});controls.append(classify);
      if(item.memory_layer==='sensitive') {
        const form=el('form',undefined,'sensitive-grant');
        const key=el('select');key.required=true;key.className='agent-key-select';key.setAttribute('aria-label','本人的 Agent');key.append(new Option('选择自己的 Agent',''));for(const record of agentKeys)key.append(new Option(record.note||record.actor,record.key_id));field(form,'允许哪个自己的 Agent',key);
        const purpose=el('select');purpose.setAttribute('aria-label','敏感授权用途');purpose.append(new Option('检索','search'),new Option('Agent 上下文','agent-context'));field(form,'仅允许此用途',purpose);
        const ttl=el('select');ttl.setAttribute('aria-label','敏感授权有效期');ttl.append(new Option('15 分钟','900'),new Option('1 小时','3600'),new Option('1 天','86400'));field(form,'有效期',ttl);
        const approval=el('input');approval.type='checkbox';approval.required=true;field(form,'我确认允许此 Agent 在所选用途与期限内读取这条敏感记忆',approval);
        const grant=el('button','授权这条敏感记忆','write-action');grant.type='submit';form.append(grant);
        form.addEventListener('submit',event=>{event.preventDefault();busy(grant,async()=>{if(!approval.checked||!key.value.trim())throw new Error('请选择自己的 Agent 并确认。');await protocol('layer_sensitive_grant',{memory_id:item.memory_id,key_id:key.value.trim(),purpose:purpose.value,ttl_seconds:Number(ttl.value)});await loadIntents();notice('敏感授权已处理，请核对下方实际授权状态；不包含外部模型出站许可。');});});controls.append(form);
      }
      for(const auth of item.authorizations||[]) {
        const ownKey=agentKeys.find(record=>record.key_id===auth.key_id), active=!!ownKey && auth.status==='active' && Number(auth.expires_at)*1000>Date.now();
        const row=el('div',undefined,'authorization');row.append(el('p','Agent '+(ownKey?.note||ownKey?.actor||'已撤销的凭证')+' · '+(auth.purpose==='search'?'检索':'Agent 上下文')+' · '+(active?'有效':'已失效')+' · 至 '+displayTime(Number(auth.expires_at)*1000),'meta'));
        if(active)row.append(writeButton('撤回此敏感授权',async()=>{await protocol('layer_sensitive_revoke',{authorization_id:auth.authorization_id});clearSearch();clearOpportunities();await loadIntents();notice('此敏感授权已撤回。');},'danger'));controls.append(row);
      }
      card.append(controls);
    }
    root.append(card);
  }
  applyRole();
}
function hideAgentSecret() {
  $('agent-secret-value').value='';$('agent-secret').hidden=true;$('agent-secret').dataset.keyId='';
}
function renderAgentKeys() {
  const root=$('agents-list');root.replaceChildren();
  if(!agentKeys.length)root.append(el('p','还没有 Agent 凭证。','empty'));
  for(const key of agentKeys) {
    const row=el('div',undefined,'card');row.dataset.keyId=key.key_id;
    row.append(el('strong',key.note||key.actor),el('p','有效至撤销 · 敏感内容仍需单独授权','meta'));
    row.append(writeButton('撤销此凭证',async()=>{await api('/api/keys/'+encodeURIComponent(key.key_id),undefined,'DELETE');if($('agent-secret').dataset.keyId===key.key_id)hideAgentSecret();await loadAgentKeys();await loadIntents();notice('凭证已撤销，后续调用与相关敏感许可不再生效。');},'danger'));
    root.append(row);
  }
  applyRole();
}
async function enterWorkspace(who,payload=null) {
  identity=who;sessionUser=payload?.user||null;csrfToken=payload?.csrf_token||'';
  $('credential').value='';$('password').value='';$('password-confirm').value='';$('login').hidden=true;$('workspace').hidden=false;$('workspace').dataset.authMode=authMode;
  $('address').textContent=address(identity);$('account-settings').hidden=authMode!=='session';$('agents-panel').hidden=identity.role!=='admin';$('followup-panel').hidden=!canFollowup();
  if(payload){const end=typeof payload.absolute_expires_at==='number'?payload.absolute_expires_at*1000:payload.absolute_expires_at;$('session-expiry').textContent='网页闲置会过期；本次登录最长至 '+displayTime(end)+'。';}
  const out=button('退出',()=>endSession());$('session-info').replaceChildren(el('span',sessionUser?.username||who.actor),out);
  await loadAgentKeys();await Promise.all([loadContacts(),loadIntents()]);if(canFollowup())await loadFollowups();
  notice(who.role==='admin'?'已连接你的空间。':'已连接。Agent 不能代你启用画像或管理凭证。');
}
async function endSession(all=false) {
  const sessionMode=authMode==='session';
  try {if(sessionMode)await api(all?'/api/auth/logout-all':'/api/auth/logout',{});}
  catch {logout();authMode='session';throw new Error('页面已清除，服务端退出未确认。请重新登录后核对会话。');}
  logout();authMode='session';notice(all?'已退出所有网页会话；Agent 与已受理整理不受影响。':'已退出，页面内容已清除。');
}
$('account-mode').addEventListener('change',()=>{const register=$('account-mode').value==='register';$('password-confirm-label').hidden=!register;$('password-confirm').required=register;$('password').autocomplete=register?'new-password':'current-password';$('password').minLength=register?15:1;$('account-submit').textContent=register?'注册并进入':'登录';});
$('account-form').addEventListener('submit',event=>{event.preventDefault();busy(event.submitter,async()=>{
  const username=$('username').value,password=$('password').value,mode=$('account-mode').value;
  if(mode==='register' && password!==$('password-confirm').value)throw new Error('两次密码不一致。');
  epoch++;authMode='session';token='';csrfToken='';
  const challenge=await api('/api/auth/challenge');csrfToken=challenge.csrf_token;
  const payload=await api('/api/auth/'+mode,{username,password});await enterWorkspace(payload.identity,payload);
});});
$('login-form').addEventListener('submit',event=>{event.preventDefault();busy(event.submitter,async()=>{
  epoch++;authMode='key';csrfToken='';token=$('credential').value.trim();const who=await api('/api/identity');await enterWorkspace(who);
});});
$('logout-all').addEventListener('click',event=>busy(event.target,()=>endSession(true)));
$('password-form').addEventListener('submit',event=>{event.preventDefault();busy(event.submitter,async()=>{
  if($('new-password').value!==$('new-password-confirm').value)throw new Error('两次新密码不一致。');
  const result=await api('/api/auth/password',{current_password:$('current-password').value,new_password:$('new-password').value,revoke_agents:$('revoke-agents').checked});
  logout();authMode='session';notice('密码已修改，请重新登录。已撤销 '+result.agents_revoked+' 个 Agent 凭证。');
});});
$('agent-create-form').addEventListener('submit',event=>{event.preventDefault();busy(event.submitter,async()=>{
  hideAgentSecret();const note=$('agent-note').value.trim();if(!note)throw new Error('请给 Agent 起个名字。');
  const created=await api('/api/keys',{role:'agent',note,visibility_ceiling:identity.visibility_ceiling});
  $('agent-secret-value').value=created.key;$('agent-secret').dataset.keyId=created.key_id||'';$('agent-secret').hidden=false;
  $('agent-note').value='';await loadAgentKeys();await loadIntents();notice('Agent 凭证已创建，明文仅本次显示。敏感内容尚未授权。');
});});
$('close-agent-secret').addEventListener('click',hideAgentSecret);
$('copy-agent-secret').addEventListener('click',event=>busy(event.target,async()=>{try{await navigator.clipboard.writeText($('agent-secret-value').value);notice('凭证已复制，请仅交给自己的 Agent。');}catch{$('agent-secret-value').focus();$('agent-secret-value').select();notice('无法自动复制，已选中凭证，请手动复制。',true);}}));
$('refresh-agents').addEventListener('click',event=>busy(event.target,async()=>{hideAgentSecret();await loadAgentKeys();await loadIntents();}));
async function restoreSession() {
  try {const payload=await api('/api/auth/session');if(payload.identity)await enterWorkspace(payload.identity,payload);}
  catch(error){if(!identity){csrfToken='';$('login').hidden=false;}}
}
$('profile-form').addEventListener('submit',event=>{event.preventDefault();busy(event.submitter,async()=>{const content=$('profile-content').value.trim(),source_ids=[...document.querySelectorAll('#profile-sources input:checked')].map(input=>input.value);if(!content||!source_ids.length)throw new Error('请填写画像并至少选择一条自己的记忆来源。');await protocol('layer_profile_create',{content,source_ids});$('profile-content').value='';await loadIntents();notice('画像草稿已保存，尚未启用，也未对外发布。');});});
function showMemoryTask(taskId,status,message) {
  $('memory-task').dataset.state=status;$('memory-task').dataset.taskId=taskId;
  const details=el('details');details.append(el('summary','任务编号'),el('code',taskId));$('memory-task').replaceChildren(el('p',message),details);
}
async function pollMemoryTask(task,attempts=40) {
  const session=epoch;
  for(let n=0;n<attempts;n++) {
    if(session!==epoch)return;
    const status=await api('/api/tasks/'+encodeURIComponent(task.task_id));
    if(session!==epoch)return;
    if(status.status==='succeeded') {
      await loadIntents();pendingMemoryTask=null;$('check-memory-task').hidden=true;$('cancel-memory-task').hidden=true;
      if($('intent-content').value.trim()===task.content)$('intent-content').value='';
      showMemoryTask(task.task_id,'succeeded','已整理，记忆列表已更新。内容尚未核实。');
      notice('已整理，记忆列表已更新。内容尚未核实。');return;
    }
    if(['failed','partial','canceled'].includes(status.status)) {
      await loadIntents();pendingMemoryTask=null;$('check-memory-task').hidden=true;$('cancel-memory-task').hidden=true;
      showMemoryTask(task.task_id,status.status,'原文已保存，整理'+({failed:'失败',partial:'部分完成',canceled:'已取消'})[status.status]+'。可查看任务状态。');
      notice('原文已保存，整理未完整完成。可查看任务状态。',true);return;
    }
    showMemoryTask(task.task_id,status.status,'原文已保存，正在整理…');
    if(attempts>1)await new Promise(resolve=>setTimeout(resolve,350));
  }
  if(session===epoch)showMemoryTask(task.task_id,'pending','仍在整理，可稍后核对状态。');
}
$('check-memory-task').addEventListener('click',event=>busy(event.target,async()=>{if(pendingMemoryTask)await pollMemoryTask(pendingMemoryTask,1);}));
$('cancel-memory-task').addEventListener('click',event=>busy(event.target,async()=>{if(!pendingMemoryTask)return;const task=pendingMemoryTask;await api('/api/tasks/'+encodeURIComponent(task.task_id)+'/cancel',{});await pollMemoryTask(task,1);notice('已请求取消，原文与已经形成的条目保留。');}));
$('intent-form').addEventListener('submit',event=>{event.preventDefault();busy(event.submitter,async()=>{
  if(pendingMemoryTask)throw new Error('上一条原文已经受理，请先核对整理状态，避免重复保存。');
  const content=$('intent-content').value.trim();if(!content)throw new Error('请先写下一段记忆。');
  const accepted=await api('/api/add',{content,memory_layer:$('memory-layer').value,source_uri:'console://social/'+crypto.randomUUID()});
  if(!/^tsk_[a-f0-9]{32}$/.test(accepted.task_id||''))throw new Error('受理响应缺少有效任务编号，请核对服务状态，不要盲目重复保存。');
  pendingMemoryTask={task_id:accepted.task_id,content};$('check-memory-task').hidden=false;$('cancel-memory-task').hidden=false;
  showMemoryTask(accepted.task_id,'pending','原文已保存，正在整理…');
  await pollMemoryTask(pendingMemoryTask);
});});
$('invite-form').addEventListener('submit',event=>{event.preventDefault();busy(event.submitter,async()=>{const raw=$('contact-address').value.trim();if(!raw.startsWith('mm://'))throw new Error('请粘贴完整的 mm:// 联系地址。');const parts=raw.slice(5).split('/').map(decodeURIComponent);if(parts.length!==3||parts.some(p=>!p))throw new Error('联系地址不完整，请向对方重新获取。');const result=await api('/api/relationships',{target:{tenant_id:parts[0],domain_id:parts[1],actor:parts[2]}});await loadContacts();notice(result.state==='revoked'?'这段关系已结束，当前版本暂不支持重新邀请。':result.state==='accepted'?'你们已经建立连接。':'邀请已保存，等待对方接受。');});});
function clearSearch() { searchVersion++; $('search-results').replaceChildren(); $('search-results').dataset.state='idle'; }
$('query').addEventListener('input',clearSearch);$('search-mode').addEventListener('change',clearSearch);$('search-scope').addEventListener('change',clearSearch);
$('search-form').addEventListener('submit',event=>{event.preventDefault();busy(event.submitter,async()=>{
  const query=$('query').value.trim(), mode=$('search-mode').value, scope=$('search-scope').value, version=++searchVersion, root=$('search-results');
  root.replaceChildren();root.dataset.state='loading';root.append(el('p','正在查找当前用途允许的信息…','meta'));
  try {
    if(!query)throw new Error('请输入问题或关键词。');
    const data=mode==='agent-context'?await api('/api/context',{query,scope}):await api('/api/search',{query,scope,purpose:'search'});
    if(version!==searchVersion)return;
    root.replaceChildren();root.dataset.state='done';root.append(el('p','本次查询：'+query+' · 范围：'+(scope==='network'?'可读记忆与画像':'自己的记忆')+' · 用途：'+(mode==='search'?'检索':'Agent 上下文')+' · '+displayTime(Date.now()),'meta'));
    if(!data.items.length){root.append(el('p','没有找到当前许可范围内的信息。','empty'));return;}
    if(mode==='agent-context')root.append(el('pre',data.context));
    for(const item of data.items){const card=el('article',undefined,'card');card.append(el('p',item.content,'content'),el('p','来源级别：'+(item.source_level||'未标明')+'；内容仍需结合原始语境判断。','meta'),el('code',item.memory_id||''));root.append(card);}
    notice('仅展示当前身份和用途允许的信息。');
  } catch(error) {if(version!==searchVersion)return;root.replaceChildren(el('p','此次查询未完成，没有展示旧用途的结果。','empty'));root.dataset.state='error';throw error;}
});});
$('refresh-contacts').addEventListener('click',event=>busy(event.target,()=>loadContacts()));$('refresh-intents').addEventListener('click',event=>busy(event.target,()=>loadIntents()));$('more-contacts').addEventListener('click',event=>busy(event.target,()=>loadContacts(true)));$('more-intents').addEventListener('click',event=>busy(event.target,()=>loadIntents(true)));

restoreSession();

function clearOpportunities() {
  opportunityVersion++;$('opportunity-results').replaceChildren();$('opportunity-results').dataset.state='idle';
}
function renderOpportunitySettings(card,item) {
  const state=item.opportunity||{}, area=el('div',undefined,'opportunity-settings');
  const message=state.effective?'参与供需发现 · '+(state.kind==='offer'?'我提供':'我需要')+' · 至 '+displayTime(Number(state.expires_at)*1000):state.enabled?'供需发现已失效，请重新预览确认。':'尚未参与供需发现。';
  area.append(el('p',message,'meta'));
  area.append(writeButton('预览并设置供需发现',async()=>{
    const current=await api('/api/opportunities/settings?'+new URLSearchParams({profile_id:item.memory_id}));
    const preview=el('div',undefined,'opportunity-preview');preview.append(el('h3','即将用于供需发现的内容'),el('p',current.preview.content,'content'),el('code',current.preview.contact_address));
    preview.append(el('p','按这条画像当前的受众展示画像及联系地址。仅作线索，不代表供需已核实。关闭不影响普通画像，也不撤回已发邀请。','meta'));
    const form=el('form',undefined,'opportunity-setting-form');
    const kind=el('select');kind.setAttribute('aria-label','我的供需方向');kind.append(new Option('我提供','offer'),new Option('我需要','need'));kind.value=current.kind||'offer';field(form,'这段画像表达',kind);
    const days=el('select');days.setAttribute('aria-label','参与供需发现的期限');days.append(new Option('1 天','1'),new Option('7 天','7'),new Option('30 天','30'));days.value='7';field(form,'此次开启期限',days);
    const consent=el('input');consent.type='checkbox';consent.required=true;field(form,'我确认以上画像和联系地址可按当前受众用于供需发现',consent);
    const enable=el('button','确认开启供需发现','write-action');enable.type='submit';form.append(enable);
    if(!current.profile_published||item.profile_state==='stale'){enable.dataset.unavailable='true';enable.disabled=true;form.append(el('p','请先开启一条有效画像，再参与供需发现。','meta'));}
    form.addEventListener('submit',event=>{event.preventDefault();busy(enable,async()=>{
      if(!consent.checked)throw new Error('请先确认预览内容、联系地址和用途。');
      await api('/api/opportunities/settings',{profile_id:item.memory_id,enabled:true,expected_revision:current.revision,profile_revision:current.current_profile_revision,kind:kind.value,days:Number(days.value),confirm:true});
      clearOpportunities();await loadIntents();notice('供需发现已开启。仅按当前画像受众和期限提供。');
    });});
    form.append(writeButton('关闭供需发现',async()=>{
      await api('/api/opportunities/settings',{profile_id:item.memory_id,enabled:false,expected_revision:current.revision});
      clearOpportunities();await loadIntents();notice('供需发现已关闭，普通画像与已有邀请保持原状态。');
    },'danger'));
    preview.append(form);area.replaceChildren(preview);applyRole();
  }));card.append(area);
}
function opportunityTarget(value) {
  if(typeof value!=='string'||!value.startsWith('mm://'))throw new Error('联系地址不可用，请重新查找。');
  const parts=value.slice(5).split('/').map(decodeURIComponent);if(parts.length!==3||parts.some(p=>!p))throw new Error('联系地址不可用，请重新查找。');
  return {tenant_id:parts[0],domain_id:parts[1],actor:parts[2]};
}
function opportunityCard(item,version,detail=false) {
  const card=el('article',undefined,'card');card.dataset.profileId=item.profile_id;
  card.append(el('span',item.kind==='offer'?'对方声明提供':'对方声明需要','pill'),el('p',item.content,'content'),el('p','发布者自述，未经核验。'+item.basis,'meta'));
  if(item.matching_terms?.length)card.append(el('p','重合词语：'+item.matching_terms.join('、'),'meta'));
  card.append(el('code',item.contact_address),el('p','参与期限至 '+displayTime(Number(item.expires_at)*1000),'meta'));
  if(!detail)card.append(button('查看当前画像',async()=>{
    try {const current=await api('/api/opportunities/'+encodeURIComponent(item.profile_id));if(version!==opportunityVersion)return;card.replaceWith(opportunityCard(current,version,true));}
    catch(error){if(version!==opportunityVersion)return;card.replaceChildren(el('p','这条线索目前不可用，请重新查找。','empty'));throw error;}
  }));
  if(identity?.role==='admin')card.append(button('发起连接邀请',async()=>{
    try {
      const current=await api('/api/opportunities/'+encodeURIComponent(item.profile_id));if(version!==opportunityVersion)return;
      const result=await api('/api/relationships',{target:opportunityTarget(current.contact_address)});if(version!==opportunityVersion)return;
      await loadContacts();notice(result.state==='accepted'?'你们已经连接。':result.state==='revoked'?'这段关系已结束，目前不支持重新邀请。':'邀请已保存，等待对方接受。');
    } catch(error){if(version!==opportunityVersion)return;card.replaceChildren(el('p','未能完成邀请，请核对联系人状态后重试。','empty'));throw error;}
  }));
  if(canFollowup()) {
    card.append(button('保存线索',async()=>{await markFollowup(item.profile_id,'saved');notice('已保存，稍后可在“我的线索”查看当前画像。');}));
    card.append(button('不相关',async()=>{await markFollowup(item.profile_id,'dismissed');if(version===opportunityVersion)card.remove();notice('已标记不相关，仅影响你自己的查找结果。');}));
  }
  return card;
}
$('opportunity-query').addEventListener('input',clearOpportunities);$('opportunity-kind').addEventListener('change',clearOpportunities);
$('opportunity-form').addEventListener('submit',event=>{event.preventDefault();busy(event.submitter,async()=>{
  const version=++opportunityVersion,root=$('opportunity-results'),query=$('opportunity-query').value.trim(),kind=$('opportunity-kind').value;
  root.replaceChildren(el('p','正在查找允许展示的线索…','meta'));root.dataset.state='loading';
  try {
    if(query.length<2)throw new Error('请至少输入两个字符。');
    const result=await api('/api/opportunities/discover',{query,kind,limit:10});if(version!==opportunityVersion)return;
    root.replaceChildren();root.dataset.state='done';notice('已更新本次查找结果。');
    if(!result.items.length){root.append(el('p','当前允许的画像与文字规则下，暂无线索。','empty'));return;}
    root.append(el('p','仅按文字重合给出线索，供需和合作仍待双方确认。'+(result.partial?'这里只显示前10条。':''),'meta'));
    for(const item of result.items)root.append(opportunityCard(item,version));
  } catch(error){if(version!==opportunityVersion)return;root.replaceChildren(el('p','本次查找未完成，请重试。','empty'));root.dataset.state='error';throw error;}
});});

function canFollowup() {return !!identity && identity.role==='admin' && identity.principal_kind==='human';}
async function markFollowup(profileId,state,known=null) {
  const current=known||await api('/api/opportunities/followups/'+encodeURIComponent(profileId));
  const result=await api('/api/opportunities/followups',{profile_id:profileId,state,expected_revision:current.revision});
  await loadFollowups();return result;
}
function followupCard(row,version,detail=false) {
  const card=el('article',undefined,'card');card.dataset.profileId=row.profile_id;card.dataset.available=String(row.available);
  if(!row.available||!row.item)card.append(el('p','当前不可用','empty'));
  else {
    const item=row.item;card.append(el('p',item.content,'content'),el('p','当前画像 · 发布者自述，未经核验','meta'));
    if(detail)card.append(el('code',item.contact_address),el('p',item.basis,'meta'));
    card.append(button('查看当前详情',async()=>{
      try {const current=await api('/api/opportunities/followups/'+encodeURIComponent(row.profile_id));if(version!==followupVersion)return;card.replaceWith(followupCard(current,version,true));}
      catch(error){if(version!==followupVersion)return;card.replaceChildren(el('p','未能读取，请刷新重试。','empty'));throw error;}
    }));
    if(row.state==='dismissed')card.append(button('恢复到已保存',async()=>{await markFollowup(row.profile_id,'saved',row);notice('已恢复到保存列表；仍按当前权限查看。');}));
    else card.append(button('不相关',async()=>{await markFollowup(row.profile_id,'dismissed',row);clearOpportunities();notice('已标记不相关，仅影响你自己的查找结果。');}));
  }
  card.append(button(row.state==='dismissed'?'清除不相关标记':'清除保存',async()=>{await markFollowup(row.profile_id,'cleared',row);clearOpportunities();notice('私人标记已清除，对方画像和已有邀请未改变。');},'danger'));
  return card;
}
async function loadFollowups(more=false) {
  if(!canFollowup())return;
  const version=++followupVersion,session=epoch,root=$('followup-results'),state=$('followup-state').value,previousIds=more?followupRows.map(row=>row.profile_id):[];
  if(!more){followupCursor=null;followupRows=[];root.replaceChildren(el('p','正在读取自己的线索…','meta'));}
  root.replaceChildren(el('p','正在读取当前线索…','meta'));$('more-followups').hidden=true;root.dataset.state='loading';
  try {
    const result=await api('/api/opportunities/followups?'+new URLSearchParams({state,limit:'10',...(more&&followupCursor?{after:followupCursor}:{})}));
    if(version!==followupVersion)return;
    const refreshed=more?await Promise.all(previousIds.map(id=>api('/api/opportunities/followups/'+encodeURIComponent(id)))):[];
    if(version!==followupVersion||session!==epoch)return;
    followupRows=[...refreshed.filter(row=>row.state===state),...result.items];root.replaceChildren();
    if(!followupRows.length)root.append(el('p',state==='saved'?'还没有保存线索。':'还没有不相关标记。','empty'));
    for(const row of followupRows)root.append(followupCard(row,version));
    followupCursor=result.next_cursor;$('more-followups').hidden=!followupCursor;root.dataset.state='done';
  } catch(error){if(version!==followupVersion)return;root.replaceChildren(el('p','未能读取自己的线索，请刷新重试。','empty'));root.dataset.state='error';followupCursor=null;followupRows=[];throw error;}
}
$('followup-state').addEventListener('change',event=>busy(null,()=>loadFollowups()));
$('refresh-followups').addEventListener('click',event=>busy(event.target,()=>loadFollowups()));
$('more-followups').addEventListener('click',event=>busy(event.target,()=>loadFollowups(true)));
