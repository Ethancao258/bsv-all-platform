/* BSV1 V2.7: three isolated store maps; protected staging; payments never verified. */
(() => {
'use strict';
const $=id=>document.getElementById(id);
const internalStage=location.pathname==='/pos';
if(internalStage)document.documentElement.classList.add('internal-stage-pos');
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const yuan=c=>'¥'+(Number(c||0)/100).toFixed(2);
const chinaTime=iso=>iso?new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}).format(new Date(iso)):'—';
const chinaFull=iso=>iso?new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}).format(new Date(iso)):'—';
let allStores=[], data=null, activeVisitId=null, page='map', transfer=null;
let deviceRequired=false, deviceRemembered=false, modalReturn=null;
const unresolvedActions=new Map();
const identityCsrf=()=>document.cookie.split('; ').find(x=>x.startsWith('bsv_csrf='))?.slice(9)||'';
const errorCopy={
  AUTH_REQUIRED:'请先在个人中心登录，再打开门店点单台。',
  ENGAGEMENT_INACTIVE:'任职尚未生效。请联系总部核对任职记录。',
  COMMON_TRAINING_REQUIRED:'基础培训尚未通过。请打开文森特学院完成课程和考试。',
  STORE_TRAINING_REQUIRED:'本门店的培训尚未通过。请完成该店课程和理论考试。',
  PRACTICAL_REQUIRED:'本门店的实操尚未通过。请联系培训官核验。',
  CREDENTIAL_INACTIVE:'本店资格已过期、撤销或需要复训。请查看学院权限。',
  POS_GRANT_REQUIRED:'尚未获得本店点单岗位权限。请向负责人核对授权。',
  SHIFT_UNCONFIRMED:'班次尚未确认。请打开学院与排班确认班次。',
  SHIFT_INACTIVE:'现在没有可用的本店班次。请核对排班和上班时间。',
  DEVICE_UNVERIFIED:'本机未登记、门店不匹配或已停用。请联系负责人核对设备。',
  STORE_UNAUTHORIZED:'当前账号不能进入这家店。请核对门店归属和权限。',
  IDENTITY_UNAVAILABLE:'暂时无法核对岗位与门店权限。请恢复连接后再试。',
};
const classified=(payload,status,fallback)=>Object.assign(new Error(errorCopy[payload.code]||payload.error||fallback),
                                                          {code:payload.code,status});
let focusedSeat=null, modalConfirm=null, modalCancel=null, busy=false, toastTimer, serverOffset=0, ageBucket='';
let criticalAcknowledged=new Set(),historyRange='today',auditRange='today',auditCategory='ALL',syncFailures=0,syncBackoffIndex=0,syncTimer=null,systemHealth=null,historyOffset=0;
let stateRefreshPromise=null,refreshPromise=null,stateGeneration=0;
// 纯数据驱动：邻接规则来自当前门店的 SQLite 地图快照。
function neighborGraph(){return data?.layout?.neighbors||{};}
const STAGELABEL={PENDING:'待出品',SERVED:'已上桌',CANCELLED:'已撤销'};
function nowMs(){return Date.now()+serverOffset;}
function elapsed(iso){return iso?Math.max(0,Math.floor((nowMs()-Date.parse(iso))/1000)):0;}
function duration(sec){const m=Math.floor(sec/60),s=Math.floor(sec%60);return (m>=60?Math.floor(m/60)+'小时':'')+(m%60)+'分'+String(s).padStart(2,'0')+'秒';}
function severity(sec){const t=data?.severity_thresholds||{};return sec>=t.service_critical?'critical':sec>=t.service_late?'late':sec>=t.service_warn?'warning':'normal';}
function shortDuration(sec){const n=Math.max(0,Math.round(sec));return `${Math.floor(n/60)}分${String(n%60).padStart(2,'0')}秒`;}
function waitLabel(seconds){const t=data?.severity_thresholds||{};return seconds>=t.service_critical?'严重超时 '+shortDuration(seconds-t.service_critical):seconds>=t.service_late?'已超时 '+shortDuration(seconds-t.service_late)+' · 严重超时倒计时 '+shortDuration(t.service_critical-seconds):seconds>=t.service_warn?'距超时 '+shortDuration(t.service_late-seconds):'正常等待 '+shortDuration(seconds);}
function bathroomStage(b){const at=b.last_clean_at||b.monitor_started_at;const seconds=at?elapsed(at):0;
 if(!b.last_clean_at)return {sev:seconds>=b.interval_seconds+data.severity_thresholds.bathroom_critical_after?'critical':'late',text:'首次待清洁 · 已等待 '+shortDuration(seconds)};
 const rem=b.interval_seconds-seconds,crit=data.severity_thresholds.bathroom_critical_after;
 if(rem<=-crit)return {sev:'critical',text:'严重逾期 '+shortDuration(-rem-crit)};
 if(rem<=0)return {sev:'late',text:'逾期 '+shortDuration(-rem)+' · 距严重 '+shortDuration(crit+rem)};
 if(rem<=data.severity_thresholds.bathroom_warn_before)return {sev:'warning',text:'距应清洁 '+shortDuration(rem)};
 return {sev:'normal',text:'距下次清洁 '+shortDuration(rem)};}
function seatCleaningStage(seat){if(seat.cleaning_state!=='DIRTY')return {sev:'normal',text:''};
 const a=seat.dirty_at?elapsed(seat.dirty_at):0,t=data.severity_thresholds;
 if(a>=t.seat_critical)return {sev:'critical',text:'严重逾期 '+shortDuration(a-t.seat_critical)};
 if(a>=t.seat_late)return {sev:'late',text:'清桌超时 '+shortDuration(a-t.seat_late)+' · 距严重 '+shortDuration(t.seat_critical-a)};
 if(a>=t.seat_warning)return {sev:'warning',text:'距清桌超时 '+shortDuration(t.seat_late-a)};
 return {sev:'late-soft',text:'待清桌 · 剩 '+shortDuration(t.seat_late-a)};}
function chinaDay(offset=0){const d=new Date(nowMs()-(data?.cut_minutes||0)*60000+offset*86400000);return new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(d);}
function getRangeParams(scope){const value=scope==='audit'?auditRange:historyRange;let a='',b='';
 if(value==='today')a=b=chinaDay();
 else if(value==='yesterday')a=b=chinaDay(-1);
 else if(value==='week'){a=chinaDay(-6);b=chinaDay();}
 else if(value==='month'){a=chinaDay().slice(0,8)+'01';b=chinaDay();}
 else {a=$(scope+'From')?.value||'';b=$(scope+'To')?.value||'';}
 return new URLSearchParams({from:a,to:b}).toString();}
function validateHistoryFilter(){
 if(historyRange==='custom'){
   const range=new URLSearchParams(getRangeParams('history')),from=range.get('from'),to=range.get('to')
 $('historyFrom').value=from;$('historyTo').value=to;
   if(!from||!to)throw new Error('请选择完整的开始和结束日期');
   if(from>to)throw new Error('结束日期不得早于开始日期');
 }
}
function taskSeverityClass(s){return s==='critical'?'critical':s==='warning'?'warning':s==='late'?'late':s==='late-soft'?'late-soft':'normal';}
function healthTone(status){return status==='正常'?'ok':status==='警告'?'warn':'error';}
function healthSummaryText(h){if(internalStage)return h?.status==='正常'?'点单服务可联系':'暂时无法确认点单服务';if(!h)return '本地系统：未检查';if(h.status!=='正常')return '本地系统：'+(h.status||'未检查');return Number(h.approved_quote_count||0)<1?'系统正常 · AJ售价待补齐':'本地系统：正常';}
function renderSystemHealth(){
 const login=$('loginSystemStatus'),badge=$('systemCheckBadge');
 if(internalStage&&login){
   login.replaceChildren();
   const summary=document.createElement('strong');
   summary.textContent=healthSummaryText(systemHealth);
   const info=document.createElement('span');
   info.textContent=deviceRequired?'请核对当前账号、门店权限和设备。':'请先在个人中心登录，再核对门店与员工 PIN。';
   login.append(summary,info);
 }
 if(login&&!internalStage){login.className='login-system-status '+(systemHealth&&systemHealth.status==='正常'&&Number(systemHealth.approved_quote_count||0)<1?'warn':systemHealth?healthTone(systemHealth.status):'warn');login.innerHTML=systemHealth?`<strong>系统自检：${esc(systemHealth.status)}</strong><span>数据库：${systemHealth.db_exists?'已找到':'缺失'}；V9 Excel：${systemHealth.excel_exists?'已找到':'缺失'}；V9同步：${systemHealth.catalog_sync?.imported_at?chinaFull(systemHealth.catalog_sync.imported_at):'未同步'}</span><span>${Number(systemHealth.approved_quote_count||0)<1?'AJ售价无效，暂不可形成有效金额订单':'请按本店销售权限操作'}；真实支付尚未连接。</span>`:'<strong>系统自检</strong><span>尚未完成检查</span>';}
 if(badge){badge.className='system-pill '+(systemHealth&&systemHealth.status==='正常'&&Number(systemHealth.approved_quote_count||0)<1?'warn':systemHealth?healthTone(systemHealth.status):'warn');badge.textContent=healthSummaryText(systemHealth);}
}
async function loadHealth(silent=false){
 try{systemHealth=await getJson('/api/health');renderSystemHealth();return systemHealth;}
 catch(e){systemHealth={status:'异常',message:e.message,checks:[]};renderSystemHealth();if(!silent)flash('系统自检失败：'+e.message,true);return systemHealth;}
}
function openHealthDialog(){
 const h=systemHealth||{status:'未检查',checks:[]};
 const rows=(h.checks||[]).map(x=>`<div class="health-item"><div><b>${esc(x.label)}</b><small>${esc(x.detail||'')}</small></div><span class="health-tag ${x.ok?'ok':'error'}">${x.ok?'正常':'异常'}</span></div>`).join('');
 dialog({eyebrow:'系统自检 · 当前工作台',title:'当前系统状态：'+(h.status||'未检查'),body:`<div class="health-list">${rows||'<div class="health-item"><div><b>暂无数据</b><small>请先执行系统自检</small></div><span class="health-tag warn">待检查</span></div>'}</div><p class="modal-caption">数据库：${esc(h.db_path||'—')}<br/>V9 Excel：${esc(h.excel_path||'—')}</p>`,confirmText:'重新自检',cancelText:'关闭',onConfirm:async()=>{await loadHealth();flash({title:'自检已更新',subject:healthSummaryText(systemHealth),detail:'收款机构未接入；结账登记不能作为到账凭证'});}});
}

function flash(msg,error=false,critical=false){
 const el=$('toast');el.replaceChildren();
 if(typeof msg==='object' && msg){
   const h=document.createElement('strong');h.className='toast-action';h.textContent=msg.title||'操作已记录';el.appendChild(h);
   if(msg.subject){const p=document.createElement('div');p.className='toast-subject';p.textContent=msg.subject;el.appendChild(p);}
   if(msg.amount!==undefined){const p=document.createElement('div');p.className='toast-amount';p.textContent=msg.amount;el.appendChild(p);}
   if(msg.detail){const p=document.createElement('div');p.className='toast-detail';p.textContent=msg.detail;el.appendChild(p);}
 }else{el.textContent=msg;}
 el.className='toast'+(error?' error':'')+(critical?' critical':'');clearTimeout(toastTimer);
 if(!critical){const chars=typeof msg==='object'?([msg.title,msg.subject,msg.amount,msg.detail].filter(Boolean).join(' ').length):String(msg).length;
 const ms=error?Math.min(7000,4700+Math.max(0,chars-40)*38):Math.min(6500,3500+Math.max(0,chars-38)*35);
 toastTimer=setTimeout(()=>el.classList.add('hidden'),ms);}
}
function isActiveCritical(e){
 if(!data)return false;
 if(e.category==='SERVICE')return data.visits.some(v=>v.lines.some(l=>l.id===e.entity_id && l.status==='PENDING' && l.created_at===e.cycle_key));
 if(e.category==='SEAT'){const seat=getSeat(e.entity_id);return seat?.cleaning_state==='DIRTY'&&seat.dirty_at===e.cycle_key;}
 if(e.category==='BATHROOM'){const b=data.bathrooms.find(x=>x.id===e.entity_id);return b&&(b.last_clean_at||b.monitor_started_at)===e.cycle_key;}
 return false;
}
function showPendingCritical(){const newest=(data?.alert_escalations||[]).find(e=>isActiveCritical(e)&&!criticalAcknowledged.has(e.id));
 if(newest&&$('criticalOverlay').classList.contains('hidden')&&$('modal').classList.contains('hidden'))displayCritical(newest);
}
function displayCritical(incident){if(!incident||criticalAcknowledged.has(incident.id))return;
 const title=incident.category==='SERVICE'?'出品严重超时':incident.category==='SEAT'?'桌位清洁严重超时':'卫生间清洁严重超时';
 $('criticalTitle').textContent=title;
 $('criticalDetail').textContent=incident.category==='SERVICE'?('立即处理 '+seatName(incident.detail.seat_id)+' 的待出品项目'):
 incident.category==='SEAT'?('立即清洁 '+seatName(incident.detail.seat_id)):('立即清洁 '+(incident.detail.label||'卫生间'));
 $('criticalOverlay').classList.remove('hidden');
 $('criticalGo').onclick=()=>{criticalAcknowledged.add(incident.id);$('criticalOverlay').classList.add('hidden');setPage(incident.category==='SERVICE'?'queue':'clean');};
}

function getSeat(id){return data?.seats.find(s=>s.id===id);}
function getVisit(id){return data?.visits.find(v=>v.id===id);}
function visitAt(seatId){return data?.visits.find(v=>v.seat_id===seatId);}
function seatName(id){return getSeat(id)?.label||id;}
function productionTask(lineId){return (data?.production_tasks||[]).find(t=>t.line_id===lineId);}
function myTask(t){return t && t.assigned_staff_id===data?.staff?.id;}
function lockedSeat(seatId){return (data?.seat_edit_locks||[]).find(l=>l.seat_id===seatId && l.staff_id!==data.staff.id);}
async function heartbeat(){if((internalStage&&!data?.fuse_live)||!data||busy)return;try{await send('/api/presence/heartbeat',{seat_id:activeVisitId?getVisit(activeVisitId)?.seat_id:null});await getState();render();}catch(e){if(!String(e.message).includes('正在处理另一项操作'))console.warn('presence heartbeat failed',e.message);}}
async function releaseSeat(seatId){if((internalStage&&!data?.fuse_live)||!seatId||!data)return;try{await send('/api/seats/release-edit',{seat_id:seatId});}catch(e){console.warn('release seat',e.message);}}
function pinyinMatch(p,query){const q=query.trim().toLowerCase();if(!q)return true;return String(p.initials||'').toLowerCase().startsWith(q)||[p.name,p.id,p.series,p.readable_sku].some(v=>String(v||'').toLowerCase().includes(q));}
function allPending(){return (data?.visits||[]).flatMap(v=>v.lines.filter(l=>l.status==='PENDING').map(l=>({...l,visit_id:v.id,seat_id:v.seat_id,guests:v.guests}))).sort((a,b)=>Date.parse(a.created_at)-Date.parse(b.created_at));}
async function getJson(path){
 let r;try{r=await fetch(path,{credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(8000)});}catch(e){throw new Error(e?.name==='TimeoutError'?'请求超时，请检查连接后重新刷新。':'暂时无法获取结果。请检查连接后刷新页面。');}
 let j;try{j=await r.json();}catch{throw new Error('暂时无法读取页面资料。请刷新页面后再试。');}
 if(!r.ok){
   if(r.status===401||(deviceRequired&&path==='/api/state'&&[403,503].includes(r.status))){
     showLogin();
     if(deviceRequired&&j.code)$('loginError').textContent=classified(j,r.status,'请重新核验本店权限。').message;
   }
   throw classified(j,r.status,'暂时无法读取资料，请核对后再试。');
 }return j;
}
function invalidateStateContext(){stateGeneration++;stateRefreshPromise=null;refreshPromise=null;}
function getState(){
 if(stateRefreshPromise)return stateRefreshPromise;
 const generation=stateGeneration;
 const request=(async()=>{const s=await getJson('/api/state');if(generation!==stateGeneration)throw new Error('登录或门店已切换，请重新同步。');serverOffset=s.server_time_ms-Date.now();data=s;return s;})();
 const pending=request.finally(()=>{if(stateRefreshPromise===pending)stateRefreshPromise=null;});
 stateRefreshPromise=pending;return pending;
}
function uncertain(id){
 if(deviceRequired){
   const details=$('pos-command-review');
   details.open=true;
   $('pos-command-id').value=id;
   $('pos-command-result').textContent='结果暂未确认。请先查询记录，避免重复提交。';
 }
 return new Error('结果暂未确认，请先查看提交编号 '+id+' 再重试。');
}
$('pos-command-form').onsubmit=async event=>{
 event.preventDefault();
 const button=event.submitter,result=$('pos-command-result'),id=$('pos-command-id').value.trim();
 button.disabled=true;result.textContent='正在核对提交记录…';
 try{
   const response=await fetch('/api/pos/commands/'+encodeURIComponent(id),
     {credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(11000)});
   const body=await response.json();
   if(response.ok&&body.status==='CONFIRMED'){
     for(const [intent,key] of unresolvedActions)if(key===id)unresolvedActions.delete(intent);
     result.textContent='这次提交已确认，请重新查看当前记录。';
   }else if(response.status===404&&body.status==='NOT_CONFIRMED'){
     result.textContent='暂未找到确认记录。请核对编号和当前门店，再决定是否重试。';
   }else result.textContent='暂时无法核对这次提交，请确认登录状态后再试。';
 }catch{result.textContent='暂时无法核对这次提交，请检查连接后再试。';}
 finally{button.disabled=false;}
};
async function send(path,params={}){
 if(busy)throw new Error('当前正在处理另一项操作');
 busy=true;
 try{
   const intent=JSON.stringify([path,params]);
   const id=unresolvedActions.get(intent)||(globalThis.crypto?.randomUUID?.()||('bsv-'+Date.now()+'-'+Math.random().toString(36).slice(2)));
   if(unresolvedActions.size>=32&&!unresolvedActions.has(intent))unresolvedActions.delete(unresolvedActions.keys().next().value);
   unresolvedActions.set(intent,id);
   if(internalStage)flash('正在处理…',false,true);
   let response,j;
   try{
     response=await fetch(path,{method:'POST',credentials:'same-origin',signal:AbortSignal.timeout(11000),headers:{'Content-Type':'application/json','X-BSV-CSRF':data?.csrf||''},body:JSON.stringify({...params,_action_id:id})});
     j=await response.json();
   }catch{throw uncertain(id);}
   if(response.status<500)unresolvedActions.delete(intent);
   if(!response.ok){
     if(response.status===401){
       showLogin();
       throw new Error('登录已过期，请重新登录后继续。');
     }
     if(response.status>=500){
       if(j.code==='IDENTITY_UNAVAILABLE'){
         if(deviceRequired)showLogin();
         throw classified(j,response.status,'身份核对暂不可用。');
       }
       throw uncertain(id);
     }
     if(response.status===403&&j.error==='集团身份未授权此操作')throw new Error('当前账号不能执行这项操作。请联系总部核对门店权限。');
     if(deviceRequired&&response.status===403&&errorCopy[j.code]){
       showLogin();$('loginError').textContent=errorCopy[j.code];
     }
     throw classified(j,response.status,'操作失败，请核对记录后再试。');
   }
   if(internalStage)$('toast').classList.add('hidden');
   if($('pos-command-id').value===id){$('pos-command-review').open=false;$('pos-command-result').textContent='已确认本次操作'}
   return j;
 }finally{busy=false;}
}
async function refresh(preserve=false){
 if(refreshPromise)return refreshPromise;
 const task=(async()=>{
 if(preserve&&$('memo')?.value)return;if(preserve && ['memberLast4','memo','quickProductSearch'].includes(document.activeElement?.id))return;
 const oldScroll=document.querySelector('#orderPanel .order-content')?.scrollTop||0;
 const quickBefore=$('quickProductSearch'),searchText=quickBefore?.value||'',searchFocused=document.activeElement===quickBefore;
 await getState();
 try { if(data?.cashier){const r=await sqbCall("routes");data.sqb_live=r.live;data.sqb_order=r.order;} } catch {}
 if(activeVisitId&&!getVisit(activeVisitId))activeVisitId=null;render();
 const newContent=document.querySelector('#orderPanel .order-content');if(newContent)newContent.scrollTop=oldScroll;
 const quickAfter=$('quickProductSearch');if(quickAfter&&searchText){quickAfter.value=searchText;quickAfter.dispatchEvent(new Event('input'));if(searchFocused)quickAfter.focus();}
 sqbSettingsButton();
 showPendingCritical();
 })();
 refreshPromise=task;
 try{return await task;}finally{if(refreshPromise===task)refreshPromise=null;}
}
function safe(fn){return async(...args)=>{try{await fn(...args);}catch(e){flash(e.message,true);}};}
function showLogin(){invalidateStateContext();clearTimeout(syncTimer);syncTimer=null;window.bsvCurrentStore=null;$('handover')?.remove();document.documentElement.classList.remove('fuse');if(data)unresolvedActions.clear();if(guideShown())guideClose();document.documentElement.classList.remove('bsv-logged-in');data=null;activeVisitId=null;focusedSeat=null;transfer=null;$('appPage').classList.add('hidden');$('loginPage').classList.remove('hidden');}
function showApp(){$('loginPage').classList.add('hidden');$('appPage').classList.remove('hidden');document.documentElement.classList.add('bsv-logged-in');scheduleSync();}
function closeDialog(){
 $('modal').classList.add('hidden');$('seatOuterNav').classList.add('hidden');
 document.documentElement.classList.remove('pos-modal-open');
 $('loginPage').inert=false;$('appPage').inert=false;
 const restore=modalReturn;modalReturn=null;
 if(restore?.isConnected&&restore.getClientRects().length&&!restore.disabled)restore.focus({preventScroll:true});
 else if(!$('loginPage').classList.contains('hidden'))$('loginDistrict').focus({preventScroll:true});
 else $('refreshBtn').focus({preventScroll:true});
 modalConfirm=null;modalCancel=null;
}
function dialog({eyebrow='BSV1 · 请确认',title='请确认',body='',confirmText='确认',cancelText='返回',danger=false,kind='',onConfirm,onCancel}){
 clearTimeout(toastTimer);$('toast').classList.add('hidden');
 $('modalResult').textContent='';
 $('modalEyebrow').textContent=eyebrow;$('modalTitle').textContent=title;$('modalBody').innerHTML=body;
 $('modalConfirm').textContent=confirmText;$('modalCancel').textContent=cancelText;
 $('modalConfirm').className=danger?'danger-button':'primary';modalConfirm=onConfirm;modalCancel=onCancel;
 if($('modal').classList.contains('hidden'))modalReturn=document.activeElement;
 $('modal').dataset.kind=kind;
 document.documentElement.classList.add('pos-modal-open');
 $('loginPage').inert=true;$('appPage').inert=true;
 $('modal').classList.remove('hidden');$('modalConfirm').focus({preventScroll:true});
}
$('modalConfirm').addEventListener('click',async()=>{
 if(busy||$('modalConfirm').disabled)return;
 const fn=modalConfirm;
 const button=$('modalConfirm'),original=button.textContent;
 button.disabled=true;
 $('modalCancel').disabled=true;
 $('modalResult').textContent='正在处理…';
 button.textContent='正在处理…';
 try{if(fn)await fn();closeDialog();showPendingCritical();}
 catch(error){
   $('modalResult').textContent=error.message;
   if(error.code){
     const details=document.createElement('details'),summary=document.createElement('summary'),code=document.createElement('p');
     summary.textContent='查看问题编号';code.textContent=error.code;details.append(summary,code);$('modalResult').append(details);
   }
   if(document.activeElement===button||!document.activeElement)$('modalResult').focus();
   try{if(data)await refresh();}catch{ /* The local feedback remains visible when refreshing fails. */ }
 }finally{
   button.disabled=false;
   $('modalCancel').disabled=false;
   button.textContent=original;
 }
});
$('modalCancel').addEventListener('click',()=>{const fn=modalCancel;closeDialog();if(fn)fn();});
function wireLocation(){const ds=[...new Set(allStores.map(x=>x.district))];$('loginDistrict').innerHTML='<option value="">请选择地区</option>'+ds.map(x=>`<option value="${esc(x)}">${esc(x)}</option>`).join('');}
function storesForDistrict(d){return allStores.filter(s=>s.district===d);}
function selectRequestedStore(){
 if(!deviceRequired)return;
 const selected=new URLSearchParams(location.search).get('store');
 const shop=allStores.find(s=>s.id===selected);
 if(!shop)return;
 const district=$('loginDistrict'),store=$('loginStore');
 district.value=shop.district;district.dispatchEvent(new Event('change'));
 store.value=shop.id;store.dispatchEvent(new Event('change'));
}
$('loginDistrict').addEventListener('change',()=>{const v=$('loginDistrict').value;const s=storesForDistrict(v);
 $('loginStore').disabled=!v;$('loginStore').innerHTML='<option value="">请选择具体门店</option>'+s.map(x=>`<option value="${esc(x.id)}">${esc(x.name)}（${esc(x.business_type)}）</option>`).join('');$('loginStorePreview').textContent=v?'请进一步选择具体门店':'尚未选择门店';});
$('loginStore').addEventListener('change',()=>{const s=allStores.find(x=>x.id===$('loginStore').value);
 $('loginStorePreview').innerHTML=s?`<strong>${esc(s.district)} · ${esc(s.name)}</strong><span>${esc(s.business_type)} · ${esc(s.id)} · ${s.layout_ready?'已有座位图':'图纸待导入'}</span>`:'尚未选择门店';});
function applyDeviceSettings(config){
 deviceRequired=internalStage&&config.device_required===true;
 const enter=$('loginForm').querySelector('button[type="submit"]');
 if(enter&&config.r5_read_only)enter.textContent='进入门店查阅 · 点单暂未开放';
 deviceRemembered=deviceRequired&&config.device_remembered===true;
 const needsDevice=deviceRequired&&!deviceRemembered;
 $('device-entry').classList.toggle('hidden',!deviceRequired);
 $('pos-command-review').classList.toggle('hidden',!deviceRequired);
 $('device-credentials').classList.toggle('hidden',!needsDevice);
 $('device-forget').classList.toggle('hidden',!deviceRemembered);
 $('device-caption').textContent=deviceRemembered?'本机已有登记记录。登录时仍会实时核验。':'首次使用这台设备，请输入负责人提供的编号和设备口令。';
 for(const [input,label] of [['staffCode','legacy-code-label'],['staffPin','legacy-pin-label']]){
   $(label).classList.toggle('hidden',deviceRequired);
   $(input).disabled=deviceRequired;
   $(input).required=!deviceRequired;
 }
 for(const id of ['device-id','device-token']){
   $(id).disabled=!needsDevice;
   $(id).required=needsDevice;
 }
 if(deviceRequired){
   const note=$('loginPage').querySelector('.stage-pos-note');
   note.textContent='正在核对当前身份…';
   fetch('/api/v1/identity/me',{credentials:'same-origin',cache:'no-store',signal:globalThis.AbortSignal?.timeout?.(7000)}).then(async r=>{
     if(r.status===401){const a=document.createElement('a');a.href='/staff';a.textContent='前往个人中心登录';note.replaceChildren('尚未登录或会话已过期。',a);return;}
     if(!r.ok)throw Error();
     const m=await r.json();
     note.textContent=m.active===true&&m.tr_code?'已登录 · '+[m.display_label,m.emp_code||m.tr_code].filter(Boolean).join(' · '):'账号已登录，任职状态待核验。';
   }).catch(()=>{note.textContent='暂时无法核实当前身份，请检查连接后刷新。';});
   $('logoutBtn').textContent='锁定 / 换员工';
 }
}
$('device-forget').onclick=safe(async()=>{
 const response=await fetch('/api/pos/device-forget',{method:'POST',credentials:'same-origin',signal:AbortSignal.timeout(11000),
  headers:{'Content-Type':'application/json','X-CSRF-Token':identityCsrf()},body:'{}'});
 if(!response.ok)throw classified(await response.json(),response.status,'暂时无法确认设备登记已清除。');
 applyDeviceSettings(await getJson('/api/bootstrap'));flash('已清除本机登记。遗失设备须由负责人撤销设备权限。');
});
$('loginForm').addEventListener('submit',e=>{
 e.preventDefault();
 const s=allStores.find(x=>x.id===$('loginStore').value),code=$('staffCode').value.trim(),pin=$('staffPin').value;
 if(!s||s.district!==$('loginDistrict').value){$('loginError').textContent='请先完整选择地区和具体门店';return;}
 if(!deviceRequired&&(!code||!pin)){$('loginError').textContent='请输入员工代码和 PIN';return;}
 const payload={store_id:s.id,confirmed_store_id:s.id};
 if(!deviceRequired){payload.staff_code=code;payload.pin=pin;}
 else if(!deviceRemembered){payload.device_id=$('device-id').value.trim();payload.device_token=$('device-token').value;}
 $('loginError').textContent='';
 dialog({kind:'store-login',eyebrow:'门店核对',title:'你确认正在这家店工作吗？',
 body:`<div class="confirm-store"><strong>${esc(s.name)}</strong><span>${esc(s.district)} · ${esc(s.id)}</span></div><p class="modal-caption">本次只能进入这家店。选错可返回修改。</p>`,
 confirmText:'进入门店点单',cancelText:'返回修改',onConfirm:async()=>{
   let response,result;
   try{
     response=await fetch(deviceRequired?'/api/pos/device-login':'/api/login',{method:'POST',credentials:'same-origin',
       signal:AbortSignal.timeout(11000),headers:{'Content-Type':'application/json','X-CSRF-Token':identityCsrf()},body:JSON.stringify(payload)});
     result=await response.json();
   }catch{throw new Error('暂时无法确认登录结果。请刷新页面核对。');}
   if(!response.ok){
     if(response.status===403&&!deviceRequired)throw new Error('请先在个人中心登录，再向总部核对这家店的点单权限。');
     throw classified(result,response.status,'暂时无法确认登录，请检查权限与连接。');
   }
   $('staffPin').value='';$('device-token').value='';
   try{await getState();}catch{throw new Error('门店已通过核验，工作清单暂未载入。请刷新页面。');}
   if(deviceRequired)deviceRemembered=true;
   showApp();render();flash('已进入 '+s.name+'。请选择要点单的座位。');
 }});
});
function renderCatalogSummary(){
 const sync=data?.catalog_sync;
 const version=sync?.source_sha?sync.source_sha.slice(0,12):'未导入';
 const imported=sync?.imported_at?new Date(sync.imported_at).toLocaleString('zh-CN'):'暂无更新时间';
 $('catalogSummary').innerHTML=`<span>资料来源 <b>${esc(version)}</b></span><span>最近导入 <b>${esc(imported)}</b></span><span>资料可查不代表允许销售</span>`;
}
function renderCatalogSource(source){
 if(!source)return;
 const version=source.sha256?String(source.sha256).slice(0,12):'未知';
 const imported=source.imported_at?new Date(source.imported_at).toLocaleString('zh-CN'):'暂无更新时间';
 const label=source.source==='postgresql'?'PostgreSQL 17':'SQLite兼容资料';
 $('catalogSummary').innerHTML=`<span>资料读取自 <b>${esc(label)} · ${esc(version)}</b></span><span>最近导入 <b>${esc(imported)}</b></span><span>导入原始资料不代表允许销售</span>`;
}
let catalogSearchRequest=0;
async function renderCatalogList(){
 if(!data)return;
 const term=($('catalogSearch').value||'').trim(),kind=$('catalogDomain').value,request=++catalogSearchRequest;
 const list=$('catalogList');
 if(!term){list.innerHTML='<div class="catalog-empty">输入名称、固定ID或分类开始查询</div>';return;}
 list.innerHTML='<div class="catalog-empty">正在查询集团酒水资料…</div>';
 try{
  const result=await getJson('/api/v1/catalog/products?q='+encodeURIComponent(term)+'&domain='+encodeURIComponent(kind));
  if(request!==catalogSearchRequest)return;
  renderCatalogSource(result.source);
  list.innerHTML=result.items.length?result.items.map(p=>`<button type="button" class="catalog-item" data-cid="${esc(p.id)}">
   <span class="catalog-item-main"><b>${esc(p.name)}</b><small>${esc(p.id)} · ${esc(p.series||p.domain)}</small></span>
   <span class="catalog-item-status ${p.sale_enabled?'ready':'pending'}">${p.sale_enabled?'已获准销售':'资料可查 · 未获销售授权'}</span></button>`).join(''):'<div class="catalog-empty">没有符合条件的资料</div>';
  list.querySelectorAll('[data-cid]').forEach(b=>b.onclick=()=>showCatalogItem(b.dataset.cid));
 }catch(e){if(request===catalogSearchRequest)list.innerHTML='<div class="catalog-empty">查询失败：'+esc(e.message)+'。请检查连接后重试。</div>';}
}
function catalogFields(fields){
 return Object.entries(fields||{}).filter(([k,v])=>v!==undefined&&v!==null&&String(v).trim())
  .map(([k,v])=>`<div class="catalog-detail-row"><b>${esc(k)}</b><p>${esc(String(v))}</p></div>`).join('');
}
async function showCatalogItem(id){
 try{
  const r=await getJson('/api/v1/catalog/products/'+encodeURIComponent(id));const f=r.fields||{};
  let tutorial=null;
  if(id.startsWith('C')||id.startsWith('P')){try{tutorial=await getJson('/api/v1/catalog/products/'+encodeURIComponent(id)+'/recipe');}catch(e){tutorial={warning:e.message};}}
  const source=r.source||{},stamp=source.imported_at||'未导入';
  const sections=[['身份与分类',['商品ID','商品名称','销售系列','英文名称','套餐名称','套餐包含内容','物料名称','类别','规格']],
   ['配方和制作',['配方文字','单品配方','完整制作步骤','寻酒指引','杯具','制作时长（秒）','操作方式','制作要求','产品故事']],
   ['审核状态',['内容审核状态','上架状态','审核状态','销售状态','审批状态','业务审批状态']]];
  const semantic=r.attributes||{};
  const semanticHtml=Object.keys(semantic).length?`<section class="catalog-detail-section"><h3>标准字段</h3>${catalogFields(semantic)}</section>`:'';
  const details=semanticHtml+sections.map(([title,keys])=>{const pairs=keys.filter(k=>f[k]!==undefined&&f[k]!==null&&String(f[k]).trim());
   return pairs.length?`<section class="catalog-detail-section"><h3>${esc(title)}</h3>${pairs.map(k=>`<div class="catalog-detail-row"><b>${esc(k)}</b><p>${esc(String(f[k]))}</p></div>`).join('')}</section>`:'';}).join('');
  const photos=tutorial?.photos||{};
  const photoHtml=Object.entries(photos).filter(([kind,p])=>p.available&&['materials','final'].includes(kind)).map(([kind,p])=>p.available?`<figure><img loading="lazy" alt="${esc(p.filename||kind)}" src="/api/production/photo?product_id=${encodeURIComponent(id)}&kind=${encodeURIComponent(kind)}"><figcaption>${esc(p.filename)}</figcaption></figure>`:'').join('');
  const recipeHtml=tutorial?`<section class="catalog-detail-section"><h3>配方耗用工序（按Excel出品ID关联）</h3>${(tutorial.recipe_operations||[]).map(x=>`<article><b>${esc(x.record_id)} · ${esc(x.material_link_status)}</b>${catalogFields(x.fields)}${x.material?'<h4>固定ID物料：'+esc(x.material.id)+' · '+esc(x.material.name)+'</h4>'+catalogFields(x.material.fields):''}</article>`).join('')||'<p>暂无通过出品固定ID关联的工序记录。</p>'}</section>
   <section class="catalog-detail-section"><h3>可用产品图片</h3>${photoHtml||'<p>Excel关联的图片素材当前不可用。</p>'}</section>`: `<section class="catalog-detail-section"><h3>制作指引</h3><p>${esc(tutorial?.warning||'制作资料暂不可用。')}</p></section>`;
  const meta=`<p class="small-muted">资料源版本 SHA256：${esc(source.sha256||'未知')} · 最近导入：${esc(stamp)}</p>`;
  const sale=r.sale_enabled?'已核准可按当前POS规则销售':'资料可查，但当前未获销售授权';
  $('catalogDetailBody').innerHTML=`<p class="eyebrow">BSV ALL · ${esc(id)} · 只读资料</p><h2>${esc(r.name)}</h2><div class="catalog-detail-state">${esc(sale)}</div>${details||catalogFields(f)}
   <details class="catalog-all-fields"><summary>查看Excel全部原始字段（${Object.keys(f).length}项）</summary>${catalogFields(f)}</details>
   ${r.store_research?.length?'<section class="catalog-detail-section"><h3>套餐门店研究情景（未审批，不自动上架）</h3>'+r.store_research.map(item=>'<h4>'+esc(item.section)+' · Excel第'+esc(item.source_row)+'</h4>'+catalogFields(item.fields)).join('')+'</section>':''}
   ${recipeHtml}
   ${r.withheld_fields?.length?'<p class="small-muted">为保护采购权限，以下字段未向普通POS展示：'+esc(r.withheld_fields.join('、'))+'</p>':''}
   ${r.production_standard_approved===false?'<p class="small-muted">该半成品的储存、运输或效期标准尚未核准，不能作为有效操作标准。</p>':''}
   ${meta}<p class="small-muted">查询不会创建订单或改变销售状态；未审批资料不会自动上架。</p>`;
  $('catalogDetailModal').classList.remove('hidden');
 }catch(e){flash(e.message,true);}
}
function register(v){
 if(data.sqb_live){return sqbRegister(v);}
 return manualRegister(v);
}
function manualRegister(v){
 const due=v.total_cents-v.registered
 dialog({title:seatName(v.seat_id)+' · 登记已收款',eyebrow:'仅在现金或商户后台确认到账后登记',
 body:`<h2>待登记 ${yuan(due)}</h2><label>金额（元）<input id="fen" inputmode="decimal" value="${(due/100).toFixed(2)}"></label><label>收款方式<select id="channel"><option value="CASH">现金</option><option value="WECHAT">微信（含收钱吧）</option><option value="ALIPAY">支付宝（含收钱吧）</option></select></label><label>非现金必填商户流水号<input id="reference" autocomplete="off" placeholder="不要输入顾客付款码"></label>此操作不发起扣款。结果未知请先查原单。`,
 confirmText:'确认已收并登记',onConfirm:async()=>{
 const val=$('fen').value.trim()
 if(!/^\d{1,7}(\.\d{1,2})?$/.test(val))throw Error('请填写正确金额')
 const [n,f='']=val.split('.'),amount=Number(n)*100+Number(f.padEnd(2,'0'))
 if(!amount||amount>due)throw Error('金额超过待登记余额或为零')
 const res=await send('/api/checkouts/register',{visit_id:v.id,payment_method:$('channel').value,amount_cents:amount,reference_id:$('reference').value.trim()})
 closeDialog();await refresh();flash('已登记 · 剩余 '+yuan(res.payment.remaining_cents))}})
}
function closeVisit(v){
 dialog({title:seatName(v.seat_id)+' · 离店并转待清洁',eyebrow:'核对实际收款，人工登记未经平台核验',
 body:v.lines.filter(l=>l.status!=='CANCELLED').map(l=>`<p>${esc(l.product_name_snapshot)} ×${l.quantity} · ${yuan(l.quantity*l.price_cents)}</p>`).join('')+`<h2>应收 ${yuan(v.total_cents)} · 已登记 ${yuan(v.registered)}</h2>`,
 confirmText:'确认结清并离店',onConfirm:async()=>{await send('/api/visits/close',{visit_id:v.id});activeVisitId=null;await refresh();await showReceipt(v.id,false);flash('已离店，请清桌')}})
}
function voucher(v){
 dialog({title:'记录平台券 · '+seatName(v.seat_id),eyebrow:'仅追踪待办，不调用平台、不抵扣账款',
 body:`<select id="via"><option>美团</option><option>抖音</option><option>点评</option><option>收钱吧</option></select><input id="vref" placeholder="平台订单号，禁止输入券密"><select id="vstate"><option value="PENDING">添加待核销提醒</option>${data.cashier?'<option value="MANUAL">已在平台核销，人工移出待办</option>':''}</select>`,
 confirmText:'保存记录',onConfirm:async()=>{await send('/api/pos/voucher',{visit_id:v.id,provider:$('via').value,ref:$('vref').value.trim(),state:$('vstate').value});await refresh()}})
}
function toolsPanel(){
 const rows=data.visits.map(v=>`<p><b>${esc(seatName(v.seat_id))}</b> · 待登记 ${yuan(v.total_cents-v.registered)} · 草稿 ${v.drafts.length} · 待送达 ${v.lines.filter(l=>l.status==='PENDING').length} ${v.vouchers.map(x=>' 待核 '+esc(x.provider)+' …'+esc(x.tail)).join('')}</p>`).join('')
 dialog({title:'交接 · '+data.store.name,eyebrow:'按门店查看 · 平台扣款与核销未接通',body:`${rows||'暂无进行中桌次'}<p>待清桌 ${data.seats.filter(x=>x.cleaning_state==='DIRTY').length} · 卫生间请看清洁任务</p>${data.can_report?'<input id="fromDay" type="date"><input id="toDay" type="date"><button id="doReport">按营业日查询</button><div id="money"></div>':''}<h3>座位列表</h3><div id="seatList"></div>`,confirmText:'回到点单',onConfirm:()=>setPage('map')})
 for(const x of data.seats.filter(x=>x.enabled&&data.store.layout_ready)){
 const b=document.createElement('button');b.textContent=x.label+' · '+(visitAt(x.id)?'在店':x.cleaning_state==='DIRTY'?'待清洁':'空闲');b.onclick=()=>{closeDialog();setPage('map');clickSeat(x.id)};$('seatList').append(b)}
 if($('doReport'))$('doReport').onclick=safe(async()=>{
 const a=$('fromDay').value,b=$('toDay').value
 if(!a||!b||b<a)throw Error('请选择开始和结束营业日')
 const x=await getJson('/api/history?business_from='+a+'&business_to='+b)
 $('money').textContent=x.basis+' '+yuan(x.net)+'\n'+x.rows.map(r=>[r.day,r.channel,r.kind,r.n+'笔',yuan(r.cents)].join(' · ')).join('\n')})
}

function render(){if(!data)return;
 window.bsvCurrentStore=data.store.id;document.querySelector('[data-page=history]').style.setProperty('display',data.can_report?'flex':'none','important')
 document.documentElement.classList.toggle('fuse',!!data.fuse_live)
 if(!$('handover')&&data.fuse_live){
 const b=document.createElement('button');b.id='handover';b.className='nav-button';b.onclick=toolsPanel;document.querySelector('.side-nav').append(b)
 }
 if($('handover'))$('handover').textContent='交接 / 列表 · 待核 '+data.visits.reduce((s,v)=>s+v.vouchers.length,0)

 $('storeIdentity').textContent=data.store.district.replace('北京市','北京')+' · '+data.store.name;
 $('staffIdentity').textContent=data.staff.code+' · '+data.store.id;
 $('workEyebrow').textContent='BSV1 · '+data.store.id+' · '+data.store.district;
 $('storeSubhead').textContent=data.store.business_type+' · 本会话仅属于 '+data.store.name;
 const visits=data.visits, pending=allPending(),dirty=data.seats.filter(x=>x.cleaning_state==='DIRTY' && x.enabled);
 $('statSeats').innerHTML=`${visits.length}<span> / ${data.seats.filter(x=>x.enabled).length} 可用位置</span>`;
 const maximum=data.store.design_max_guests;
 $('statGuests').innerHTML=`${visits.reduce((n,v)=>n+v.guests,0)}<span> ${maximum?'/ '+maximum+' 图纸设计上限':'/ 上限未导入'}</span>`;
 $('statVisits').textContent=pending.length+' 待出品';
 $('queueBadge').textContent=pending.length?pending.length:'';
 const overdueBathroom=data.bathrooms.filter(b=>!b.last_clean_at||elapsed(b.last_clean_at)>=b.interval_seconds);
 $('cleanBadge').textContent=dirty.length+overdueBathroom.length||'';
 renderAlerts(pending,dirty,overdueBathroom);renderFloor();renderTransferBanner();renderGroups();renderOrderPanel();renderVisits();renderQueue();renderCleaning();renderAudit();renderCatalogSummary();renderSystemHealth();
 for(const b of document.querySelectorAll('.nav-button'))b.classList.toggle('active',b.dataset.page===page);
 $('pageMap').classList.remove('hidden');
 for(const k of ['Catalog','Orders','Queue','Clean','History','Audit'])$('page'+k).classList.toggle('hidden',page!==k.toLowerCase());
 $('detailSheet').classList.toggle('hidden',page==='map');
 $('detailHeading').textContent=({catalog:'统一商品资料库',orders:'进行中桌次',queue:'全店待出品队列',clean:'清洁与复位',history:'历史结账记录',audit:'员工操作记录'})[page]||'';
 $('pageTitle').textContent='座位点单 · '+data.store.name;
}
function renderAlerts(pending,dirty,overdue){const el=$('alertStrip');let bits=[];
 const latePending=pending.filter(x=>['late','critical'].includes(severity(elapsed(x.created_at))));
 if(latePending.length)bits.push('<button class="alert-pill danger" data-goto="queue">请立即制作并送达 '+esc(seatName(latePending[0].seat_id))+' 的待出品商品'+(latePending.length>1?' 等'+latePending.length+'项':'')+'</button>');
 if(overdue.length)bits.push('<button class="alert-pill danger" data-goto="clean">卫生间需清洁 · '+overdue.length+'</button>');
 if(dirty.length)bits.push('<button class="alert-pill danger" data-goto="clean">请清理 '+dirty.slice(0,2).map(x=>esc(x.label)).join('、')+(dirty.length>2?' 等'+dirty.length+'处':'')+'</button>');
 for(const v of data.visits.filter(v=>v.drafts.length))bits.push('<button class="alert-pill draft-warning" data-seat="'+esc(v.seat_id)+'">？ '+esc(seatName(v.seat_id))+' 有 '+v.drafts.length+' 项待下单商品</button>');
 const activeCr=(data.alert_escalations||[]).filter(isActiveCritical);
 if(activeCr.length){const x=activeCr[0];const loc=x.category==='BATHROOM'?(x.detail.label||'卫生间'):seatName(x.detail.seat_id);
 const verb=x.category==='SERVICE'?'立即制作并送达':'立即清洁';
 bits.unshift('<button class="alert-pill critical" data-goto="'+(x.category==='SERVICE'?'queue':'clean')+'">严重超时 · '+verb+' '+esc(loc)+(activeCr.length>1?'（共'+activeCr.length+'项）':'')+'</button>');}
 if(!bits.length)bits.push('<span class="quiet-alert">暂无需要立即处理的任务</span>');
 el.innerHTML=bits.join('');el.querySelectorAll('[data-goto]').forEach(b=>b.onclick=()=>setPage(b.dataset.goto));
 el.querySelectorAll('[data-seat]').forEach(b=>b.onclick=()=>{setPage('map');clickSeat(b.dataset.seat);});
}
function seatNavigation(){const active=getSeat(focusedSeat);if(!active)return {prev:null,next:null};
 const graph=neighborGraph(),cfg=graph[active.id]||{};
 const ok=id=>id && getSeat(id)?.enabled?getSeat(id):null;
 // Explicit position graph: bartender viewpoint, never derive from SVG coordinates or alphabetical order.
 let prev=ok(cfg.left),next=ok(cfg.right);
 if(!prev && cfg.left){const nested=graph[cfg.left];prev=ok(nested?.left);}
 if(!next && cfg.right){const nested=graph[cfg.right];next=ok(nested?.right);}
 return {prev,next};}
function renderSeatNav(){const el=$('seatNavigator');const s=getSeat(focusedSeat);
 if(!s||!s.enabled){el.innerHTML='<span class="small-muted">点选座位后，这里出现大号座位编号及左右切换键</span>';return;}
 const n=seatNavigation();el.innerHTML=`<div class="nav-seat-info"><span>当前指向</span><strong>${esc(s.label)}</strong><small>${visitAt(s.id)?'正在使用':s.cleaning_state==='DIRTY'?'需要清桌':'可点单'}</small></div>
 <button id="navPrev" class="outline nav-seat-btn">← ${esc(n.prev?.label||'上一位')}</button>
 <button id="navSelect" class="primary nav-seat-btn">确认选择 ${esc(s.label)}</button>
 <button id="navNext" class="outline nav-seat-btn">${esc(n.next?.label||'下一位')} →</button>`;
 $('navPrev').disabled=!n.prev;$('navNext').disabled=!n.next;
 $('navPrev').onclick=()=>n.prev&&selectFocused(n.prev.id);$('navNext').onclick=()=>n.next&&selectFocused(n.next.id);$('navSelect').onclick=()=>clickSeat(focusedSeat);
}
function selectFocused(id){focusedSeat=id;renderSeats();renderSeatNav();}
function renderFloor(){if($('hqEntry'))$('hqEntry').style.display=(data?.staff?.can_manage_hq?'inline-block':'none');const allowed=Boolean(data.store.layout_ready),floor=$('floorStage');
 floor.classList.toggle('hidden',!allowed);$('groupControls').classList.toggle('hidden',!allowed);
 const scroll=floor.parentElement;let p=$('layoutPlaceholder');if(!p){p=document.createElement('div');p.id='layoutPlaceholder';p.className='layout-placeholder';scroll.appendChild(p);}
 p.classList.toggle('hidden',allowed);p.innerHTML=allowed?'':`<strong>${esc(data.store.name)} · 本店座位图待导入</strong><p>门店档案已建立，座位管理暂不可用。</p><p>禁止跨店点单。后续上传本店图纸并校验座位代码后才开放使用。</p>`;
 $('seatNavigator').classList.toggle('hidden',!allowed);$('bathroomLayer').classList.toggle('hidden',!allowed || !data.bathrooms.length);
 if(allowed){
   const artKey=data.store.id+':'+(data.layout?.version||0),current=floor.querySelector('.floor-svg');
   if(floor.dataset.drawnFor!==artKey){
     const img=document.createElement('img');img.className='floor-svg';img.alt=data.store.name+'的门店平面图';
     // 浏览器只请求当前登录门店的 SVG，服务器会验证会话和门店权限。
     img.src=data.layout?.background_url||'';
     img.addEventListener('error',()=>{
       // Never show a stale floorplan from another store after an image load failure.
       img.alt='本店底图加载失败，请刷新页面或联系管理员';
       img.classList.add('floor-art-error');
     },{once:true});
     current.replaceWith(img);floor.dataset.drawnFor=artKey;
   }
   renderSeats();renderSeatNav();
 }else{$('seatLayer').replaceChildren();}
}
function renderSeats(){const layer=$('seatLayer');layer.replaceChildren();
 for(const seat of data.seats){const v=visitAt(seat.id),wait=v?.lines.filter(l=>l.status==='PENDING').map(l=>severity(elapsed(l.created_at)))||[];
 const urgent=wait.includes('critical')?'critical':wait.includes('late')?'late':wait.includes('warning')?'warning':'';
 const clean=seatCleaningStage(seat);
 const btn=document.createElement('button');btn.type='button';btn.dataset.seat=seat.id;btn.style.left=seat.x+'%';btn.style.top=seat.y+'%';
 btn.className='seat-button'+(lockedSeat(seat.id)?' is-being-edited':'')+(v?' is-occupied':'')+(v?.drafts?.length?' has-draft':'')+(seat.cleaning_state==='DIRTY'?' is-dirty':'')+
 (!seat.enabled?' is-blocked':'')+(focusedSeat===seat.id?' is-focused':'')+(activeVisitId===v?.id?' is-selected':'')+
 (urgent?' has-'+urgent:'')+(seat.cleaning_state==='DIRTY'?' cleaning-'+taskSeverityClass(clean.sev):'')+(transfer?.from===seat.id?' origin':'')+(transfer?.to===seat.id?' target':'');
 btn.innerHTML=esc(seat.label)+`<small>${lockedSeat(seat.id)?'他人点单中':!seat.enabled?'合桌停用':v?.drafts?.length?'？ '+v.drafts.length+'项待下单':v?wait.length?wait.length+'项待出品':v.guests+'人在店':seat.cleaning_state==='DIRTY'?esc(clean.text):seat.seat_capacity?seat.seat_capacity+'人位':'空闲'}</small>`;
 btn.setAttribute('aria-label',seat.label+' '+(v?'正在使用':seat.cleaning_state==='DIRTY'?'待清桌':'空闲'));
 btn.onclick=()=>{focusedSeat=seat.id;if(transfer){handleTransferSeat(seat.id);}else{renderSeats();renderSeatNav();clickSeat(seat.id);}};
 layer.appendChild(btn);
 }
 const path=$('transferPath');path.replaceChildren();
 if(transfer?.from&&transfer?.to){const a=getSeat(transfer.from),b=getSeat(transfer.to);
 if(a&&b){const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('class','transfer-vector');svg.setAttribute('viewBox','0 0 1100 580');
 const l=document.createElementNS('http://www.w3.org/2000/svg','line');l.setAttribute('x1',String(a.x*11));l.setAttribute('y1',String(a.y*5.8));l.setAttribute('x2',String(b.x*11));l.setAttribute('y2',String(b.y*5.8));svg.appendChild(l);path.appendChild(svg);}}
 // 多个卫生间分别按本店配置定位和计时，禁止使用全局写死坐标。
 const bathLayer=$('bathroomLayer');bathLayer.replaceChildren();
 for(const bath of data.bathrooms){const pos=data.layout?.bathroom_pins?.[bath.id];if(!pos)continue;
   const st=bathroomStage(bath),pin=document.createElement('button');pin.type='button';pin.className='bathroom-pin '+taskSeverityClass(st.sev);
   pin.style.left=pos.x+'%';pin.style.top=pos.y+'%';pin.innerHTML='<strong>'+esc(bath.label)+'</strong><small>'+esc(st.text)+'</small>';
   pin.onclick=()=>setPage('clean');bathLayer.appendChild(pin);}
}
function clickSeat(id){const seat=getSeat(id);const editing=lockedSeat(id);if(editing){flash({title:'该桌正在点单中',subject:seat.label+' · '+editing.staff_code,detail:'请等对方完成或等待90秒锁超时'},true);return;}if(!seat?.enabled){flash('当前座位不可独立使用',true);return;}
 if(seat.cleaning_state==='DIRTY'&&!visitAt(id)){if(internalStage&&!data.fuse_live)flash('此座位暂不可用。请选择其他空桌。',true);else confirmSeatClean(seat);return;}
 focusedSeat=id;renderSeats();renderSeatNav();
 const s=seat,v=visitAt(id),n=seatNavigation();
 dialog({eyebrow:v?'座位确认 · 继续管理':'座位确认 · 新客入座',title:s.label,
  body:`<div class="modal-action-heading">请确认客人所在位置</div><div class="modal-caption">${v?'此座位有客人在店 · 进入后继续管理该桌订单':'此座位当前空闲 · 确认后建立新桌次'}</div>`,
  confirmText:v?'继续管理 '+s.label:'确认 '+s.label+'，开始点单',onConfirm:async()=>{
    if(s.cleaning_state==='DIRTY'&&!v)throw new Error('请先清桌');
    if(!internalStage||data.fuse_live){
      const lock=await send('/api/seats/claim-edit',{seat_id:s.id});if(!lock.ok)throw new Error('该桌正在由 '+lock.editor+' 点单，请勿重复下单');
    }
    const prior=activeVisitId?getVisit(activeVisitId)?.seat_id:null;if(prior&&prior!==s.id)await releaseSeat(prior);
    const r=await send('/api/seats/open',{seat_id:s.id});activeVisitId=r.visit_id;page='map';await refresh();
    flash({title:r.new?'已安排客人到 '+s.label:'已回到 '+s.label,subject:r.new?'请为 '+s.label+' 开始点单':'继续管理 '+s.label+'，处理本桌订单'});}});
 const side=$('seatOuterNav');side.classList.remove('hidden');
 $('modalOuterLeft').innerHTML=n.prev?'←<span>向左调至</span><strong>'+esc(n.prev.label)+'</strong>':'←<span>左侧无可选座位</span>';
 $('modalOuterRight').innerHTML=n.next?'<span>向右调至</span><strong>'+esc(n.next.label)+'</strong>→':'<span>右侧无可选座位</span>→';
 $('modalOuterLeft').disabled=!n.prev;$('modalOuterRight').disabled=!n.next;
 $('modalOuterLeft').onclick=()=>{if(n.prev){closeDialog();selectFocused(n.prev.id);clickSeat(n.prev.id);}};
 $('modalOuterRight').onclick=()=>{if(n.next){closeDialog();selectFocused(n.next.id);clickSeat(n.next.id);}};
}
function renderGroups(){const box=$('groupControls');let s='<span class="group-label">组合桌状态 · 以现场摆放为准</span>';
 for(const g of data.groups){const nm=seatName(g.primary_seat);if((data.staff.role==='MANAGER'||data.supervise))s+=`<button data-group="${esc(g.id)}" class="group-btn">${esc(nm)}：${g.mode==='SPLIT'?'分桌 · 合桌':'合桌 · 分桌'}</button>`;
 else s+=`<span class="group-readonly">${esc(nm)}：${g.mode==='SPLIT'?'分桌':'合桌'}</span>`;}
 box.innerHTML=s;box.querySelectorAll('[data-group]').forEach(b=>b.onclick=()=>toggleGroup(b.dataset.group));}
function toggleGroup(id){const g=data.groups.find(x=>x.id===id);if(!g)return;const to=g.mode==='SPLIT'?'MERGED':'SPLIT';
 dialog({title:'调整现场合桌 / 分桌',body:`确认将 ${esc(seatName(g.primary_seat))} 和 ${esc(seatName(g.secondary_seat))} 切换为 <strong>${to==='MERGED'?'合桌':'分桌'}</strong>？<p>两处不能有进行中的桌次。</p>`,
 onConfirm:async()=>{await send('/api/groups/set-mode',{group_id:id,mode:to});await refresh();flash('桌位结构已更新');}});}
function renderOrderPanel(){const panel=$('orderPanel'),v=getVisit(activeVisitId);
 if(!data.store.layout_ready){panel.innerHTML='<div class="empty-state"><h2>本店图纸待导入</h2><p>禁止误用密云座位。</p></div>';return;}
 if(!v){panel.innerHTML='<div class="empty-state"><h2>请选择客人位置</h2><p>在左侧点击座位，二次确认后进入点单。</p></div>';return;}
 const pending=v.lines.filter(l=>l.status==='PENDING'),served=v.lines.filter(l=>l.status==='SERVED');
 const dTotal=v.drafts.reduce((sum,d)=>sum+d.price_cents*d.quantity,0);
 const previewDiscount=v.member?v.drafts.reduce((sum,d)=>sum+(d.discount_eligible?Math.floor((d.price_cents*10+50)/100):0)*d.quantity,0):0;
 const dNet=dTotal-previewDiscount;
 const useGrowthMember=internalStage&&deviceRequired;
 const memberTxt=v.member?`<b>银卡 · 9折</b> ${esc(v.member.surname)} · ${esc(v.member.masked_phone)}`:
                         '未确认会员 · 默认原价（银卡会员最高9折）';
 const productBtns=(data.products||[]).filter(p=>data.fuse_live?!p.demo_only:p.demo_only).map(p=>`<button class="product-btn" data-product="${esc(p.id)}"><span>＋ ${esc(p.name)}${p.demo_only?' <small class="product-drill-tag">演练</small>':''}</span><span>${yuan(p.price_cents)}</span></button>`).join('');
 const catalogCount=(data.catalog_items||[]).filter(x=>x.domain==='C').length;
 const readyCount=(data.catalog_items||[]).filter(x=>x.domain==='C'&&x.sale_enabled).length;
 const draftItems=v.drafts.map(d=>`<div class="draft-row"><span>● ${esc(d.product_name)} ${esc(d.memo)} ×${d.quantity}</span><strong>${yuan(d.price_cents*d.quantity)}</strong><button class="tiny-danger" data-dremove="${esc(d.id)}">撤销</button></div>`).join('');
 const items=v.lines.filter(l=>l.status!=='CANCELLED').map(l=>{
   const st=l.status==='PENDING',sev=st?severity(elapsed(l.created_at)):'served';
   return `<div class="work-item ${st?'timing '+sev:'served'}"><div class="work-item-main"><strong>${esc(l.product_name_snapshot)}</strong><span>${yuan(l.price_cents*l.quantity)} · ${l.checkout_id?'已有结账登记':'尚未登记结账'}</span></div>
   <div class="work-item-meta"><span>${st?'<b class="time-counter" data-start="'+esc(l.created_at)+'">'+esc(waitLabel(elapsed(l.created_at)))+'</b>':'✓ 已送到桌上 '+chinaTime(l.served_at)}</span>
   ${st?`<button data-serve="${esc(l.id)}" class="serve-btn">制作完成并上桌</button>`:''}</div></div>`;}).join('');
 const history=v.checkouts.map((c,i)=>`<div class="settlement-row"><span>第 ${i+1} 次 · ${chinaTime(c.created_at)}</span><b>${yuan(c.amount_cents)}</b><small>结账登记 · 待支付核验</small></div>`).join('');
 panel.innerHTML=`<div class="order-top"><div class="order-eyebrow">BSV1 · ${esc(data.store.id)} · 本桌次</div>
 <div class="order-title"><h2>${esc(seatName(v.seat_id))}</h2><span class="status-tag">客人在店 · 可以继续加单</span></div>
 <div class="order-sub">到店 ${chinaFull(v.created_at)} · ${v.guests}人</div></div>
 <div class="order-content">
 <div class="compact-row"><strong>当前人数</strong><span class="counter"><button id="guestMinus">−</button><strong>${v.guests}</strong><button id="guestPlus">＋</button></span></div>
 ${useGrowthMember?`<div class="member-area"><div class="section-label">统一会员 · 本次到店授权</div>
 <p class="member-note">${v.canonical_customer_linked?"✓ 本桌已关联顾客本人授权的会员（仅接待，不自动打折）":"尚未关联会员；请客人在会员页生成120秒一次性授权码。"}</p>
 <div class="member-row"><input id="growthProof" type="text" maxlength="900" autocomplete="off" spellcheck="false" placeholder="粘贴客人本人生成的授权码" aria-label="一次性会员授权码"/><button type="button" class="outline" id="growthLinkBtn" ${v.canonical_customer_linked?"disabled":""}>核验并绑定</button></div>
 <p class="member-note"><a href="/member/" target="_blank" rel="noopener noreferrer">打开会员注册与授权页</a> · 只记录本次到店，不触发折扣或支付</p>
 <button type="button" id="growthTasteBtn" class="outline" ${v.canonical_customer_linked?"":"disabled"}>查看顾客授权的接待风味</button>
 </div>`:`<div class="member-area"><div class="section-label">会员识别｜输入手机后四位</div><div class="member-row"><input id="memberLast4" inputmode="numeric" pattern="[0-9]*" maxlength="4" placeholder="输入4位尾号"/><button id="memberSearchBtn" class="outline">查询会员</button></div>
 <p class="member-note">${memberTxt} ${v.member?'<button id="memberRemove" class="inline-link">移除关联</button>':''}</p></div>`}
 <div class="section-label">添加商品 · 搜索中文或拼音首字母</div><input id="quickProductSearch" class="quick-product-search" type="search" autocomplete="off" placeholder="输入商品名称 / 拼音首字母，如 yl、mjt"/><div id="quickSearchResults" class="quick-search-results"></div>
 <div class="catalog-status-mini">${internalStage?`有 ${readyCount} 种商品可点。点击商品后先核对，再提交未付款订单。`:`已上架 ${catalogCount} 种现场成品；其中 ${readyCount} 款有AJ统一售价可下单，其余请在Excel补价。正式支付仍未接入，结账登记不代表真实到账。`}</div>

 <div class="draft-panel"><div class="section-label">？ 待下单商品 <b>${v.drafts.length}</b> 项 · 切桌/刷新后保留</div>
 ${draftItems||'<p class="small-muted">点击商品开始点单，确认下单后进入制作队列。</p>'}
 <div class="draft-total">待下单预计应收：<b>${yuan(dNet)}</b>${previewDiscount?`<small>含银卡优惠 −${yuan(previewDiscount)}</small>`:''}</div></div>
 <div class="section-label">${internalStage&&!data.fuse_live?'已提交测试订单':'已正式下单'} ${v.lines.filter(l=>l.status!=='CANCELLED').length} 项 · 待出品 ${pending.length}</div>
 <div class="work-items">${items||'<p class="small-muted">尚无正式下单项目</p>'}</div>
 <div class="section-label">已完成的历史分次结账</div><div class="settlement-history">${history||'<p class="small-muted">暂无记录</p>'}</div>
 <div class="section-label">本店可点商品</div><input id="memo" maxlength="80" placeholder="下一项备注，如少冰"><div class="product-buttons compact-training-products">${productBtns||''}</div><button type="button" id="catalogInline" class="catalog-inline-link">查看全部 V9 商品资料 ↗</button>
 <div class="totals"><div><span>本桌累计已下单</span><strong>${yuan(v.total_cents)}</strong></div><div><span>已下单待结账</span><strong>${yuan(data.fuse_live?v.total_cents-v.registered:v.unsettled_cents)}</strong></div></div>
 <button id="settleRound" class="outline full-width" ${v.unsettled_cents?'':'disabled'}>结账此前已下单商品（不离店）</button>
 <div class="disabled-notice">支付通道尚未启用：结账登记属于待核账记录，不能证明顾客已付款。</div>
 </div><div class="order-fixed-actions">
 <button id="submitOrder" class="primary full-width" ${v.drafts.length?'':'disabled'}>下单 · ${v.drafts.length}项 ${yuan(dNet)}</button>
 <div class="work-actions"><button id="transferBtn" class="outline">⇄ 转桌</button><button id="departBtn" class="primary">客人离店 · 最终结账</button><button id="cancelBtn" class="danger-button">撤单</button></div>
 </div>`;
 function showQuickResults(term){const box=$('quickSearchResults');if(!String(term||'').trim()){box.innerHTML='';return;}const matches=(data.catalog_items||[]).filter(p=>pinyinMatch(p,term)).slice(0,11);
  box.innerHTML=matches.map(p=>`<button type="button" class="quick-result ${p.sale_enabled?'ready':'unpriced'}" data-quick-id="${esc(p.id)}"><span><strong>${esc(p.name)}</strong><small>${esc(p.initials||'')} · ${esc(p.id)}</small></span><b>${p.sale_enabled?yuan(p.price_cents):p.domain==='C'?'AJ待定价':'套餐待定价'}</b></button>`).join('')||'<p class="small-muted">未找到匹配商品</p>';
  box.querySelectorAll('[data-quick-id]').forEach(btn=>btn.onclick=safe(async()=>{const id=btn.dataset.quickId,product=(data.catalog_items||[]).find(x=>x.id===id);
    if(!product?.sale_enabled){await showCatalogItem(id);return;}
    const res=await send('/api/drafts/add',{visit_id:v.id,product_id:id,memo:$('memo').value});await refresh();flash({title:'已添加待下单商品',subject:product.name+' ×1 · '+seatName(v.seat_id),amount:'增加 '+yuan(product.price_cents),detail:'尚未正式下单'});
  }));}
 const searchEl=$('quickProductSearch');searchEl.oninput=()=>showQuickResults(searchEl.value);showQuickResults('');
 panel.querySelectorAll('[data-product]').forEach(b=>b.onclick=safe(async()=>{
    const prod=data.products.find(x=>x.id===b.dataset.product);
    await send('/api/drafts/add',{visit_id:v.id,product_id:b.dataset.product,memo:$('memo').value});await refresh();
    flash({title:'已添加待下单商品',subject:(prod?.name||'商品')+' ×1 · '+seatName(v.seat_id),amount:'增加 '+yuan(prod?.price_cents||0),detail:'尚未正式下单'});
 }));
 panel.querySelectorAll('[data-dremove]').forEach(b=>b.onclick=safe(async()=>{
   const d=v.drafts.find(x=>x.id===b.dataset.dremove);
   await send('/api/drafts/remove',{visit_id:v.id,draft_id:b.dataset.dremove});await refresh();
   flash({title:'已撤销',subject:(d?.product_name||'商品')+' · '+seatName(v.seat_id),amount:'减少 '+yuan((d?.price_cents||0)*(d?.quantity||1))});
 }));
 panel.querySelectorAll('[data-serve]').forEach(b=>b.onclick=safe(async()=>{
   const line=v.lines.find(x=>x.id===b.dataset.serve);
   setPage('queue');await openRecipeGuide(b.dataset.serve);
 }));
 $('catalogInline').onclick=()=>setPage('catalog');
 if(useGrowthMember){
  $('growthLinkBtn').onclick=safe(async()=>{
    const proof=$('growthProof').value.trim();
    if(!proof)throw Error('请先输入客人本人生成的授权码');
    await send('/api/visits/customer-link',{visit_id:v.id,proof});
    await refresh();flash('本桌会员关联成功；此操作不是结账或优惠核销');
  });
  $('growthTasteBtn').onclick=safe(async()=>{
    const result=await getJson('/api/visits/customer-context?visit_id='+encodeURIComponent(v.id));
    window.location.assign('/staff/growth/?store_id='+encodeURIComponent(result.store_id)+'#service&context='+encodeURIComponent(result.context));
  });
 }else{
  $('memberSearchBtn').onclick=safe(()=>searchMember(v));
  $('memberLast4').onkeydown=e=>{if(e.key==='Enter')$('memberSearchBtn').click();};
  if($('memberRemove'))$('memberRemove').onclick=()=>dialog({title:'移除本桌会员关联？',body:'只影响以后正式提交的商品，不修改已下单商品的价格快照。',onConfirm:async()=>{await send('/api/members/assign',{visit_id:v.id,member_id:null});await refresh();}});
 }
 $('guestMinus').onclick=safe(async()=>{await send('/api/visits/set-guests',{visit_id:v.id,guests:v.guests-1});await refresh();});
 $('guestPlus').onclick=safe(async()=>{await send('/api/visits/set-guests',{visit_id:v.id,guests:v.guests+1});await refresh();});
 $('submitOrder').onclick=()=>confirmSubmit(v,dNet);
 $('settleRound').onclick=()=>confirmRound(v);$('transferBtn').onclick=()=>beginTransfer(v);
 $('departBtn').onclick=()=>confirmDepart(v);$('cancelBtn').onclick=()=>confirmCancel(v);
 if(data.fuse_live){
 const settle=$('settleRound'),depart=$('departBtn')
 settle.textContent=data.cashier?'登记已收款 · 待登记 '+yuan(v.total_cents-v.registered):'本机无收银授权'
 settle.disabled=!data.cashier||v.registered>=v.total_cents;settle.onclick=()=>register(v)
 depart.disabled=!data.cashier||!v.total_cents||v.total_cents!==v.registered||!!v.vouchers.length;depart.textContent='结清离店';depart.onclick=()=>closeVisit(v)
 const b=document.createElement('button');b.textContent='平台券 · 待核 '+v.vouchers.length;b.onclick=()=>voucher(v);settle.before(b)
 }
}
async function searchMember(v){const last4=$('memberLast4').value.trim();if(!/^\d{4}$/.test(last4))throw new Error('请输入完整的手机号后四位');
 const obj=await getJson('/api/members/search?last4='+encodeURIComponent(last4));
 if(!obj.matches.length){flash('会员库暂无该尾号，不能自动打折',true);return;}
 const choices=obj.matches.map((m,i)=>`<label class="member-option"><input type="radio" name="memberCandidate" value="${esc(m.id)}" ${obj.matches.length===1?'checked':''}/><strong>${esc(m.surname)} · ${esc(m.masked_phone)}</strong><small>银卡 · 9折</small></label>`).join('');
 dialog({eyebrow:'会员实名核对 · 仅本店已授权员工可见',title:obj.ambiguity?'尾号重复，请核对会员':'请核对会员身份',body:`<p>尾号 ${esc(last4)} 对应 ${obj.matches.length} 位会员，请确认姓氏和脱敏电话：</p><div class="member-choices">${choices}</div>`,confirmText:'确认绑定会员',onConfirm:async()=>{const id=document.querySelector('input[name="memberCandidate"]:checked')?.value;if(!id)throw new Error('请先选一位正确的会员');await send('/api/members/assign',{visit_id:v.id,member_id:id});await refresh();flash('已关联银卡会员：符合条件的未下单商品9折');}});
}
function confirmSubmit(v,estimate){
 if(internalStage){
   dialog({eyebrow:'未付款下单',title:'提交未付款订单',
           body:`<div class="submit-choice-intro">${esc(seatName(v.seat_id))} · ${v.drafts.length} 项 · ${yuan(estimate)}</div><p>确认后保存本桌订单，暂不结账；客人仍在店内，可稍后办理结账。</p>`,
           confirmText:'确认提交订单',cancelText:'返回核对',
           onConfirm:async()=>{
             const result=await send('/api/orders/submit',{visit_id:v.id,pay_now:false,draft_ids:v.drafts.map(d=>d.id)});
             let next='可在当前桌查看已提交商品。';
             try{await refresh();}catch{next='订单已保存。页面未更新时，请刷新查看。';}
             flash({title:'已下单，尚未结账。',amount:'本次 '+yuan(result.amount_cents),detail:next});
           }});
   return;
 }
 dialog({eyebrow:'正式下单 · 请确认操作',title:'请选择本次操作',
 body:`<div class="submit-choice-intro">${esc(seatName(v.seat_id))} · ${v.drafts.length}项 · 预计 ${yuan(estimate)}</div>
 <div class="submit-option-grid"><button type="button" id="modeOrderOnly" class="submit-option"><b>① 下单</b><span>通知调酒师制作，客人尚未结账</span></button>
 <button type="button" id="modeOrderPay" class="submit-option"><b>② 下单并结账</b><span>现在结算本次商品；客人仍在店，不生成离店结账单</span></button></div>
 <p class="warning-note">支付服务尚未接通；本地结账记录必须经支付机构核实后才可认定收款成功。</p>`,confirmText:'请先选择上方操作',cancelText:'返回点单',
 onConfirm:()=>{throw new Error('请先选择“下单”或“下单并结账”');}});
 const run=async pay_now=>{try{const r=await send('/api/orders/submit',{visit_id:v.id,pay_now});closeDialog();await refresh();flash({title:pay_now?'已下单并登记结账':'已正式下单',subject:v.drafts.map(d=>d.product_name+' ×'+d.quantity).join('、'),amount:'本次 '+yuan(r.amount_cents),detail:pay_now?'客人仍在店 · 收款待核验':'已进入待制作队列'});}catch(e){flash(e.message,true);}};
 $('modeOrderOnly').onclick=()=>run(false);$('modeOrderPay').onclick=()=>run(true);
}
function confirmItemRemove(v,id){const l=v.lines.find(x=>x.id===id);dialog({eyebrow:'撤单 · '+seatName(v.seat_id),title:seatName(v.seat_id),body:`<div class="modal-action-heading">确认撤销 ${esc(l?.product_name_snapshot||'这项商品')}？</div><p>只允许撤销尚未上桌、尚未结账的商品。</p>`,danger:true,confirmText:'确认撤销',
 onConfirm:async()=>{await send('/api/orders/remove-item',{visit_id:v.id,line_id:id});await refresh();flash({title:'已撤销',subject:l?.product_name_snapshot||'商品',amount:'减少 '+yuan((l?.price_cents||0)*(l?.quantity||1))});}});}
function confirmRound(v){dialog({eyebrow:'本桌结账登记',title:seatName(v.seat_id),body:`<div class="modal-action-heading">确认结算本次已下单商品？</div><div class="demo-total">${yuan(data.fuse_live?v.total_cents-v.registered:v.unsettled_cents)}</div><p>仅记录尚未结账的已下单商品。客人仍在店，可继续加单；离店时才提供最终结账单。</p><p class="warning-note">支付接口未启用，本操作会记为待核账记录，不能代替收款确认。</p>`,confirmText:'登记本次结账',
 onConfirm:async()=>{await send('/api/checkouts/settle-demo',{visit_id:v.id});await refresh();flash({title:'已登记 '+seatName(v.seat_id)+' 本次结账',amount:yuan(data.fuse_live?v.total_cents-v.registered:v.unsettled_cents),detail:'客人在店 · 可继续加单 · 待支付核验'});}});}
function confirmDepart(v){
 const name=seatName(v.seat_id),deadline=data.severity_thresholds.seat_late||300;
 dialog({eyebrow:'最终结账 · 离店复位',title:name,
 body:`<div class="modal-action-heading">确认 ${esc(name)} 的客人已离店，并结束本桌订单？</div>
 <div class="close-summary"><b>${esc(name)} · 本桌累计消费 ${yuan(v.total_cents)}</b><br/>待出品 ${v.lines.filter(l=>l.status==='PENDING').length} 项 · 待下单 ${v.drafts.length} 项 · 待结账 ${yuan(data.fuse_live?v.total_cents-v.registered:v.unsettled_cents)}</div>
 <p>离店后保存到店时间、离店时间、商品明细、会员及转桌历史。结束后请立即检查并清理 ${esc(name)}。</p>
 <div class="print-choice"><label class="choice-no"><strong>不需要纸质版</strong><small>默认 · 保存完整电子消费记录</small><input type="radio" name="paperChoice" value="NONE" checked aria-label="不需要纸质版"/></label>
 <label class="choice-yes"><strong>需要纸质版</strong><small>打开浏览器打印预览</small><input type="radio" name="paperChoice" value="PAPER" aria-label="需要纸质版"/></label></div>
 <p class="warning-note">请确认外部收款状态；目前支付通道未接入，记录不代表真实到账。</p>`,
 confirmText:'确认 '+name+' 客人离店',onConfirm:async()=>{
 const radio=document.querySelector('input[name="paperChoice"]:checked');const pref=radio?.value||'NONE';
 const result=await send('/api/visits/depart-demo',{visit_id:v.id,print_preference:pref});
 activeVisitId=null;focusedSeat=v.seat_id;await refresh();
 flash({title:name+' 客人已离店',subject:'请立即检查并清理 '+name,detail:'请在 '+shortDuration(deadline)+' 内完成 · 检查遗留物品，如无法联系客人，妥善保管'});
 if(pref==='PAPER')await showReceipt(result.visit_id,true);
 }});
}
function confirmCancel(v){dialog({eyebrow:'撤单 · 危险操作',title:seatName(v.seat_id),body:`<div class="modal-action-heading">确认撤销 ${esc(seatName(v.seat_id))} 的本桌订单？</div>仅允许整桌尚无上桌商品、尚无历史结算的情况。撤单后不删除历史记录。${v.lines.length?' 若已有商品，位置会进入清洁检查。':''}`,danger:true,
 confirmText:'确认整桌撤单',onConfirm:async()=>{await send('/api/visits/cancel',{visit_id:v.id});activeVisitId=null;await refresh();flash('订单已撤销并审计留痕');}});}
function beginTransfer(v){dialog({eyebrow:'转桌 · 0/3',title:seatName(v.seat_id),body:`<div class="modal-action-heading">确定从本座位发起转桌操作吗？</div><p>转桌表示整桌客人从原位置移到新的空闲位置：订单、人数、会员和历史结算都会保留。原桌将变为红色待清桌。</p><p>你需要依次<strong>重新点原座位</strong>、<strong>点目标座位</strong>，最后核对红叉与绿勾。</p>`,confirmText:'确认，开始转桌',
 onConfirm:()=>{transfer={stage:'source',visitId:v.id,from:v.seat_id,to:null};page='map';focusedSeat=v.seat_id;render();flash('请重新点击原座位 '+seatName(v.seat_id));}});}
function handleTransferSeat(id){const s=getSeat(id);if(!s?.enabled){flash('该座位不可使用',true);return;}
 if(transfer.stage==='source'){if(id!==transfer.from){flash('原座位应为 '+seatName(transfer.from)+'，请重新点选',true);return;}
 transfer.stage='target';render();flash('原座位已确认。请选择换到的新位置');return;}
 if(transfer.stage==='target'){if(id===transfer.from){flash('新位置不能与原位置相同',true);return;}
 if(visitAt(id)||s.cleaning_state==='DIRTY'){flash('目标位置正在使用或未清洁',true);return;}
 transfer.to=id;transfer.stage='preview';render();dialog({eyebrow:'转桌 · 3/3',title:seatName(transfer.from)+' → '+seatName(id),body:`<div class="modal-action-heading">请确认客人转到了正确的新座位</div><div class="modal-transfer"><div class="from">✕<div>${esc(seatName(transfer.from))}</div><small>原座位</small></div><div class="arrow">➜<br>➜<br>➜</div><div class="to">✓<div>${esc(seatName(id))}</div><small>新座位</small></div></div><p class="modal-caption">确认后整桌订单和会员一起转移，原位置需重新清理。</p>`,confirmText:'确认转到 '+seatName(id),cancelText:'返回重新选择',
 onCancel:()=>{if(transfer){transfer.stage='target';transfer.to=null;render();}},onConfirm:async()=>{const t={...transfer};await send('/api/visits/transfer',{visit_id:t.visitId,source_seat_id:t.from,target_seat_id:t.to});transfer=null;activeVisitId=t.visitId;focusedSeat=t.to;await refresh();flash({title:'已转入 '+seatName(t.to),subject:'请清理原座位 '+seatName(t.from),detail:'原座位已加入清洁任务，请在 '+shortDuration(data.severity_thresholds.seat_late)+' 内完成'});}});}}
function renderTransferBanner(){const b=$('transferBanner');if(!transfer){b.classList.add('hidden');return;}
 const phrases={source:'请点击客人之前坐的位置',target:'请点击客人现在要转到的位置',preview:'请核对原座位红叉与新座位绿勾'};
 b.classList.remove('hidden');b.innerHTML=`<div><span class="step-number">${transfer.stage==='source'?'1':transfer.stage==='target'?'2':'3'} / 3</span><strong>${phrases[transfer.stage]}</strong><div><small>原：${esc(seatName(transfer.from))}${transfer.to?' → 新：'+esc(seatName(transfer.to)):''}</small></div></div><button id="abortTransfer" class="outline">取消转桌</button>`;
 $('abortTransfer').onclick=()=>{transfer=null;closeDialog();render();flash('已取消转桌，原数据未修改');};}
function renderVisits(){const box=$('ordersList');if(!data.visits.length){box.innerHTML='<p class="small-muted">当前无进行中的桌次</p>';return;}
 box.innerHTML=data.visits.map(v=>`<div class="visit-row"><div><div class="visit-seat">${esc(seatName(v.seat_id))} · ${v.guests}人</div>
 <div class="visit-caption">到店 ${chinaTime(v.created_at)} · 待制作 ${v.lines.filter(l=>l.status==='PENDING').length} 项 · 累计 ${yuan(v.total_cents)} · 新增待结 ${yuan(data.fuse_live?v.total_cents-v.registered:v.unsettled_cents)}</div></div>
 <button class="outline" data-visit="${esc(v.id)}">进入点单</button></div>`).join('');
 box.querySelectorAll('[data-visit]').forEach(b=>b.onclick=safe(async()=>{const target=getVisit(b.dataset.visit);if(!target)return;if(!internalStage||data.fuse_live){const locked=await send('/api/seats/claim-edit',{seat_id:target.seat_id});if(!locked.ok)throw new Error('该桌正在由 '+locked.editor+' 点单，请勿重复下单');}const prior=activeVisitId?getVisit(activeVisitId)?.seat_id:null;if(prior&&prior!==target.seat_id)await releaseSeat(prior);activeVisitId=b.dataset.visit;focusedSeat=target.seat_id;page='map';render();}));}
function renderQueue(){const lines=(data.production_tasks||[]),online=data.online_staff_count||0;
 const my=lines.filter(t=>myTask(t)),others=lines.filter(t=>!myTask(t));
 $('queueList').innerHTML=`<div class="dispatch-banner"><strong>当前在线调酒师：${online} 人</strong><span>我的任务 ${my.length} 项 · 待制作/上桌 ${lines.length} 项</span><small>制作完成不等于上桌；已领取任务不会在断线时自动重新分配</small></div>`+
 (lines.length?[...my,...others].map(t=>{const sev=severity(elapsed(t.created_at)),mine=myTask(t),ready=t.workflow_state==='READY_TO_SERVE',claimed=t.state==='CLAIMED';return `<div class="queue-task ${sev} ${ready?'is-ready':''} ${mine?'is-mine':'is-others'}"><div class="queue-main"><span class="queue-seat">${esc(t.seat_label)}</span><strong>${esc(t.product_name_snapshot)} ${t.quantity>1?'×'+t.quantity:''}</strong><small>${ready?'✓ 已制作完成 · 等待送达':claimed?'制作中':'等待制作'} · 下单 ${chinaTime(t.created_at)} · ${esc(t.maker_code||t.assigned_code||'等待分配')}</small></div><div class="queue-time"><b>${esc(waitLabel(elapsed(t.created_at)))}</b></div><div class="production-actions"><button class="outline" data-guide="${esc(t.line_id)}">查看引导</button>${ready?`<button class="serve-btn" data-guide="${esc(t.line_id)}">确认上桌</button>`:mine?`<button class="serve-btn" data-claim="${esc(t.line_id)}">${claimed?'继续制作':'领取制作'}</button>`:''}${claimed && !mine && (data.staff.role==='MANAGER'||data.supervise) && !ready?`<button class="outline" data-reassign="${esc(t.line_id)}">核实后重分配</button>`:''}</div></div>`;}).join(''):'<div class="task-empty">当前没有待出品或待送达任务</div>');
 $('queueList').querySelectorAll('[data-guide]').forEach(b=>b.onclick=safe(()=>openRecipeGuide(b.dataset.guide,false)));
 $('queueList').querySelectorAll('[data-claim]').forEach(b=>b.onclick=safe(async()=>{await send('/api/production/claim',{line_id:b.dataset.claim});await refresh();await openRecipeGuide(b.dataset.claim,true);}));
 $('queueList').querySelectorAll('[data-reassign]').forEach(b=>b.onclick=()=>{const t=(data.production_tasks||[]).find(x=>x.line_id===b.dataset.reassign);if(!t)return;
  dialog({eyebrow:'管理操作 · 防止重复制作',title:'确认重新分配 '+t.product_name_snapshot,
   body:`<p class="modal-caption">座位 ${esc(t.seat_label)} · 原调酒师 ${esc(t.claimed_code||'未知')}</p><p class="recipe-warning">必须现场确认原调酒师没有继续制作、没有已完成待上桌；仅设备失联不能证明酒未做。</p>`,
   confirmText:'现场已核实，重新分配',cancelText:'返回',onConfirm:async()=>{await send('/api/production/reassign',{line_id:t.line_id,confirm_checked:true});await refresh();flash({title:'任务已重新分配',subject:t.product_name_snapshot,detail:'请核对新负责人'});}});
 });
}
// Visual guide is strictly muted. Never calls WebAudio, Audio(), play(), speechSynthesis or vibrate().
// Browser code cannot disable physical Android speaker routing, so sound cues are NOT implemented.
const SOUND_OUTPUT_ENABLED=false;
let guideLine=null,guideInfo=null,guideTimerState={phase:'paused',origin:0,period:0,seconds:0};
function guideCurrentTask(){return (data?.production_tasks||[]).find(t=>t.line_id===guideLine);}
function guideShown(){return !$('guideOverlay').classList.contains('hidden');}
function guideStopTimer(){guideTimerState.phase='paused';guideTimerState.origin=0;guideTimerState.seconds=0;guideUpdateTimer();}
function guideStartTimer(){const t=guideCurrentTask();
 if(!t||t.workflow_state==='READY_TO_SERVE'||t.state!=='CLAIMED'||t.claimed_by!==data?.staff?.id){
  guideTimerState.phase='paused';guideUpdateTimer();return;
 }
 const raw=guideInfo?.fields?.['制作时长（秒）'];const sec=Number(raw);
 if(raw===undefined||raw===null||String(raw).trim()===''||!Number.isFinite(sec)||sec<1||sec>180){guideTimerState={phase:'unavailable',origin:0,period:0,seconds:0};guideUpdateTimer();return;}
 guideTimerState={phase:'prepare',origin:performance.now(),period:0,seconds:sec};guideUpdateTimer();}
function guideUpdateTimer(){const box=$('guideTimer');if(!box)return;const tm=guideTimerState;
 if(guideCurrentTask()?.workflow_state==='READY_TO_SERVE' && guideShown()){box.className='guide-timer is-paused';$('guideTimerLabel').textContent='制作已完成 · 等待送达';$('guideCountdown').textContent='✓';$('guideTimerHint').textContent='操作计时已停止 · 核对座位后完成上桌';return;}
 if(tm.phase==='paused'){box.className='guide-timer is-paused';
  const t=guideCurrentTask();const permitted=t?.state==='CLAIMED'&&t?.claimed_by===data?.staff?.id;
  $('guideTimerLabel').textContent=permitted?'计时已暂停':'只读预览 · 请先由本人领取制作';$('guideCountdown').textContent='Ⅱ';
  $('guideTimerHint').textContent=permitted?'再次点击从黄色准备开始':'未领取任务不能启动操作计时';return;}
 if(tm.phase==='unavailable'){$('guideTimer').className='guide-timer is-paused';$('guideTimerLabel').textContent='尚未核准操作秒数';$('guideCountdown').textContent='—';$('guideTimerHint').textContent='请查看 V9 原始制作说明，勿使用推测时间';return;}
 const durations={prepare:2700,work:tm.seconds*1000,stop:3750};
 let delta=performance.now()-tm.origin;
 let loop=2700+tm.seconds*1000+3750;
 if(delta>=loop){tm.origin+=Math.floor(delta/loop)*loop;delta=performance.now()-tm.origin;}
 let phase='prepare',remain=2700-delta;
 if(delta>=2700&&delta<2700+tm.seconds*1000){phase='work';remain=2700+tm.seconds*1000-delta;}
 else if(delta>=2700+tm.seconds*1000){phase='stop';remain=loop-delta;}
 tm.phase=phase;box.className='guide-timer is-'+phase;
 $('guideTimerLabel').textContent=phase==='prepare'?'准备 · 请拿起壶':phase==='work'?'操作中 · 保持标准动作':'停止 · 时间到';
 $('guideCountdown').textContent=phase==='stop'?'停':(Math.max(0,Math.ceil(remain/100)/10)).toFixed(1)+'s';
 $('guideTimerHint').textContent=phase==='prepare'?'黄色准备2.7秒 · 随后进入标准操作':phase==='work'?'按照 V9 标准操作 '+tm.seconds+' 秒':'红色停止3.75秒 · 随后再次循环';
}
function guideTaskList(){const list=$('guideTaskList');if(!data||!list)return;
 const tasks=(data.production_tasks||[]).slice().sort((a,b)=>Number(b.workflow_state==='READY_TO_SERVE')-Number(a.workflow_state==='READY_TO_SERVE')||Number(myTask(b))-Number(myTask(a))||Date.parse(a.created_at)-Date.parse(b.created_at));
 $('guideTaskCount').textContent=tasks.length;
 list.innerHTML=tasks.length?tasks.map(t=>`<button type="button" class="guide-task ${t.line_id===guideLine?'selected':''} ${t.workflow_state==='READY_TO_SERVE'?'ready':''}" data-task-line="${esc(t.line_id)}"><span class="guide-task-meta">${esc(t.seat_label)} · ${t.workflow_state==='READY_TO_SERVE'?'待上桌':myTask(t)?'我的制作任务':'其他员工任务'}</span><strong>${esc(t.product_name_snapshot)} ×${t.quantity}</strong><small>${esc(t.maker_code||t.claimed_code||t.assigned_code||'待分配')} · ${esc(waitLabel(elapsed(t.created_at)))}</small></button>`).join(''):'<div class="task-empty">本店暂无待办</div>';
 list.querySelectorAll('[data-task-line]').forEach(b=>b.onclick=safe(async()=>{const id=b.dataset.taskLine;const task=(data.production_tasks||[]).find(t=>t.line_id===id);if(task?.state==='PENDING'&&myTask(task)){await send('/api/production/claim',{line_id:id});await getState();}await openRecipeGuide(id,false);}));
}
function guideSetImage(kind,target){const photo=guideInfo?.photos?.[kind];const el=$(target);const label=kind==='materials'?'原料合照':'成品照片';
 if(photo?.available){el.innerHTML=`<img alt="${esc(label)} · ${esc(guideInfo.name)}" loading="eager" src="/api/production/photo?line_id=${encodeURIComponent(guideLine)}&kind=${kind}"/>`;}
 else{el.innerHTML=`<div class="guide-missing">${label}待导入<small>${esc(photo?.filename||'V9未填写文件名')}</small></div>`;}}
function guideShowInfo(title,inner){$('guideInfoTitle').textContent=title;$('guideInfoContent').innerHTML=inner;$('guideInfoPop').classList.remove('hidden');}
function guideCloseInfo(){$('guideInfoPop').classList.add('hidden');}
function guideClose(){guideStopTimer();guideLine=null;guideInfo=null;guideCloseInfo();$('guideOverlay').classList.add('hidden');}
function guideImageZoom(kind){if(!guideInfo)return;
 const ph=guideInfo.photos?.[kind];const isMaterial=kind==='materials';const name=isMaterial?'原料备齐与寻酒':'标准成品对照';
 guideShowInfo(name,`${ph?.available?`<img class="guide-zoom-image" alt="${esc(name)}" src="/api/production/photo?line_id=${encodeURIComponent(guideLine)}&kind=${kind}"/>`:`<div class="guide-missing guide-large-missing">当前未提供图像文件：${esc(ph?.filename||'未填写')}</div>`}${isMaterial?`<div class="guide-guide-note"><h4>寻酒指引</h4><p>${esc(guideInfo.fields?.['寻酒指引']||'尚未导入寻酒指引。请以本店最新库位清单为准。')}</p></div>`:''}`);
}
function guideUpdateActions(){const t=guideCurrentTask();if(!t)return;
 const ready=t.workflow_state==='READY_TO_SERVE';const mine=t.claimed_by===data.staff.id;
 $('guideStatusTag').textContent=ready?'✓ 已制作完成 · 等待送达':t.state==='CLAIMED'?'制作中 · 待完成':'等待领取制作';
 $('guideResponsibility').textContent=ready?`制作人：${t.maker_code||'未识别'} · 请核对桌号并送达`:`当前责任人：${t.claimed_code||t.assigned_code||'待分配'} · 送达前不能结束等待`;
 $('guideFinish').classList.toggle('hidden',ready||!mine);$('guideDeliver').classList.toggle('hidden',!ready);
 if(ready){guideStopTimer();$('guideTimerLabel').textContent='制作已完成 · 待送达';$('guideCountdown').textContent='✓';$('guideTimerHint').textContent='本任务的操作计时已停止，请将商品交给正确客人';}
}
async function openRecipeGuide(lineId){const t=(data.production_tasks||[]).find(x=>x.line_id===lineId);if(!t)throw new Error('该任务已完成或不属于本店');
 const info=await getJson('/api/production/recipe?line_id='+encodeURIComponent(lineId)).catch(()=>({fields:{},photos:{}}));guideLine=lineId;guideInfo=info;
 $('guideContext').textContent=`${data.store.name} · ${t.seat_label} · ${t.quantity} 份 · 任务编号 ${lineId.slice(0,8)}`;
 $('guideName').textContent=(info.name||t.product_name_snapshot)+' '+(data.visits.flatMap(v=>v.lines).find(l=>l.id===lineId)?.memo||'');window.BSV86Guide?.linkTask(data.store.id,t.product_id);
 $('guideAction').textContent=String(info.fields?.['操作方式']||'待核准');
 const secs=info.fields?.['制作时长（秒）'];$('guideSeconds').textContent=secs?`${esc(secs)} 秒`:'未核准';
 $('guideFlavor').textContent=String(info.fields?.['风味标签']||'风味详情');
 $('guideTaste').onclick=()=>guideShowInfo('风味描述',`<p>${esc(info.fields?.['风味描述']||'暂无已核准风味描述')}</p>`);
 $('guideStory').onclick=()=>guideShowInfo('产品故事',`<p>${esc(info.fields?.['产品故事']||'暂无已核准产品故事')}</p>`);
 guideSetImage('materials','guideMaterialsImg');guideSetImage('final','guideFinalImg');
 const fields=info.fields||{};
 const instructions=[['配方与用量',fields['配方文字']],['制作步骤',fields['完整制作步骤']],['补充提醒',fields['补充制作说明']],['杯具与装饰',fields['杯具']],['操作力度',fields['操作力度']],['过敏原提醒',fields['过敏原']]].filter(([,val])=>val!==undefined&&val!==null&&String(val).trim());
 $('guideInstructions').innerHTML=instructions.map(([label,val])=>`<div><b>${esc(label)}</b><p>${esc(val)}</p></div>`).join('')||'<div><b>暂无制作资料</b><p>请暂停盲目制作，核对正式配方。</p></div>';
 $('guideSourceNote').textContent=`V9 制作文字 · ${fields['配方版本']||'版本未标注'} · 未核准资料必须人工复核`;
 $('guideOverlay').classList.remove('hidden');guideCloseInfo();guideTaskList();guideStartTimer();guideUpdateActions();
}
function guideFinishConfirm(){const t=guideCurrentTask();if(!t)return;
 if(t.claimed_by!==data.staff.id||t.workflow_state==='READY_TO_SERVE'){flash('此任务不能由当前员工再次确认制作完成',true);return;}
 dialog({eyebrow:'制作完成 · 责任记录',title:t.seat_label+' · '+t.product_name_snapshot,
 body:`<div class="modal-action-heading">请确认已制作完成全部 ${t.quantity} 份</div><p>此步骤<strong>仅登记制作完成</strong>，并不代表客人已收到。制作人将记录为 ${esc(data.staff.code)}，该商品随后转入待上桌。</p>`,confirmText:'确认：我已做完',onConfirm:async()=>{const r=await send('/api/production/finished',{line_id:t.line_id});await refresh();guideTaskList();guideUpdateActions();flash({title:'已完成制作',subject:r.product,detail:t.seat_label+' · 已转入待上桌 · 制作人 '+r.maker_code});}});
}
function guideDeliverConfirm(){const t=guideCurrentTask();if(!t||t.workflow_state!=='READY_TO_SERVE')return;
 dialog({eyebrow:'送达确认 · 最终复核',title:t.seat_label+' · '+t.product_name_snapshot,
 body:`<div class="modal-action-heading">确认已将 ${t.quantity} 份 ${esc(t.product_name_snapshot)} 送达 ${esc(t.seat_label)}？</div><p>请核对：桌号、商品名称和数量。送达人会记录为 ${esc(data.staff.code)}，制作人为 ${esc(t.maker_code||'未知')}。</p>`,confirmText:'确认已送达客人',onConfirm:async()=>{const r=await send('/api/production/serve',{line_id:t.line_id,confirmed_delivered:true});guideClose();await refresh();flash({title:'已送达 '+seatName(r.seat_id),subject:r.product,detail:'制作 '+r.maker_code+' · 送达 '+r.delivered_by+' · 已保存时间'});}});
}
$('guideClose').onclick=guideClose;$('guideInfoClose').onclick=guideCloseInfo;$('guideInfoPop').addEventListener('click',e=>{if(e.target===$('guideInfoPop'))guideCloseInfo();});
$('guideMaterials').onclick=()=>guideImageZoom('materials');$('guideFinishedImage').onclick=()=>guideImageZoom('final');
$('guideTimer').onclick=()=>{if(guideTimerState.phase==='paused'||guideTimerState.phase==='unavailable')guideStartTimer();else guideStopTimer();};
$('guideFinish').onclick=guideFinishConfirm;$('guideDeliver').onclick=guideDeliverConfirm;
setInterval(()=>{if(guideShown())guideUpdateTimer();},80);
function cleanStatus(b){return ['late','critical'].includes(bathroomStage(b).sev);}
function renderCleaning(){const box=$('cleanList');let html='';for(const b of data.bathrooms){const st=bathroomStage(b);html+=`<div class="clean-task ${taskSeverityClass(st.sev)}"><div><span class="task-seat-badge">卫生间</span><strong class="task-command">${st.sev==='normal'?'检查 '+esc(b.label):'立即清洁 '+esc(b.label)}</strong>
 <p>${b.last_clean_at?'上次清洁：'+chinaFull(b.last_clean_at):'暂无清洁记录，首次检查必须立即执行'}</p>
 <b class="clean-timer">${esc(st.text)}</b></div><button class="${st.sev==='normal'?'outline':'danger-button'}" data-cleanbath="${esc(b.id)}">逐项检查并确认</button></div>`;}
 for(const seat of data.seats.filter(x=>x.enabled && x.cleaning_state==='DIRTY')){const st=seatCleaningStage(seat);
 html+=`<div class="clean-task ${taskSeverityClass(st.sev)}"><div><span class="task-seat-badge">${esc(seat.label)}</span><strong class="task-command">请清理 ${esc(seat.label)}</strong><p>检查遗留物品，整理桌面、椅子与纸品</p><b class="clean-timer">${esc(st.text)}</b></div><button class="danger-button" data-cleanseat="${esc(seat.id)}">确认清桌</button></div>`;}
 box.innerHTML=html||'<div class="task-empty">✓ 当前没有清洁任务</div>';
 box.querySelectorAll('[data-cleanbath]').forEach(b=>b.onclick=()=>confirmBathroom(b.dataset.cleanbath));
 box.querySelectorAll('[data-cleanseat]').forEach(b=>b.onclick=()=>confirmSeatClean(getSeat(b.dataset.cleanseat)));
}
function confirmSeatClean(seat){if(!seat)return;dialog({eyebrow:'桌位复位 · 员工确认',title:seat.label,
 body:`<div class="modal-action-heading">请确认 ${esc(seat.label)} 已经清理干净</div><p>请先确认客人已经离开，桌面、器皿、纸品和椅子已整理，恢复到开店标准。</p>
 <label class="task-check"><input id="seatCheck" type="checkbox"/> 我已清理此桌，并恢复到原来的摆放状态</label>`,
 confirmText:'确认清桌，恢复空闲',onConfirm:async()=>{if(!$('seatCheck')?.checked)throw new Error('请先完成现场清洁并勾选确认');
 await send('/api/housekeeping/clean-seat',{seat_id:seat.id,confirmed:true});await refresh();flash({title:'清桌完成',subject:seat.label+' 已恢复空闲',detail:'已记录清洁员工和时间'});}});}
function confirmBathroom(id){const b=data.bathrooms.find(x=>x.id===id);if(!b)return;
 dialog({eyebrow:'卫生间清洁 · 完成后重新计时',title:'卫生间',
 body:`<div class="modal-action-heading">请逐项完成卫生间清洁检查</div><p>当前门店：<strong>${esc(data.store.name)}</strong> · ${esc(b.label)}。四项都完成后才能将红色提示改为绿色。</p>
 <div class="checklist"><label><input type="checkbox" data-bathcheck="paper"/> 已检查并补充厕纸</label>
 <label><input type="checkbox" data-bathcheck="toilet"/> 已清洁马桶和坐圈</label>
 <label><input type="checkbox" data-bathcheck="sink"/> 已清洁洗手台及接触面</label>
 <label><input type="checkbox" data-bathcheck="floor_trash"/> 已检查地面及垃圾</label></div>`,
 confirmText:'四项全部完成，重新计时',onConfirm:async()=>{const checks={};document.querySelectorAll('[data-bathcheck]').forEach(x=>checks[x.dataset.bathcheck]=x.checked);
 if(Object.values(checks).filter(Boolean).length!==4)throw new Error('有清洁检查项未完成');
 await send('/api/housekeeping/clean-bathroom',{bathroom_id:id,checks});await refresh();flash({title:'卫生间清洁完成',subject:b.label+' 已恢复绿色',detail:'下次清洁：'+shortDuration(b.interval_seconds)+'后'});}});}
const AUDIT_NAMES={LOGIN:'登录门店',OPEN_VISIT:'开桌',OPEN_EXISTING:'查看桌次',ADD_DRAFT:'新增待下单商品',REMOVE_DRAFT:'撤销待下单商品',SUBMIT_ORDER_TEST:'正式下单',SUBMIT_AND_TEST_CHECKOUT:'下单并登记结账',ADD_DEMO_ITEM:'旧记录：商品录入',CANCEL_ITEM:'撤销商品',SERVED:'确认已送达上桌',FINISHED_PRODUCTION:'制作完成待上桌',CLAIM_PRODUCTION:'领取制作任务',SET_MEMBER_TEST:'旧记录：会员编号',ASSIGN_MEMBER:'核实并绑定会员',SET_GUESTS:'修改人数',TRANSFER:'转桌',TEST_SETTLE_ROUND:'登记分次结账',DEPART_DEMO:'客人离店',CANCEL_VISIT:'撤单',SEAT_CLEAN:'清桌',BATHROOM_CLEAN:'卫生间清洁',CHANGE_TABLE_MODE:'调整合分桌',CRITICAL_OVERDUE:'⚠ 严重超时事件'};
function renderAudit(){if(page!=='audit')return;loadAudit().catch(e=>flash(e.message,true));}
async function loadAudit(){const p=getRangeParams('audit')+'&category='+encodeURIComponent(auditCategory),obj=await getJson('/api/audit?'+p);
 const box=$('auditList');box.innerHTML=obj.audit.map(x=>`<div class="audit-entry ${x.action==='CRITICAL_OVERDUE'?'critical-entry':''}"><div class="audit-mark"></div><div><div class="audit-info"><strong>${esc(AUDIT_NAMES[x.action]||x.action)}</strong> · ${esc(x.staff_code||'系统自动监测')}</div><div class="audit-time">${chinaFull(x.created_at)} · ${esc(data.store.id)} · 记录 #${x.id}</div>${x.action==='CRITICAL_OVERDUE'?`<p class="audit-critical-note">严重异常 · ${esc(x.detail.category||'')} · 已生成系统事件</p>`:''}</div></div>`).join('')||'<p class="small-muted">当前筛选条件下无记录</p>';}
async function renderHistory(loadMore=false){
 if(data.fuse_live){
 const range=new URLSearchParams(getRangeParams('history')),from=range.get('from'),to=range.get('to')
 $('historyFrom').value=from;$('historyTo').value=to
 if(!from||!to||from>to){$('historyRisk').textContent='请选择正确的营业日期';return}
 const x=await getJson('/api/history?business_from='+from+'&business_to='+to+'&offset='+(loadMore?historyOffset:0))
 if(from!==$('historyFrom').value||to!==$('historyTo').value||!data?.can_report)return
 $('historySummary').textContent=x.basis+' · '+yuan(x.net)
 $('historyRisk').textContent='按保存时的营业日汇总。商品按结清桌次最后登记日统计，退款单列。'
 const list=$('historyList')
 if(!loadMore){historyOffset=0;list.replaceChildren()}
 for(const e of x.events){const b=document.createElement('button');b.textContent=[chinaFull(e.stamp),e.seat,e.channel,yuan(e.amount),'查看收据'].join(' · ');b.onclick=safe(()=>showReceipt(e.visit,false));list.append(b)}
 historyOffset+=x.events.length
 $('historyMore').classList.toggle('hidden',historyOffset>=x.count)
 $('historyChart').textContent=x.rows.length?'见下方各渠道金额':'本时段无登记'
 $('historyClosures').textContent=x.products.map(p=>p.name+' ×'+p.quantity+' '+yuan(p.cents)).join(' ｜ ')
 document.querySelector('.history-closures h3').textContent='已结桌次商品'
 document.querySelector('.history-closures p').textContent='按最后一笔登记营业日列示，退款另计'
 $('historyCount').textContent=historyOffset+' / '+x.count
 $('historyReport').replaceChildren()
 const max=Math.max(1,...x.rows.map(r=>Math.abs(r.cents)))
 for(const r of x.rows){const line=document.createElement('p'),bar=document.createElement('progress');bar.max=max;bar.value=Math.abs(r.cents);line.textContent=r.day+' · '+r.channel+' · '+(r.kind==='REGISTER'?'登记':'退回')+' '+yuan(r.cents)+' ';line.append(bar);$('historyReport').append(line)}
 $('historyExport').onclick=()=>{
 const blob=new Blob(['\ufeff营业日,渠道,类型,笔数,登记分\r\n'+x.rows.map(r=>[r.day,r.channel,r.kind,r.n,r.cents].join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'})
 const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='POS-'+from+'-'+to+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)}
 return
 }

 validateHistoryFilter();
 if(!loadMore)historyOffset=0;
 const params=getRangeParams('history')+'&offset='+historyOffset;
 const obj=await getJson('/api/history?'+params);
 const summary=obj.summary||{};
 if(!loadMore){
   const cards=[
     ['结账登记笔数',String(summary.checkout_count||0),'包含未离店桌次的分次结账'],
     ['账面金额',yuan(summary.gross_cents),'已结账商品原价'],
     ['优惠金额',yuan(summary.discount_cents),'下单时优惠快照'],
     ['折后应收',yuan(summary.due_cents),'账面金额－优惠金额'],
     ['登记结账',yuan(summary.registered_cents),'尚未连接支付机构核验']
   ];
   $('historySummary').innerHTML=cards.map(([label,amount,desc],i)=>`<div class="history-card ${i===4?'emphasis':''}"><span>${esc(label)}</span><b>${esc(amount)}</b><small>${esc(desc)}</small></div>`).join('');
   const mismatch=Number(summary.mismatch_count||0),missing=Number(summary.missing_items_count||0);
   const delta=Number(summary.difference_cents||0);
   $('historyRisk').innerHTML=(mismatch||missing)?`<strong>发现 ${mismatch} 笔结账金额与商品行不一致</strong><span>登记差额合计 ${yuan(delta)}；其中商品关联缺失 ${missing} 笔。请打开明细逐笔复核，不要直接视为真实多收或少收。</span>`:`<strong>登记结账与对应商品金额一致</strong><span>本期已登记结账金额与已结账商品折后应收一致；真实到账仍需支付平台核验。</span>`;
   $('historyRisk').className='history-risk-note '+((mismatch||missing)?'has-risk':'');
   const daily=obj.report||[];
   const max=Math.max(1,...daily.map(r=>Math.max(0,Number(r.registered_cents||0))));
   const chartRows=[...daily].reverse();
   $('historyChart').innerHTML=chartRows.length?chartRows.map(r=>`<div class="history-chart-col" title="${esc(r.date)} · 登记 ${yuan(r.registered_cents)}"><div class="history-bar-value">${yuan(r.registered_cents)}</div><div class="history-bar-track"><div class="history-bar" style="height:${Math.max(4,Number(r.registered_cents||0)/max*100)}%"></div></div><span>${esc(r.date.slice(5))}</span></div>`).join(''):'<p class="history-report-empty">选定日期内暂无结账登记</p>';
   $('historyReport').innerHTML=daily.length?`<div class="report-row head"><span>日期</span><span>账面</span><span>优惠</span><span>折后应收</span><span>登记结账</span></div>${daily.map(r=>`<div class="report-row"><span class="report-date"><b>${esc(r.date)}</b><small>${r.checkout_count}笔</small></span><span class="mono">${yuan(r.gross_cents)}</span><span class="mono">${yuan(r.discount_cents)}</span><span class="mono">${yuan(r.due_cents)}</span><b class="mono">${yuan(r.registered_cents)}</b></div>`).join('')}`:'<div class="history-report-empty">当前日期范围内没有结账数据</div>';
   const closed=obj.history||[];
   $('historyClosures').innerHTML=closed.length?closed.map(v=>`<div class="visit-row"><div><div class="visit-seat">${esc(v.seat_label)} · ${v.status==='CANCELLED'?'已撤单':'已离店'}</div><div class="visit-caption">${chinaFull(v.created_at)} 至 ${chinaFull(v.closed_at)} · 桌次 ${esc(v.id.slice(0,8))}</div></div><button class="outline" data-receipt="${esc(v.id)}">查看完整单据</button></div>`).join(''):'<p class="small-muted">选定日期暂无已结束的桌次；未离店但已分次结账的登记仍统计在上方</p>';
   $('historyClosures').querySelectorAll('[data-receipt]').forEach(b=>b.onclick=safe(()=>showReceipt(b.dataset.receipt,false)));
 }
 const items=obj.checkouts||[];
 const html=items.map(c=>`<div class="visit-row"><div class="history-checkout-main"><div class="visit-seat">${esc(c.seat_label)} · ${yuan(c.registered_cents)}</div><div class="visit-caption">${chinaFull(c.created_at)} · ${c.item_count}件商品 · ${c.visit_status==='OPEN'?'客人仍在店':'桌次已结束'}</div><div class="visit-caption">账面 ${yuan(c.gross_cents)} · 优惠 ${yuan(c.discount_cents)} · 折后应收 ${yuan(c.due_cents)} ${c.difference_cents?' · ⚠ 差额 '+yuan(c.difference_cents):''}</div></div><button class="outline" data-receipt="${esc(c.visit_id)}">查完整结账单</button></div>`).join('');
 const list=$('historyList');
 if(loadMore)list.insertAdjacentHTML('beforeend',html);
 else list.innerHTML=html||'<p class="small-muted">当前筛选日期没有结账登记</p>';
 list.querySelectorAll('[data-receipt]').forEach(b=>{if(!b.dataset.wired){b.dataset.wired='1';b.onclick=safe(()=>showReceipt(b.dataset.receipt,false));}});
 historyOffset=obj.offset+items.length;
 $('historyCount').textContent=`已显示 ${historyOffset} / ${summary.checkout_count||0} 笔结账登记`;
 $('historyMore').classList.toggle('hidden',!obj.has_more);
}
async function showReceipt(visitId,printWanted){const r=await getJson('/api/receipt?visit_id='+encodeURIComponent(visitId)),v=r.visit,store=r.store;
 const seatTrace=v.seat_history.map(x=>`${esc(x.from_label||'初始入座')} → ${esc(x.to_label)}（${chinaTime(x.created_at)}）`).join('<br/>');
 const lines=v.lines.filter(x=>x.status!=='CANCELLED');const total=lines.reduce((sum,l)=>sum+l.price_cents*l.quantity,0);
 if(r.registrations?.length)v.checkouts=r.registrations.map(x=>({...x,created_at:x.registered_at}));
 const settled=v.checkouts.reduce((sum,x)=>sum+x.amount_cents,0);
 $('receiptContent').innerHTML=`<div class="receipt-paper"><div class="receipt-watermark">消费记录 · 收款待核验</div>
 <h2>BAR ST. VINCENT</h2><p class="receipt-sub">电子消费记录 / 结账单</p><h3>${esc(store.name)}</h3>
 <p>${esc(store.district)} · ${esc(store.business_type)}</p><p>门店编号：${esc(store.id)}</p><p>桌次编号：${esc(v.id)}</p>
 <p>到店时间：${chinaFull(v.created_at)}<br/>离店时间：${chinaFull(v.closed_at)}</p>
 <p>座位变更：<br/>${seatTrace||esc(v.seat_id)}</p>
 <p>登记人数：${v.guests}<br/>关联会员：${esc(v.member_references.map(x=>x.member_reference).join('、')||'未关联')}</p>
 <div class="receipt-divider"></div><h4>商品 / 下单时间 / 上桌时间</h4>
 ${lines.map(l=>`<div class="receipt-line"><strong>${esc(l.product_name_snapshot)} ×${l.quantity}</strong><span>${yuan(l.price_cents*l.quantity)}</span></div><small>下单 ${chinaTime(l.created_at)} · 制作 ${esc(l.maker_code||'未记录')} · 送达 ${esc(l.delivered_by||'未记录')} · 上桌 ${chinaTime(l.served_at)} · ${esc(l.status)}</small>`).join('')}
 <div class="receipt-divider"></div><div class="receipt-line"><strong>商品消费累计</strong><strong>${yuan(total)}</strong></div>
 <div class="receipt-line"><span>已登记结账合计</span><strong>${yuan(settled)}</strong></div><div class="receipt-divider"></div>
 <p>结账登记次数：${v.checkouts.length}</p>${v.checkouts.map((x,i)=>`<p>${i+1}. ${chinaFull(x.created_at)} · ${yuan(x.amount_cents)}</p>`).join('')}
 <p>退款登记：${yuan(-(r.refunds||[]).reduce((t,x)=>t+x.amount,0))}</p><p>纸质选择：${v.closure?.print_preference==='PAPER'?'需要纸质版':'不需要纸质版或尚未离店'}</p>
 <p class="receipt-disclaimer">支付机构尚未连接：以上结账登记均未核验真实到账，不是发票或有效收款证明。</p></div>`;
 $('receiptModal').classList.remove('hidden');if(printWanted)flash({title:'已生成结账单',subject:'请选择是否打印纸质版',detail:'打印预览并不代表收款已核验'});}
function openManual(){const store=data.store;
 const available=data.documents.filter(d=>d.available && d.kind.startsWith('FLOOR'));
 const docImg=available.map(d=>d.file_url?`<details class="original-image"><summary>${esc(d.title)}</summary><img class="manual-floor-image" src="${esc(d.file_url)}" alt="${esc(d.title)}" /></details>`:'').join('');
 $('manualContent').innerHTML=`<p class="eyebrow">BSV1 · ${esc(store.id)} · 门店资料</p><h2>${esc(store.name)}｜工作资料</h2>
 <div class="manual-meta"><span>${esc(store.district)}</span><span>${esc(store.business_type)}</span><span>${esc(store.id)}</span></div>
 <div class="manual-section"><h3>员工手册与设备工作流程</h3><p>本店正式员工手册 PDF 尚未导入。未来这里展示设备使用注意事项、交接和安全规则，仅允许本店授权员工访问。</p><button class="outline" disabled>员工手册 PDF · 待导入</button></div>
 <div class="manual-section"><h3>本店原始图纸与座位编号</h3>${docImg||'<p>本店图纸尚未上传。</p>'}</div>
 <div class="manual-section"><h3>方向识别原则</h3><p>座位左右关系以调酒师在吧台内实际工作位置的视角为准；左右邻座由本店独立定义，不能跨店继承。</p></div>`;
 $('manualModal').classList.remove('hidden');
}
function updateClockUI(){if(!data)return;
 document.querySelectorAll('.time-counter').forEach(node=>{const age=elapsed(node.dataset.start),sev=severity(age);node.textContent=waitLabel(age);
 const parent=node.closest('.work-item,.queue-task');if(parent){parent.classList.remove('normal','warning','late','critical');parent.classList.add(sev);}});
 const buck=allPending().map(x=>severity(elapsed(x.created_at))).join('|')+'|'+data.bathrooms.map(b=>bathroomStage(b).sev).join('|')+
 '|'+data.seats.filter(s=>s.cleaning_state==='DIRTY').map(s=>seatCleaningStage(s).sev).join('|');
 if(buck!==ageBucket){ageBucket=buck;renderAlerts(allPending(),data.seats.filter(x=>x.enabled&&x.cleaning_state==='DIRTY'),data.bathrooms.filter(cleanStatus));}
 if(page==='map'){renderSeats();}if(page==='queue'){renderQueue();}if(page==='clean')renderCleaning();
}
function setPage(next){page=next;render();if(next==='catalog')renderCatalogList();if(next==='history')renderHistory().catch(e=>flash(e.message,true));
 if(next==='audit')loadAudit().catch(e=>flash(e.message,true));}

document.querySelectorAll('.nav-button').forEach(b=>b.onclick=()=>setPage(b.dataset.page));
 document.querySelectorAll('[data-range]').forEach(b=>b.onclick=()=>{const [scope,range]=b.dataset.range.split(':');
  if(scope==='audit')auditRange=range;else {historyRange=range;if(range==='custom'&&(!$('historyFrom').value||!$('historyTo').value)){$('historyFrom').value=chinaDay().slice(0,8)+'01';$('historyTo').value=chinaDay();}}
  document.querySelectorAll('[data-range^="'+scope+':"]').forEach(x=>x.classList.toggle('is-active',x===b));
  if(scope==='audit')loadAudit().catch(e=>flash(e.message,true));else renderHistory().catch(e=>flash(e.message,true));});
 $('auditCategory').onchange=()=>{auditCategory=$('auditCategory').value;loadAudit().catch(e=>flash(e.message,true));};
 ['audit','history'].forEach(scope=>{['From','To'].forEach(part=>$(scope+part).onchange=()=>{
   if(scope==='audit')auditRange='custom';else historyRange='custom';
   document.querySelectorAll('[data-range^="'+scope+':"]').forEach(x=>x.classList.remove('is-active'));
   (scope==='audit'?loadAudit():renderHistory()).catch(e=>flash(e.message,true));
 });});

async function logoutCurrent(){
 await send('/api/logout');showLogin();unresolvedActions.clear();
 if(deviceRequired)location.assign('/staff');
 else flash('已退出当前门店，请重新选择地区和具体门店');
}
$('logoutBtn').onclick=safe(logoutCurrent);
$('switchStoreBtn').onclick=()=>dialog({eyebrow:'防误操作 · 门店切换',title:'退出当前门店并重新选择？',
 body:`<p>当前为 <b>${esc(data.store.name)}</b>。切换门店必须重新选择地区、具体门店，并以授权员工代码重新登录。</p>`,
 confirmText:'确认退出，重新选择',onConfirm:logoutCurrent});
$('refreshBtn').onclick=safe(async()=>{await refresh();await loadHealth(true);if(page==='history')await renderHistory();flash('已从本店数据库刷新');});
$('systemCheckBtn').onclick=safe(async()=>{await loadHealth();openHealthDialog();});
$('systemCheckBadge').onclick=safe(async()=>{if(!systemHealth)await loadHealth();openHealthDialog();});
$('historyMore').onclick=safe(()=>renderHistory(true));
$('historyExport').onclick=safe(async()=>{validateHistoryFilter();const path='/api/reports/checkout-csv?'+getRangeParams('history');const a=document.createElement('a');a.href=path;a.download='';document.body.appendChild(a);a.click();a.remove();});
$('catalogBtn').onclick=()=>setPage('catalog');
$('catalogSearch').oninput=renderCatalogList;$('catalogDomain').onchange=renderCatalogList;
$('closeCatalogDetail').onclick=()=>$('catalogDetailModal').classList.add('hidden');
$('catalogDetailModal').onclick=e=>{if(e.target===$('catalogDetailModal'))$('catalogDetailModal').classList.add('hidden');};
$('sourceImageBtn').onclick=openManual;$('closeManual').onclick=()=>$('manualModal').classList.add('hidden');
$('manualModal').onclick=e=>{if(e.target===$('manualModal'))$('manualModal').classList.add('hidden');};
$('closeReceipt').onclick=()=>$('receiptModal').classList.add('hidden');
$('printReceiptBtn').onclick=()=>window.print();$('receiptModal').onclick=e=>{if(e.target===$('receiptModal'))$('receiptModal').classList.add('hidden');};

$('detailSheet').addEventListener('click',e=>{if(e.target===$('detailSheet'))setPage('map');});
$('detailDismiss').onclick=()=>setPage('map');
$('modal').addEventListener('click',e=>{if(e.target===$('modal'))$('modalCancel').click();});
document.addEventListener('keydown',e=>{
 if(!$('modal').classList.contains('hidden')){
   if(e.key==='Escape'){e.preventDefault();$('modalCancel').click();return;}
   if(e.key==='Tab'){
     const actions=[...$('modal').querySelectorAll('button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), summary')]
       .filter(element=>element.getClientRects().length);
     const first=actions[0],last=actions.at(-1),current=document.activeElement;
     if(!first||(e.shiftKey?(current===first||!actions.includes(current)):(current===last||!actions.includes(current)))){
       e.preventDefault();
       (e.shiftKey?last:first)?.focus();
     }
   }
   return;
 }
 if(e.key==='Escape'){
 if(guideShown()){if(!$('guideInfoPop').classList.contains('hidden'))guideCloseInfo();else guideClose();return;}
 if(!$('modal').classList.contains('hidden'))$('modalCancel').click();
 $('manualModal').classList.add('hidden');$('receiptModal').classList.add('hidden');$('catalogDetailModal').classList.add('hidden');if(page!=='map')setPage('map');}});
window.addEventListener('resize',()=>{document.documentElement.style.setProperty('--app-height',window.innerHeight+'px');});document.documentElement.style.setProperty('--app-height',window.innerHeight+'px');
if(internalStage){
 const link=$('menuEntry');link.href='/cocktail/?from=pos';
 const back=document.createElement('a');back.href='/';back.textContent='返回工作台';back.className='outline';
 link.after(back);
}
if(window.visualViewport){
 const viewport=window.visualViewport;
 const fit=()=>{
   const root=document.documentElement.style;
   root.setProperty('--pos-vv-height',Math.round(viewport.height)+'px');
   root.setProperty('--pos-vv-top',Math.round(viewport.offsetTop)+'px');
   root.setProperty('--pos-vv-left',Math.round(viewport.offsetLeft)+'px');
   root.setProperty('--pos-vv-right',Math.round(Math.max(0,window.innerWidth-viewport.width-viewport.offsetLeft))+'px');
 };
 viewport.addEventListener('resize',fit);viewport.addEventListener('scroll',fit);fit();
}
setInterval(updateClockUI,1000);
setInterval(()=>{if(data&&document.visibilityState==='visible'&&!busy)heartbeat();},20000);
function scheduleSync(delay=9000){
 clearTimeout(syncTimer);
 syncTimer=setTimeout(async()=>{
   if(!data||document.visibilityState!=='visible'||busy||transfer||!$('modal').classList.contains('hidden')){scheduleSync(9000);return;}
   try{
     await refresh(true);
     if(guideShown()){guideTaskList();if(!guideCurrentTask()){guideClose();flash('当前制作任务已发生变化，请重新确认');}else guideUpdateActions();}
     syncFailures=0;syncBackoffIndex=0;$('syncOffline').classList.add('hidden');scheduleSync(9000);
   }catch(e){
     syncFailures++;
     if(syncFailures>=2)$('syncOffline').classList.remove('hidden');
     else flash('数据同步失败，请检查连接：'+e.message,true);
     const delays=[2000,4000,8000,15000,30000];
     const retry=delays[Math.min(syncBackoffIndex,delays.length-1)];syncBackoffIndex=Math.min(syncBackoffIndex+1,delays.length-1);
     scheduleSync(retry);
   }
 },delay);
}
$('offlineRetry').onclick=safe(async()=>{await refresh();await loadHealth(true);syncFailures=0;syncBackoffIndex=0;$('syncOffline').classList.add('hidden');scheduleSync(9000);flash({title:'数据连接已恢复',detail:'请核实当前门店订单与清洁状态'});});
async function init(){try{const init=await getJson('/api/bootstrap');allStores=init.stores;applyDeviceSettings(init);wireLocation();selectRequestedStore();await loadHealth(true);
 try{await getState();showApp();render();showPendingCritical();}catch{showLogin();renderSystemHealth();}}catch(e){$('loginError').textContent='暂时无法打开点单台。'+e.message;showLogin();renderSystemHealth();}}
setInterval(()=>{if(document.visibilityState==='visible')loadHealth(true);},30000);
init();
})();

;
/* BSV POS86 independent guide. Uses existing same-origin identity / knowledge API only.
   No order, approval, payment or attendance writes. */
(() => {
'use strict';
if(location.pathname.replace(/\/$/,'')!=='/pos'||document.getElementById('bsv86-launch'))return;
const make=(tag,txt,cls)=>{const e=document.createElement(tag);if(txt!=null)e.textContent=String(txt);if(cls)e.className=cls;return e};
const button=(txt,fn,cls)=>{const b=make('button',txt,cls);b.type='button';b.addEventListener('click',fn);return b};
const root=make('section',null,'bsv86-panel');root.id='bsv86-panel';root.hidden=true;root.setAttribute('aria-label','独立调酒引导');root.setAttribute('role','region');
const launch=button('调酒引导',()=>open(window.bsvCurrentStore||null));launch.id='bsv86-launch';
const header=make('header',null,'bsv86-header'),title=make('h2','调酒引导'),close=button('返回点单',()=>{generation++;detailGeneration++;root.hidden=true;body.replaceChildren();items=[];launch.focus()});
const storeSelect=make('select');storeSelect.setAttribute('aria-label','当前制作门店');
const status=make('div',null,'bsv86-status');status.setAttribute('role','status');
const nav=make('nav',null,'bsv86-cats'), search=make('input');search.type='search';search.placeholder='输入酒名 / 首字母 / 编号，例如 JF';search.setAttribute('aria-label','查找商品');
const body=make('main',null,'bsv86-body');
header.append(title,storeSelect,close);root.append(header,status,nav,search,body);
let scopes=[],scope=null,items=[],category='全部',generation=0,detailGeneration=0,current=null,history=[];
const categories=['全部','经典','环球','特调','小食','套餐','预调','其他'];
const validId=x=>typeof x==='string'&&/^[CPK]\d{6}$/.test(x);
function classify(x){
 if(x.product_id.startsWith('K'))return '套餐';
 if(x.product_id.startsWith('P'))return '预调';
 const c=String(x.category||'');
 return ['经典','环球','特调','小食'].find(k=>c.includes(k))||'其他';
}
function notice(txt){status.textContent=txt}
async function api(path,params={}){
 const r=await fetch('/api/v1/knowledge/'+path+'?'+new URLSearchParams(params),{credentials:'same-origin',cache:'no-store',headers:{Accept:'application/json'},signal:AbortSignal.timeout(12000)});
 if(!r.ok)throw new Error(r.status===401?'请先登录公司员工中心，再返回点单。':r.status===403?'账号无此门店制作资料权限。':'资料暂时无法读取（'+r.status+'），请重试。');
 return r.json()
}
function params(s=scope){return {legal_entity_id:s.legal_entity_id,store_id:s.store_id}}
function fail(e){items=[];scope=null;nav.replaceChildren();body.replaceChildren(make('p',e.message||'连接失败，请重试。'),button('重新连接',()=>open()),button('前往员工中心',()=>location.assign('/staff')))}
function tabs(){nav.replaceChildren();for(const c of categories){const b=button(c,()=>{category=c;history=[];detailGeneration++;renderList()});b.setAttribute('aria-pressed',String(c===category));nav.append(b)}}
async function open(prefer=null,productId=null){
 root.hidden=false;nav.replaceChildren();close.focus();body.replaceChildren();storeSelect.replaceChildren();scope=null;items=[];history=[];current=null;search.value='';category='全部';tabs();notice('正在读取授权门店…');
 const g=++generation;detailGeneration++;
 try{
  const r=await api('context');if(g!==generation)return;
  scopes=(Array.isArray(r.stores)?r.stores:[]).filter(s=>typeof s.store_id==='string'&&typeof s.legal_entity_id==='string');
  storeSelect.append(new Option('请选择实际所在门店',''));
  for(let i=0;i<scopes.length;i++)storeSelect.append(new Option(scopes[i].name+' · '+scopes[i].store_id,String(i)));
  if(!scopes.length)throw Error('没有可用门店权限，请联系总部。');
  const index=prefer?scopes.findIndex(s=>s.store_id===prefer):scopes.length===1?0:-1;
  if(index>=0){storeSelect.value=String(index);await selectScope();if(g+1===generation&&validId(productId)&&items.some(x=>x.product_id===productId))await detail(productId)}else notice('先选择当前实际门店，再读取本店制作资料。')
 }catch(e){if(g===generation){notice('未连接');fail(e)}}
}
async function selectScope(){
 const g=++generation;detailGeneration++;body.replaceChildren();items=[];history=[];current=null;
 scope=storeSelect.value===''?null:scopes[Number(storeSelect.value)];
 if(!scope){notice('请选择实际门店');return}
 const active=scope;notice('正在更新 '+active.name+' 的商品…');
 try{
  const merged=new Map();let offset=0,total=null,version=null;
  do {
   const r=await api('search',{...params(active),kind:'ALL',offset});
   if(g!==generation)return;
   if(!Array.isArray(r.items)||!Number.isSafeInteger(r.total)||r.total<0||r.total>10000||typeof r.source_sha256!=='string')throw Error('商品返回格式不完整，请联系总部。');
   if(total!==null&&(total!==r.total||version!==r.source_sha256))throw Error('资料正在更新，请重新读取。');
   total=r.total;version=r.source_sha256;
   for(const x of r.items){if(!validId(x.product_id)||merged.has(x.product_id))throw Error('商品编号重复或无效，请联系总部。');merged.set(x.product_id,x)}
   offset+=r.items.length;if(offset<total&&!r.items.length)throw Error('资料分页不完整，请重试。');
  }while(offset<total);
  if(merged.size!==total)throw Error('资料数量不一致，请重试。');
  items=[...merged.values()];notice(active.name+' · '+items.length+' 项 · 实时资料');renderList()
 }catch(e){if(g===generation){notice('读取失败');fail(e)}}
}
// Match Chinese names by GB2312 initials, consistent with bsv_collab.initials.
let initialsMap;
function initials(value){
 if(!initialsMap){
  initialsMap=new Map();
  try{
   const decoder=new TextDecoder('gbk',{fatal:true});
   const bounds=[-20319,-20284,-19775,-19218,-18711,-18527,-18240,-17923,-17418,-16475,-16213,-15641,-15166,-14923,-14915,-14631,-14150,-14091,-13319,-12839,-12557,-11848,-11056,-10247,-10232,-10000];
   const letters='abcdefghjklmnopqrstwxyz';
   for(let hi=176;hi<=215;hi++)for(let lo=161;lo<=254;lo++){
    const code=hi*256+lo-65536;
    for(let i=0;i<letters.length;i++)if(code>=bounds[i]&&code<bounds[i+1]){
     try{const c=decoder.decode(new Uint8Array([hi,lo]));if(c.length===1)initialsMap.set(c,letters[i])}catch{}
     break
    }
   }
  }catch{}
 }
 return [...String(value||'')].map(c=>initialsMap.get(c)||(c.charCodeAt(0)<128?c.toLowerCase():'')).join('')
}
function matches(x,q){
 return [x.name,x.english_name,x.initials,x.pinyin,x.aliases,x.product_id,x.category,initials(x.name)]
 .some(v=>String(v||'').toLowerCase().includes(q))
}
function renderList(){
 current=null;tabs();body.replaceChildren();if(!scope)return;
 const q=search.value.trim().toLowerCase();const rows=items.filter(x=>(category==='全部'||classify(x)===category)&&(!q||matches(x,q)));
 const grid=make('div',null,'bsv86-grid');
 for(const x of rows){const b=button(null,()=>{history=[];detail(x.product_id)});b.append(make('strong',x.name),make('small',x.product_id+' · '+(x.category||classify(x))+(x.approved===true?'':' · 待核准')));grid.append(b)}
 body.append(rows.length?grid:make('p','本分类暂未找到商品。可点“全部”继续查找。'))
}
function line(txt){return make('p',txt)}
function mediaView(d,store){
 const wrap=make('div',null,'bsv86-media-pair');
 const text=(kind)=>kind==='recipe'?[...(d.methods?.standard?.inputs||[])].map(x=>[x.name||x.item_id,x.quantity,x.unit].filter(Boolean).join(' ')).concat((d.methods?.standard?.steps||[]).map(x=>typeof x==='string'?x:x.text||'')):[d.methods?.standard?.glassware||'',d.presentation||''];
 for(const [kind,label] of [['recipe','配方图'],['product','产品图']]){
  const item=d.media?.[kind];
  let src=null;
  // URLs must be issued by the authorized same-origin knowledge route.
  if(d.approved===true&&item?.approved===true&&typeof item.url==='string'){
   const u=new URL(item.url,location.origin);
   if(u.origin===location.origin&&u.pathname==='/api/v1/knowledge/photo'&&u.searchParams.get('product_id')===d.product_id&&u.searchParams.get('kind')===kind)src=u.href;
  }
  if(!src&&kind==='product'&&d.has_photo&&d.approved===true)src='/api/v1/knowledge/photo?'+new URLSearchParams({...params(store),product_id:d.product_id,revision_id:d.recipe_revision_id||'',revision:d.recipe_revision_id||''});
  const b=button(label+(src?' · 点击放大':' · 暂无图片'),()=>{
   const dialog=make('dialog',null,'bsv86-media-dialog');
   const close=button('关闭',()=>dialog.close());
   dialog.append(close,make('h3',label));
   if(src){const img=make('img');img.src=src;img.alt=label;dialog.append(img)}
   for(const t of text(kind).filter(Boolean))dialog.append(line(t));
   dialog.addEventListener('click',e=>{if(e.target===dialog)dialog.close()});
   dialog.addEventListener('close',()=>dialog.remove(),{once:true});
   document.body.append(dialog);dialog.showModal();
  });
  if(src){const img=make('img');img.src=src;img.alt=label;img.addEventListener('error',()=>img.remove());b.prepend(img)}
  wrap.append(b);
 }
 return wrap
}
function timerView(seconds){
 const box=make('div',null,'bsv86-timer');
 if(!Number.isSafeInteger(seconds)||seconds<=0||seconds>86400){box.append(line('制作时长未核准'));return box}
 const label=make('span',seconds+' 秒'),bar=make('progress');bar.max=seconds;bar.value=seconds;
 let deadline=0,interval=0;
 const start=button('开始倒计时',()=>{
  clearInterval(interval);deadline=performance.now()+seconds*1000;
  const tick=()=>{if(!box.isConnected){clearInterval(interval);return}
   const left=Math.max(0,(deadline-performance.now())/1000);bar.value=left;label.textContent=left?Math.ceil(left)+' 秒':'计时结束，请确认出品';
   if(!left){clearInterval(interval);start.textContent='重新计时'}
  };start.textContent='重新计时';interval=setInterval(tick,200);tick()
 });
 box.append(label,bar,start);return box
}
function methodView(d,m,kind){
 const section=make('section',null,'bsv86-section');section.append(make('h3',kind==='premix'?'预调做法':'原始做法'));
 if(!m){section.append(line('未登记可用做法，请联系负责人。'));return section}
 if(!m.inputs?.length||!m.steps?.length||m.inputs.some(x=>!x.unit||!(Number(x.quantity)>0)))section.append(make('div','用量或步骤不完整 · 仅供查阅，请联系负责人','bsv86-warning'));
 if(m.glassware)section.append(line('杯具：'+m.glassware));
 const inputs=Array.isArray(m.inputs)?m.inputs:[];if(inputs.length){section.append(make('h4','物料与用量'));for(const x of inputs){const r=make('div',null,'bsv86-input');r.append(make('strong',x.name||x.item_id),make('b',[x.quantity,x.unit].filter(Boolean).join(' ')||'用量未登记'));const loc=x.location;if(loc&&loc.confirmed===true&&loc.store_id===scope.store_id&&loc.legal_entity_id===scope.legal_entity_id)r.append(line([loc.area,loc.station,loc.cabinet,loc.level,loc.drawer,loc.direction].filter(Boolean).join(' → ')||'位置未细化'));else r.append(line('本店存放位置未确认'));if(x.note)r.append(line(x.note));section.append(r)}}
 if(kind==='standard'&&d.reference_recipe_text)section.append(make('h4','原配方文字（待核准）'),line(d.reference_recipe_text));
 else if(!inputs.length)section.append(line('未登记结构化物料。'));
 if(m.steps?.length){section.append(make('h4','制作步骤'));const ol=make('ol');for(const s of m.steps){ol.append(make('li',typeof s==='string'?s:s?.text||'步骤格式待核对'))}section.append(ol)}else section.append(line('制作步骤未登记，请勿自行推断。'));
 if(m.notes)section.append(line(m.notes));section.append(timerView(m.duration_seconds ?? ((m.step_metadata||[]).length && (m.step_metadata||[]).every(x=>Number.isSafeInteger(x.duration_sec)) ? m.step_metadata.reduce((n,x)=>n+x.duration_sec,0) : null)));return section
}
async function detail(id){
 if(!scope||!validId(id))return;const g=generation,dg=++detailGeneration,active=scope;body.replaceChildren(button('返回商品',()=>{detailGeneration++;history=[];renderList()}),line('正在读取最新配方…'));
 try{
  const d=await api('detail',{...params(active),product_id:id});if(g!==generation||dg!==detailGeneration)return;
  if(d.product_id!==id)throw Error('商品编号不匹配。');
  current=id;body.replaceChildren();const top=make('div',null,'bsv86-detailbar');
  top.append(button(history.length?'返回上一个商品':'返回分类',()=>{const last=history.pop();last?detail(last):renderList()}),make('h3',d.name+' · '+id),button('刷新本配方',()=>detail(id)));body.append(top);
  if(d.approved!==true||d.state==='REFERENCE')body.append(make('div','原始资料待核准：请与当班负责人核对，不代表正式制作标准。','bsv86-warning'));
  if(d.allergens)body.append(make('div','过敏原：'+d.allergens,'bsv86-warning'));
  body.append(mediaView(d,active));
  if(id.startsWith('K')){if(d.methods?.standard?.notes)body.append(line(d.methods.standard.notes));if(d.reference_recipe_text)body.append(line(d.reference_recipe_text));
   const s=make('section',null,'bsv86-section');s.append(make('h3','套餐组成'));
   for(const slot of d.slots||[]){s.append(make('h4',[slot.name,slot.quantity].filter(Boolean).join(' · ')));if(slot.selection_rule)s.append(line(slot.selection_rule));if(slot.fulfillment_constraint)s.append(line(slot.fulfillment_constraint));for(const x of slot.choices||[]){if(validId(x.product_id))s.append(button(x.name,()=>{history.push(id);detail(x.product_id)}));else s.append(line(x.name||'未关联成品'))}}
   for(const x of d.reference_related_products||[]){if(validId(x.product_id))s.append(button('参考关联 · '+x.name,()=>{history.push(id);detail(x.product_id)}))}
   if(!(d.slots?.length||d.reference_related_products?.length))s.append(line('套餐关联未登记；请核对已审批权益。'));
   body.append(s)
  }else{
   const switcher=make('nav',null,'bsv86-methods'),target=make('div');
   const available=d.approved===true&&d.alternative_enabled===true&&!!d.methods?.premix&&d.premix_evidence&&['store_confirmed','label_valid','batch_valid','expiry_valid','method_approved'].every(k=>d.premix_evidence[k]===true);
   const original=button('原始做法',()=>show('standard'));
   const premix=button(available?'预调做法':'预调做法 · 未核准/不可用',()=>show('premix'));premix.disabled=!available;
   function show(k){original.setAttribute('aria-pressed',String(k==='standard'));premix.setAttribute('aria-pressed',String(k==='premix'));target.replaceChildren(methodView(d,d.methods?.[k],k))}
   switcher.append(original,premix);body.append(switcher,target);show('standard')
  }
  if(d.recipe_revision_id)body.append(make('small','资料版本：'+d.recipe_revision_id))
 }catch(e){if(g===generation&&dg===detailGeneration)fail(e)}
}
storeSelect.addEventListener('change',selectScope);
search.addEventListener('input',()=>{history=[];detailGeneration++;renderList()});
document.body.append(launch,root);
let lastActivity=Date.now()
for(const ev of ['pointerdown','keydown','input'])root.addEventListener(ev,()=>lastActivity=Date.now())
const guard=new MutationObserver(()=>{if(!root.hidden)lastActivity=Date.now()});guard.observe(root,{attributes:true,attributeFilter:['hidden']})
setInterval(()=>{if(!root.hidden&&Date.now()-lastActivity>300000)close.click()},15000)
window.addEventListener('pagehide',()=>{if(!root.hidden)close.click()})

function mount(){const el=document.querySelector('#appPage:not(.hidden) .side-nav')||document.querySelector('.login-card')||document.body;if(launch.parentElement!==el)el.prepend(launch)}
mount();if(document.getElementById('appPage'))new MutationObserver(mount).observe(document.getElementById('appPage'),{attributes:true,attributeFilter:['class']});
document.addEventListener('keydown',e=>{if(!root.hidden&&e.key==='Escape'){e.stopImmediatePropagation();close.click()}},true);
window.BSV86Guide={open:(store)=>open(store),linkTask:(store,id)=>{
 const title=document.getElementById('guideName');if(!title||!title.parentElement)return;
 const prior=document.getElementById('bsv86-task-link');if(prior)prior.remove();
 if(!validId(id))return;
 const b=button('查看最新原始 / 预调做法',()=>open(store,id));b.id='bsv86-task-link';title.parentElement.append(b)
}};
})();

// Payment extension. Payment codes are sent once and never put into action caches.
async function sqbCall(op,body={}){
 const r=await fetch('/api/sqb/'+op,{method:'POST',credentials:'same-origin',
   headers:{'Content-Type':'application/json','X-BSV-CSRF':data?.csrf||''},
   body:JSON.stringify(body),signal:AbortSignal.timeout(45000)});
 const j=await r.json();if(!r.ok)throw Error(j.error||'支付请求失败');return j;
}
function sqbRegister(v){
 const due=v.total_cents-v.registered;
 if(data.sqb_order?.[0]==='CASH'){
   dialog({title:'现金收款',body:'应收 '+yuan(due)+'，请确认现金已收到。',confirmText:'确认收现',
    onConfirm:async()=>{await send('/api/checkouts/register',{visit_id:v.id,payment_method:'CASH',amount_cents:due});await refresh();}});
   return;
 }
 async function recover(){
   const p=await sqbCall('pending',{visit_id:v.id});
   if(p.transactions.length){showQuery(p.transactions[0].id);return true;}return false;
 }
 function showQuery(id){
  dialog({title:'支付结果待确认',body:'请勿再次收款。查询原交易后再继续。',confirmText:'查询原单',
    onConfirm:async()=>{const r=await sqbCall('query',{id});await refresh();
      if(r.state!=='PAID'&&r.state!=='CLOSED'){setTimeout(()=>showQuery(id),0);}else flash(r.state==='PAID'?'收款已确认':'原交易已关闭');}});
 }
 // Recover before accepting another payment code.
 recover().then(found=>{
  if(found)return;
  dialog({title:'收钱吧扫码收款',body:'<h2>'+yuan(due)+'</h2><label>扫描顾客付款码<input id="sqbCode" autocomplete="off" inputmode="numeric" placeholder="扫描付款码"></label>',
   confirmText:'发起收款',onConfirm:async()=>{
    const code=$('sqbCode').value.trim();$('sqbCode').value='';
    if(!/^\d{8,40}$/.test(code))throw Error('付款码格式无效');
    const id=crypto.randomUUID();
    try{
      const r=await sqbCall('start',{request_id:id,visit_id:v.id,amount_cents:due,payment_code:code});
      await refresh();if(r.state==='PAID')flash('收款已确认');else setTimeout(()=>showQuery(id),0);
    }catch(e){setTimeout(()=>showQuery(id),0);throw Error('结果待核实，请查询原单，勿重复收款');}
   }});
 }).catch(e=>flash(e.message,true));
}
function sqbSettings(){
 sqbCall('routes').then(r=>dialog({title:'本店首选收款顺序',body:
  '<label>首选<select id="sqbRoute"><option value="SQB">收钱吧</option><option value="CASH">现金</option></select></label><p>其余方式作为备用，切换前须确认原交易状态。</p>',
  confirmText:'保存',onConfirm:async()=>{const first=$('sqbRoute').value;await sqbCall('set-routes',{order:first==='SQB'?['SQB','CASH']:['CASH','SQB']});await refresh();}}))
 .catch(e=>flash(e.message,true));
}
function sqbSettingsButton(){
 let b=document.getElementById('sqbSettingsButton');
 if(!data?.supervise){b?.remove();return;}
 if(!b){b=document.createElement('button');b.id='sqbSettingsButton';b.textContent='收款设置';
  b.style.cssText='position:fixed;bottom:12px;right:12px;z-index:5';
  b.onclick=()=>sqbSettings();document.body.appendChild(b);}
}

