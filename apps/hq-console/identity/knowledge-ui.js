"use strict";
(()=>{
const app=document.getElementById("knowledgeApp");if(!app)return;
const el=(tag,content,cls)=>{const x=document.createElement(tag);if(content!==undefined)x.textContent=content;if(cls)x.className=cls;return x;};
const btn=(label,action,cls="secondary")=>{const b=el("button",label,cls);b.type="button";b.onclick=action;return b;};
const heading=(label)=>el("h2",label);
let stores=[],scope=null,query="",kind="ALL",offset=0,seq=0,searchTimer=null,composing=false,lastDetail=null,lastMethod="standard",trail=[],premixTimer=null;
const endpoint="/api/v1/knowledge";
async function request(path,params={}){let response;try{response=await fetch(endpoint+path+"?"+new URLSearchParams(params),{credentials:"same-origin",cache:"no-store",headers:{Accept:"application/json"}});}catch{throw Object.assign(Error("网络连接中断。"),{status:0});}let body;try{body=await response.json();}catch{throw Object.assign(Error("暂时无法读取资料。"),{status:response.status});}if(!response.ok)throw Object.assign(Error(body.detail?.message||body.error?.message||"暂时无法读取资料。"),{status:response.status});return body;}
function stopPremixCheck(){clearTimeout(premixTimer);premixTimer=null;}
function sameScope(a,b){return a&&b&&a.store_id===b.store_id&&a.legal_entity_id===b.legal_entity_id;}
function scopeArgs(extra={}){return {legal_entity_id:scope.legal_entity_id,store_id:scope.store_id,...extra};}
const title=el("h1","产品与配方"),context=el("section",undefined,"knowledge-context"),status=el("section",undefined,"knowledge-status"),listView=el("section",undefined,"knowledge-list"),detailView=el("section",undefined,"knowledge-detail");
status.setAttribute("role","status");status.setAttribute("aria-live","polite");status.hidden=true;detailView.hidden=true;
app.replaceChildren(title,context,status,listView,detailView);
function notice(message,action=null){status.replaceChildren(el("p",message));if(action)status.append(btn(action[0],action[1]));status.hidden=false;}
function clearNotice(){status.hidden=true;status.replaceChildren();}
function error(err,retry){stopPremixCheck();detailView.replaceChildren();detailView.hidden=true;if(err.status===401||err.status===403){listView.replaceChildren();listView.hidden=true;context.replaceChildren();stores=[];scope=null;lastDetail=null;notice(err.status===401?"登录已过期，请重新登录后查看资料。":"当前门店无制作资料权限，请联系总部核对授权。",["重新核对权限",loadContext]);if(err.status===401){const a=el("a","前往个人中心登录","action-link");a.href="/staff";status.append(a);}return;}
 notice(err.message,["重新读取",retry]);}
function renderContext(){
 context.replaceChildren();const label=el("label","当前门店");const select=el("select");select.id="knowledgeStore";label.htmlFor=select.id;
 for(const [i,s] of stores.entries()){const o=el("option",s.name);o.value=String(i);select.append(o);}const placeholder=el("option","请选择你现在工作的门店");placeholder.value="";placeholder.disabled=true;select.prepend(placeholder);select.value=scope?String(stores.indexOf(scope)):"";
 if(stores.length===1&&scope){context.append(el("p","当前门店："+scope.name,"knowledge-store"));}else{label.append(select);context.append(label);select.onchange=()=>{if(select.value==="")return;clearTimeout(searchTimer);stopPremixCheck();scope=stores[Number(select.value)];lastDetail=null;trail=[];offset=0;detailView.replaceChildren();detailView.hidden=true;buildList();search();};}
}
let searchInput,results,previous,next,summary;
function buildList(){
 listView.hidden=false;detailView.hidden=true;detailView.replaceChildren();listView.replaceChildren();const label=el("label","搜索产品或套餐");searchInput=el("input");searchInput.type="search";searchInput.id="knowledgeSearch";searchInput.placeholder="输入中文名或英文名";searchInput.maxLength=100;searchInput.value=query;label.htmlFor=searchInput.id;label.append(searchInput);
 const searchBar=el("div",undefined,"knowledge-search");searchBar.append(label,btn("搜索",()=>{query=searchInput.value;offset=0;search();}));
 searchInput.addEventListener("compositionstart",()=>{composing=true;clearTimeout(searchTimer);});searchInput.addEventListener("compositionend",()=>{composing=false;queueSearch();});
 searchInput.oninput=()=>{if(!composing)queueSearch();};searchInput.onkeydown=e=>{if(e.key==="Enter"&&!composing){e.preventDefault();clearTimeout(searchTimer);query=searchInput.value;offset=0;search();}};
 const tabs=el("div",undefined,"knowledge-tabs");for(const [k,label] of [["ALL","全部"],["C","鸡尾酒及成品"],["K","套餐"],["P","预调"]]){const b=btn(label,()=>{kind=k;offset=0;for(const other of tabs.children)other.setAttribute("aria-pressed",String(other.dataset.kind===k));search();});b.dataset.kind=k;b.setAttribute("aria-pressed",String(k===kind));tabs.append(b);}
 summary=el("p","正在查询…","small");summary.setAttribute("aria-live","polite");results=el("div",undefined,"knowledge-results");
 const pager=el("div",undefined,"knowledge-pager");previous=btn("上一页",()=>{offset=Math.max(0,offset-50);search();});next=btn("下一页",()=>{offset+=50;search();});previous.disabled=next.disabled=true;pager.append(previous,next);
 listView.append(searchBar,tabs,summary,results,pager);
}
function queueSearch(){clearTimeout(searchTimer);searchTimer=setTimeout(()=>{query=searchInput.value;offset=0;search();},220);}
async function search(){if(!scope)return;const n=++seq;clearNotice();results.replaceChildren();summary.textContent="正在读取…";previous.disabled=next.disabled=true;
 try{const data=await request("/search",scopeArgs({q:query,kind,offset}));if(n!==seq)return;summary.textContent=data.total?"已找到 "+data.total+" 项":"暂无匹配的已确认资料";for(const item of data.items){const b=btn(item.name,()=>openDetail(item.product_id));b.className="knowledge-result";if(item.english_name||item.category)b.append(el("small",[item.english_name,item.category].filter(Boolean).join(" · ")));results.append(b);}if(!data.items.length){results.append(el("p","试试更短的名称，或切换分类。"));results.append(btn("清除搜索条件",()=>{query="";kind="ALL";offset=0;buildList();search();}));}previous.disabled=offset===0;next.disabled=offset+50>=data.total;
 }catch(e){if(n===seq){summary.textContent="尚未完成查询";error(e,search);}}}
async function openDetail(id,method="standard",retainScroll=false){clearTimeout(searchTimer);stopPremixCheck();const oldScroll=window.scrollY,n=++seq;lastDetail=id;lastMethod=method;listView.hidden=true;detailView.hidden=false;detailView.replaceChildren(btn(trail.length?"返回上一级套餐":"返回搜索结果",back),el("p","正在读取已批准制作资料…"));clearNotice();
 try{const data=await request("/detail",scopeArgs({product_id:id}));if(n!==seq)return;if(!data.alternative_enabled)lastMethod="standard";renderDetail(data,retainScroll?oldScroll:null);}catch(e){if(n!==seq)return;error(e,()=>openDetail(id,method));if(scope){detailView.hidden=false;detailView.append(btn(trail.length?"返回上一级套餐":"返回搜索结果",back));}}}
function back(){stopPremixCheck();seq++;if(trail.length){openDetail(trail.pop());return;}lastDetail=null;clearNotice();buildList();search();searchInput.focus();}
function renderDetail(data,restoreScroll=null){detailView.hidden=false;listView.hidden=true;detailView.replaceChildren(btn(trail.length?"返回上一级套餐":"返回搜索结果",back),el("h2",data.name,"knowledge-name"));if(data.english_name)detailView.append(el("p",data.english_name,"small"));if(data.allergens)detailView.append(el("p","过敏原："+data.allergens,"knowledge-alert"));
 if(data.has_photo){const img=el("img");img.alt=data.name+"出品图";img.loading="lazy";img.className="knowledge-photo";img.src=endpoint+"/photo?"+new URLSearchParams(scopeArgs({product_id:data.product_id}));img.onerror=()=>img.replaceWith(el("p","出品图暂不可读取，请以文字标准为准。","small"));detailView.append(img);}
 if(data.slots?.length){const block=el("section",undefined,"knowledge-block");block.append(heading("套餐组成"));for(const slot of data.slots){block.append(el("h3",slot.name+(slot.quantity?" · "+slot.quantity:"")));if(slot.selection_rule)block.append(el("p",slot.selection_rule));if(slot.fulfillment_constraint)block.append(el("p",slot.fulfillment_constraint,"small"));for(const choice of slot.choices){if(choice.product_id.startsWith("C"))block.append(btn(choice.name,()=>{trail.push(data.product_id);openDetail(choice.product_id);}));else block.append(el("p",choice.name));}}detailView.append(block);}
 if(data.product_id.startsWith("K")&&data.slots?.length){if(data.methods.standard.notes)detailView.append(el("p",data.methods.standard.notes,"knowledge-alert"));detailView.append(btn("核对最新套餐组成",()=>openDetail(data.product_id)));detailView.querySelector("h2").tabIndex=-1;detailView.querySelector("h2").focus({preventScroll:true});window.scrollTo(0,restoreScroll??0);return;}
 const methodTabs=el("div",undefined,"knowledge-tabs");const methodArea=el("div");detailView.append(methodTabs,methodArea);
 const choices=[["standard","标准做法"]];if(data.alternative_enabled)choices.push(["premix","替代做法"]);
 for(const [key,label] of choices){const b=btn(label,()=>{stopPremixCheck();if(key==="premix"){openDetail(data.product_id,"premix",true);return;}lastMethod=key;drawMethod();});b.dataset.method=key;methodTabs.append(b);}
 function drawMethod(){for(const b of methodTabs.children)b.setAttribute("aria-pressed",String(b.dataset.method===lastMethod));methodArea.replaceChildren();const method=data.methods[lastMethod];if(lastMethod==="premix"&&(data.premix_status!=="READY"||!method)){methodArea.append(el("p","本店暂未开放替代做法。请按标准做法制作。","knowledge-alert"),btn("返回标准做法",()=>{lastMethod="standard";drawMethod();}));return;}
 if(!method){methodArea.append(el("p","本商品暂无可使用的制作标准。"));return;}
 const material=el("section",undefined,"knowledge-block");material.append(heading("准备物料与器具"));if(method.glassware)material.append(el("p","杯具："+method.glassware));
 for(const x of method.inputs){const row=el("div",undefined,"knowledge-ingredient");row.append(el("strong",x.name),el("span",[x.quantity,x.unit].filter(Boolean).join(" ")||"按确认标准"));if(x.note)row.append(el("small",x.note));material.append(row);}if(!method.inputs.length)material.append(el("p","暂无结构化物料清单，请先核对制作步骤。","small"));
 const loc=el("div",undefined,"knowledge-locations");loc.hidden=true;const toggle=btn("点击查看详细位置",()=>{loc.hidden=!loc.hidden;toggle.setAttribute("aria-expanded",String(!loc.hidden));toggle.textContent=loc.hidden?"点击查看详细位置":"收起详细位置";});toggle.setAttribute("aria-expanded","false");material.append(toggle,loc);
 for(const x of method.inputs){const row=el("div",undefined,"knowledge-location");row.append(el("strong",x.name));const l=x.location;row.append(el("p",l?[l.area,l.station,l.cabinet,l.level,l.drawer,l.direction,l.note].filter(Boolean).join(" · ")||"本店暂无数据":"本店暂无数据"));loc.append(row);}if(!method.inputs.length)loc.append(el("p","本店暂无可定位物料。"));
 const steps=el("section",undefined,"knowledge-block");steps.append(heading("按顺序制作"));const ol=el("ol",undefined,"knowledge-steps");for(const [i,step] of method.steps.entries()){const li=el("li",step);const seconds=method.step_metadata?.[i]?.duration_sec;if(seconds!==null&&seconds!==undefined)li.append(el("p","标准时长："+seconds+" 秒","small"));ol.append(li);}if(method.steps.length)steps.append(ol);else steps.append(el("p","暂无已确认步骤，请联系负责人，不要凭猜测制作。","knowledge-alert"));if(method.notes)steps.append(el("p",method.notes,"knowledge-alert"));methodArea.append(material,steps);}
 drawMethod();if(lastMethod==="premix"&&data.premix_status==="READY"){premixTimer=setTimeout(()=>{if(lastDetail===data.product_id&&lastMethod==="premix"&&!document.hidden)openDetail(data.product_id,"premix",true);},60000);}
 const meta=el("details");meta.append(el("summary","制作资料版本"),el("p","版本："+data.recipe_revision_id));detailView.append(meta);detailView.append(btn("核对最新制作资料",()=>openDetail(data.product_id)));detailView.querySelector("h2").tabIndex=-1;detailView.querySelector("h2").focus({preventScroll:true});window.scrollTo(0,restoreScroll??0);
}
async function loadContext(restore=false){const prior=restore?scope:null,id=restore?lastDetail:null,method=lastMethod,priorTrail=restore?[...trail]:[];const n=++seq;clearTimeout(searchTimer);stopPremixCheck();scope=null;stores=[];trail=[];context.replaceChildren();detailView.replaceChildren();detailView.hidden=true;listView.replaceChildren();listView.hidden=true;notice("正在核对账号和门店…");try{const data=await request("/context");if(n!==seq)return;stores=data.stores;if(!stores.length)throw Object.assign(Error("没有已授权门店。"),{status:403});scope=stores.find(x=>sameScope(x,prior))||(!prior&&stores.length===1?stores[0]:null);offset=0;renderContext();if(!scope){notice("先选择你现在工作的门店，避免查到其他店的物料位置。");return;}if(id&&sameScope(scope,prior)){trail=priorTrail;openDetail(id,method,true);}else{lastDetail=null;buildList();search();}}catch(e){if(n===seq)error(e,loadContext);}}
let suspended=false;
document.addEventListener("visibilitychange",()=>{if(document.hidden){stopPremixCheck();seq++;suspended=true;detailView.replaceChildren();detailView.hidden=true;listView.replaceChildren();listView.hidden=true;return;}if(suspended){suspended=false;loadContext(true);}});
window.addEventListener("pageshow",e=>{if(e.persisted&&!suspended)loadContext(true);});
window.addEventListener("offline",()=>{if(lastDetail&&lastMethod==="premix"){stopPremixCheck();seq++;detailView.replaceChildren();detailView.hidden=true;notice("网络断开，无法核验替代做法的实时效期。",["重新核验",()=>loadContext(true)]);}});
loadContext();
})();
