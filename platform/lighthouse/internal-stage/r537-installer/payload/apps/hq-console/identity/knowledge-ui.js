"use strict";
(()=>{
const app=document.getElementById("knowledgeApp");if(!app)return;
const el=(tag,content,cls)=>{const x=document.createElement(tag);if(content!==undefined)x.textContent=content;if(cls)x.className=cls;return x;};
const btn=(label,action,cls="secondary")=>{const b=el("button",label,cls);b.type="button";b.onclick=action;return b;};
const heading=(label)=>el("h2",label);
let stores=[],scope=null,query="",kind="ALL",offset=0,seq=0,searchTimer=null,composing=false,lastDetail=null,lastMethod="standard",trail=[],premixTimer=null;
const endpoint="/api/v1/knowledge";
const foot=el("nav",undefined,"r5-pair");
for(const [label,url] of [["返回工作台","/#business"],["鸡尾酒菜单","/cocktail/"]]){
 const link=el("a",label,"action-link");link.href=url;foot.append(link);
}
app.after(foot);
// Legacy product links carry a requested product, never an authorization or a silent store default.
const initialLink=new URLSearchParams(location.search),linkedId=initialLink.get("id")||"",linkedStore=initialLink.get("store")||"";
let pendingLink=/^[CPK]\d{6}$/.test(linkedId)?linkedId:null;
function staffPrice(x){if(x.price_state==="PUBLIC_REFERENCE"&&Number.isSafeInteger(x.reference_price_cents))return "酒单展示价 ¥"+(x.reference_price_cents/100).toFixed(2);if(x.price_state==="INTERNAL")return "内部预调 · 非零售";if(x.price_state==="NO_PRICE")return "酒单未登记有效售价";if(x.price_state==="NOT_ON_MENU")return "当前顾客酒单未展示";return "展示价暂不可读取";}
const quantityText=x=>x.quantity===null||x.quantity===undefined||String(x.quantity).trim()===""?"用量待确认":[x.quantity,x.unit].filter(v=>v!==null&&v!==undefined&&String(v).trim()!=="").join(" ");
function scopeBanner(label,help){const b=el("div",undefined,"knowledge-scope-banner");b.append(el("strong",label),el("small",help));return b;}
async function request(path,params={}){let response;try{response=await fetch(endpoint+path+"?"+new URLSearchParams(params),{credentials:"same-origin",cache:"no-store",headers:{Accept:"application/json"}});}catch{throw Object.assign(Error("网络连接中断。"),{status:0});}let body;try{body=await response.json();}catch{throw Object.assign(Error("暂时无法读取资料。"),{status:response.status});}if(!response.ok)throw Object.assign(Error(body.detail?.message||body.error?.message||"暂时无法读取资料。"),{status:response.status});return body;}
function stopPremixCheck(){clearTimeout(premixTimer);premixTimer=null;}
function sameScope(a,b){return a&&b&&a.store_id===b.store_id&&a.legal_entity_id===b.legal_entity_id;}
function scopeArgs(extra={}){return {legal_entity_id:scope.legal_entity_id,store_id:scope.store_id,...extra};}
const title=el("h1","产品与配方"),context=el("section",undefined,"knowledge-context"),status=el("section",undefined,"knowledge-status"),listView=el("section",undefined,"knowledge-list"),detailView=el("section",undefined,"knowledge-detail");
status.setAttribute("role","status");status.setAttribute("aria-live","polite");status.hidden=true;detailView.hidden=true;
const intro=el("div",undefined,"knowledge-guide");intro.append(el("strong","找产品，按标准制作"),el("small","先确认所在门店，再搜索产品。不要根据其他门店的位置或未核验的预调制作。"));
const currentStore=el("div",undefined,"knowledge-current-store");currentStore.hidden=true;currentStore.setAttribute("aria-live","polite");
app.replaceChildren(title,intro,currentStore,context,status,listView,detailView);
function syncStoreBanner(){currentStore.hidden=!scope;currentStore.replaceChildren();if(scope){currentStore.append(scopeBanner("当前门店："+scope.name,"你正在查看"+scope.name+"的资料。若你实际在其他门店工作，请先切换；本店位置和预调状态不可用于其他店。"));if(stores.length>1)currentStore.append(btn("切换门店",()=>{context.scrollIntoView({block:"center"});context.querySelector("select")?.focus();}));}}
function notice(message,action=null){status.replaceChildren(el("p",message));if(action)status.append(btn(action[0],action[1]));status.hidden=false;}
function clearNotice(){status.hidden=true;status.replaceChildren();}
function error(err,retry){stopPremixCheck();detailView.replaceChildren();detailView.hidden=true;if(err.status===401||err.status===403){listView.replaceChildren();listView.hidden=true;context.replaceChildren();stores=[];scope=null;syncStoreBanner();lastDetail=null;notice(err.status===401?"登录已过期，请重新登录后查看资料。":"当前门店无制作资料权限，请联系总部核对授权。",["重新核对权限",loadContext]);if(err.status===401){const a=el("a","前往个人中心登录","action-link");a.href="/staff";status.append(a);}return;}
 notice(err.message,["重新读取",retry]);}
function selectStore(next){
 if(!next||sameScope(next,scope))return;
 const id=lastDetail||pendingLink;
 clearTimeout(searchTimer);stopPremixCheck();seq++;scope=next;pendingLink=null;trail=[];offset=0;lastMethod="standard";
 detailView.replaceChildren();detailView.hidden=true;listView.replaceChildren();listView.hidden=true;
 renderContext();clearNotice();if(id)openDetail(id);else{buildList();search();}
}
function renderContext(){
 context.replaceChildren();syncStoreBanner();
 if(stores.length===1&&scope){context.append(el("p","你已获授权查看本店资料。","knowledge-help"));return;}
 const label=el("label","选择你现在工作的门店"),select=el("select");select.id="knowledgeStore";label.htmlFor=select.id;
 const placeholder=el("option","请选择实际工作门店");placeholder.value="";placeholder.disabled=true;select.append(placeholder);
 for(const [i,s] of stores.entries()){const o=el("option",s.name);o.value=String(i);select.append(o);}
 select.value=scope?String(stores.indexOf(scope)):"";select.onchange=()=>{if(select.value!=="")selectStore(stores[Number(select.value)]);};
 const hint=el("small","点击哪家店，就查看哪家店的制作和物料位置。切换后会重新读取资料，并回到标准做法。请选择你今天实际工作的门店。","knowledge-help");hint.id="knowledgeStoreHelp";select.setAttribute("aria-describedby",hint.id);
 // Keep a native select for keyboard/screen-reader use; large explicit buttons for busy touch users.
 const choices=el("div",undefined,"knowledge-store-choices");choices.setAttribute("role","group");choices.setAttribute("aria-label","快速选择工作门店");
 for(const s of stores){const b=btn(s.name,()=>selectStore(s));b.setAttribute("aria-pressed",String(Boolean(sameScope(s,scope))));choices.append(b);}
 context.append(label,hint,choices,select);
 if(!scope&&pendingLink&&linkedStore){const matches=stores.filter(s=>s.store_id===linkedStore);if(matches.length===1)context.append(el("p","原链接指向："+matches[0].name+"。请确认今天实际工作的门店。","knowledge-help"));}
}
let searchInput,results,previous,next,summary;
function buildList(){
 listView.hidden=false;detailView.hidden=true;detailView.replaceChildren();listView.replaceChildren();const label=el("label","搜索产品或套餐");searchInput=el("input");searchInput.type="search";searchInput.id="knowledgeSearch";searchInput.placeholder="输入中文名、英文名或产品编号";searchInput.maxLength=100;searchInput.value=query;label.htmlFor=searchInput.id;label.append(searchInput);
 const searchBar=el("div",undefined,"knowledge-search");searchBar.append(label,btn("搜索",()=>{clearTimeout(searchTimer);query=searchInput.value;offset=0;search();}));const searchHelp=el("small","可输入中文、拼音、首字母或商品编号；找不到时选择“全部”或换一个关键词。","knowledge-help");searchHelp.id="knowledgeSearchHelp";searchInput.setAttribute("aria-describedby",searchHelp.id);
 searchInput.addEventListener("compositionstart",()=>{composing=true;clearTimeout(searchTimer);});searchInput.addEventListener("compositionend",()=>{composing=false;queueSearch();});
 searchInput.oninput=()=>{if(!composing)queueSearch();};searchInput.onkeydown=e=>{if(e.key==="Enter"&&!composing){e.preventDefault();clearTimeout(searchTimer);query=searchInput.value;offset=0;search();}};
 const tabs=el("div",undefined,"knowledge-tabs");for(const [k,label] of [["ALL","全部"],["C","鸡尾酒及成品"],["K","套餐"],["P","预调"]]){const b=btn(label,()=>{if(kind!==k){query="";searchInput.value="";}kind=k;offset=0;for(const other of tabs.children)other.setAttribute("aria-pressed",String(other.dataset.kind===k));search();});b.dataset.kind=k;b.setAttribute("aria-pressed",String(k===kind));tabs.append(b);}
 summary=el("p","正在查询…","small");summary.setAttribute("aria-live","polite");results=el("div",undefined,"knowledge-results");
 const pager=el("div",undefined,"knowledge-pager");previous=btn("上一页",()=>{offset=Math.max(0,offset-50);search();});next=btn("下一页",()=>{offset+=50;search();});previous.disabled=next.disabled=true;pager.append(previous,next);
 listView.append(searchBar,searchHelp,tabs,summary,results,pager);
}
function queueSearch(){clearTimeout(searchTimer);searchTimer=setTimeout(()=>{query=searchInput.value;offset=0;search();},220);}
async function search(){if(!scope)return;const n=++seq;clearNotice();results.replaceChildren();summary.textContent="正在读取…";previous.disabled=next.disabled=true;
 try{const data=await request("/search",scopeArgs({q:query,kind,offset}));if(n!==seq)return;const _refN=data.items.filter(x=>x.state==="REFERENCE").length;summary.textContent=data.total?"已找到 "+data.total+" 项"+(_refN?"（本页 "+_refN+" 项为历史营业参考，未核准）":""):"暂无匹配的资料";for(const item of data.items){const b=btn(item.name,()=>openDetail(item.product_id));b.className="knowledge-result";if(item.english_name||item.category)b.append(el("small",[item.english_name,item.category].filter(Boolean).join(" · ")));b.append(el("small",staffPrice(item),"knowledge-help"));if(item.state==="REFERENCE")b.append(el("small","参考 · 未核准","knowledge-reference-badge"));results.append(b);}if(!data.items.length){results.append(el("p","试试更短的名称，或切换分类。"));results.append(btn("清除搜索条件",()=>{query="";kind="ALL";offset=0;buildList();search();}));}previous.disabled=offset===0;next.disabled=offset+50>=data.total;
 }catch(e){if(n===seq){summary.textContent="尚未完成查询";error(e,search);}}}
async function openDetail(id,method="standard",retainScroll=false){clearTimeout(searchTimer);stopPremixCheck();if(!scope)return;const oldScroll=window.scrollY,n=++seq;lastDetail=id;lastMethod=method;listView.hidden=true;detailView.hidden=false;detailView.replaceChildren(btn(trail.length?"返回上一产品":"返回搜索结果",back),el("p","正在读取商品资料…"));clearNotice();
 try{const requestedScope=scope;const data=await request("/detail",scopeArgs({product_id:id}));if(n!==seq||!sameScope(scope,requestedScope))return;if(!data.alternative_enabled)lastMethod="standard";renderDetail(data,retainScroll?oldScroll:null);}catch(e){if(n!==seq)return;error(e,()=>openDetail(id,method));if(scope){detailView.hidden=false;detailView.append(btn(trail.length?"返回上一产品":"返回搜索结果",back));}}}
function back(){stopPremixCheck();seq++;if(trail.length){openDetail(trail.pop());return;}lastDetail=null;clearNotice();buildList();search();searchInput.focus();}
function renderDetail(data,restoreScroll=null){detailView.hidden=false;listView.hidden=true;detailView.replaceChildren(btn(trail.length?"返回上一产品":"返回搜索结果",back),el("h2",data.name,"knowledge-name"));if(data.state==="REFERENCE")detailView.append(el("p","历史营业参考 · 尚未核准：以下内容来自原营业资料，未完成结构化核验，不得作为正式核准标准；若与现场冲突或缺少物料，请立即联系负责人核对。","knowledge-alert"));if(data.english_name)detailView.append(el("p",data.english_name,"small"));if(data.allergens)detailView.append(el("p","过敏原："+data.allergens,"knowledge-alert"));detailView.append(scopeBanner(staffPrice(data),data.product_id.startsWith("P")?"内部备料信息，不作为顾客成交价。":"当前公开酒单展示金额，不代表本店POS核准成交价；以实际结算系统为准。"));
 const pair=el("section",undefined,"r5-pair");
 for(const [k,label] of [["recipe","配方图"],["product","成品图"]]){
   const slot=el("section",undefined,"knowledge-block");slot.append(el("strong",label));pair.append(slot);
   const ref=data.media?.[k];
   if(!ref?.approved||!ref.url?.startsWith(endpoint+"/photo?")){slot.append(el("p","暂无核准图片"));continue;}
   const im=el("img");im.className="knowledge-photo";im.src=ref.url;im.alt=label;im.onerror=()=>im.replaceWith(el("p","图片暂不可用"));
   const zoom=btn("",()=>{const d=el("dialog"),big=im.cloneNode();big.removeAttribute("class");big.width=Math.max(140,Math.floor(innerWidth*.76));d.append(big,btn("关闭",()=>d.close()));d.onclick=e=>{if(e.target===d)d.close()};d.onclose=()=>d.remove();detailView.append(d);d.showModal();});zoom.append(im);slot.append(zoom);
 }
 detailView.append(pair);
 if(data.media?.product?.approved){}else if(data.approved===true&&data.has_photo){const img=el("img");img.alt=data.name+"出品图";img.loading="lazy";img.className="knowledge-photo";img.src=endpoint+"/photo?"+new URLSearchParams(scopeArgs({product_id:data.product_id}));img.onerror=()=>img.replaceWith(el("p","出品图暂不可读取，请以文字标准为准。","small"));detailView.append(img);}else if(typeof data.public_photo_reference==="string"&&data.public_photo_reference.startsWith("https://bsvm.cn/cocktail/")&&/^https:\/\/bsvm\.cn\/cocktail\/(?:assets|images)\//.test(data.public_photo_reference)){const photo=el("section",undefined,"knowledge-block"),img=el("img");photo.append(el("strong","顾客酒单现有参考图（非核准制作标准）"));img.alt=data.name+" · 酒单参考图";img.loading="lazy";img.referrerPolicy="no-referrer";img.className="knowledge-photo";img.onerror=()=>img.replaceWith(el("p","现有公开图片无法读取；请联系总部补齐。","knowledge-help"));img.src=data.public_photo_reference;photo.append(img);detailView.append(photo);}else detailView.append(el("p","暂无已核准或可关联的公开出品图。","knowledge-help"));
 if(data.slots?.length){const block=el("section",undefined,"knowledge-block");block.append(heading("套餐组成"),scopeBanner("适用门店："+scope.name,"按本店正式套餐规则交付；不要自行改变包含内容。"));for(const slot of data.slots){block.append(el("h3",slot.name+(slot.quantity?" · "+slot.quantity:"")));if(slot.selection_rule)block.append(el("p",slot.selection_rule));if(slot.fulfillment_constraint)block.append(el("p",slot.fulfillment_constraint,"small"));for(const choice of slot.choices){if(choice.product_id.startsWith("C"))block.append(btn(choice.name,()=>{trail.push(data.product_id);openDetail(choice.product_id);}));else block.append(el("p",choice.name));}}detailView.append(block);}
 if(data.product_id.startsWith("K")&&data.state==="REFERENCE"){const b=el("section",undefined,"knowledge-block");b.append(heading("套餐内容 · 原营业参考"),el("p","实际权益、数量及交付规则尚未核准，不得自行承诺。","knowledge-alert"));const m=data.methods.standard;if(m.notes)for(const line of m.notes.split("\n"))if(line)b.append(el("p",line));for(const line of m.steps||[])b.append(el("p",line));for(const link of data.reference_related_products||[]){b.append(btn("查看关联成品 · "+link.name,()=>{trail.push(data.product_id);openDetail(link.product_id);}));}if(!m.notes&&!m.steps?.length)b.append(el("p","尚未登记套餐内容，请联系负责人。"));detailView.append(b,btn("核对最新套餐资料",()=>openDetail(data.product_id)));window.scrollTo(0,restoreScroll??0);return;}
 if(data.product_id.startsWith("K")&&data.slots?.length){if(data.methods.standard.notes)detailView.append(el("p",data.methods.standard.notes,"knowledge-alert"));detailView.append(btn("核对最新套餐组成",()=>openDetail(data.product_id)));detailView.querySelector("h2").tabIndex=-1;detailView.querySelector("h2").focus({preventScroll:true});window.scrollTo(0,restoreScroll??0);return;}
 const methodTabs=el("div",undefined,"knowledge-tabs");const methodArea=el("div");const methodHelp=el("small","默认使用标准做法；只有本店实时核验通过时才使用替代做法。","knowledge-help");detailView.append(methodTabs,methodHelp,methodArea);
 const choices=[["standard","标准做法"]];if(data.alternative_enabled)choices.push(["premix","替代做法"]);
 for(const [key,label] of choices){const b=btn(label,()=>{stopPremixCheck();if(key==="premix"){openDetail(data.product_id,"premix",true);return;}lastMethod=key;drawMethod();});b.dataset.method=key;methodTabs.append(b);}if(!data.alternative_enabled){const b=btn("替代做法（未开放）",()=>{});b.disabled=true;methodTabs.append(b);methodHelp.textContent="本店尚无通过核验的替代做法；如需使用预调，请由负责人维护并核验实际批次。";}
 function drawMethod(){for(const b of methodTabs.children)b.setAttribute("aria-pressed",String(b.dataset.method===lastMethod));methodArea.replaceChildren();const method=data.methods[lastMethod];if(lastMethod==="premix"&&(data.premix_status!=="READY"||!method)){methodArea.append(el("p","本店暂未开放替代做法。请按标准做法制作。","knowledge-alert"),btn("返回标准做法",()=>{lastMethod="standard";drawMethod();}));return;}
 if(!method){methodArea.append(el("p","本商品暂无可使用的制作标准。"));return;}
 const material=el("section",undefined,"knowledge-block");material.append(heading(data.state==="REFERENCE"?"1. 原配方物料与器具（参考）":"1. 准备物料与器具"),scopeBanner("物料位置 · "+scope.name,"只显示已确认的本店位置；未登记时询问当班负责人。"));if(method.glassware)material.append(el("p","杯具："+method.glassware));
 for(const x of method.inputs){const row=el("div",undefined,"knowledge-ingredient");row.append(el("strong",x.name),el("span",quantityText(x)||"用量待确认"));if(x.note)row.append(el("small",x.note));if(x.item_type==="semifinished"&&/^P\d{6}$/.test(x.item_id)){row.append(btn("查看预调资料",()=>{trail.push(data.product_id);openDetail(x.item_id);}));}const l=x.location;row.append(el("small","位置："+(l?[l.area,l.station,l.cabinet,l.level,l.drawer,l.direction,l.note].filter(Boolean).join(" · ")||"本店暂无数据":"本店暂无数据")));material.append(row);}if(!method.inputs.length){if(data.state==="REFERENCE"&&data.reference_recipe_text){material.append(el("strong","原配方文字（待核准）"));const ref=el("p",data.reference_recipe_text);ref.style.whiteSpace="pre-wrap";material.append(ref);}material.append(el("p","未登记结构化物料及本店位置；请核对负责人，不能据此推断位置。","small"));}
 const steps=el("section",undefined,"knowledge-block");steps.append(heading(data.state==="REFERENCE"?"2. 原制作说明（参考）":"2. 按顺序制作"),scopeBanner(scope.name+" · "+(lastMethod==="premix"?"替代做法":"标准做法"),data.state==="REFERENCE"?"原营业资料未核准；缺少步骤或用量时请核对负责人。":"按正式步骤执行；缺少步骤或用量时不要自行猜测。"));const ol=el("ol",undefined,"knowledge-steps");for(const [i,step] of method.steps.entries()){const li=el("li",step);const seconds=method.step_metadata?.[i]?.duration_sec;if(seconds!==null&&seconds!==undefined)li.append(el("p","标准时长："+seconds+" 秒","small"));if(data.approved===true&&Number.isInteger(seconds)&&seconds>0){
 const timer=btn("开始计时",()=>{if(timer.disabled)return;timer.disabled=true;const end=Date.now()+seconds*1000;
 const tick=()=>{if(!timer.isConnected)return;const left=Math.max(0,Math.ceil((end-Date.now())/1000));timer.textContent=left?"制作中 · "+left+" 秒":"时间到 · 请核对出品";timer.style.backgroundColor=left?"#156743":"#a32728";timer.style.color="white";if(left)setTimeout(tick,250);else timer.disabled=false;};tick();});timer.style.backgroundColor="#ffdf80";timer.style.color="#302705";li.append(timer);
 }ol.append(li);}if(method.steps.length)steps.append(ol);else steps.append(el("p","暂无已确认步骤，请联系负责人，不要凭猜测制作。","knowledge-alert"));if(method.notes)steps.append(el("p",method.notes,"knowledge-alert"));methodArea.append(material,steps);}
 drawMethod();if(lastMethod==="premix"&&data.premix_status==="READY"){premixTimer=setTimeout(()=>{if(lastDetail===data.product_id&&lastMethod==="premix"&&!document.hidden)openDetail(data.product_id,"premix",true);},60000);}
 const meta=el("details");meta.append(el("summary","制作资料版本"),el("p",data.state==="REFERENCE"?"参考版（未核准）："+data.recipe_revision_id:"版本："+data.recipe_revision_id));detailView.append(meta);detailView.append(btn("核对最新制作资料",()=>openDetail(data.product_id)));detailView.querySelector("h2").tabIndex=-1;detailView.querySelector("h2").focus({preventScroll:true});window.scrollTo(0,restoreScroll??0);
}
async function loadContext(restore=false){const prior=restore?scope:null,id=restore?lastDetail:null,method=lastMethod,priorTrail=restore?[...trail]:[];const n=++seq;clearTimeout(searchTimer);stopPremixCheck();scope=null;stores=[];trail=[];syncStoreBanner();context.replaceChildren();detailView.replaceChildren();detailView.hidden=true;listView.replaceChildren();listView.hidden=true;notice("正在核对账号和门店…");try{const data=await request("/context");if(n!==seq)return;stores=data.stores;if(!stores.length)throw Object.assign(Error("没有已授权门店。"),{status:403});scope=stores.find(x=>sameScope(x,prior))||(!prior&&stores.length===1?stores[0]:null);offset=0;renderContext();if(!scope){if(id)pendingLink=id;lastDetail=null;notice("先选择你现在工作的门店，避免查到其他店的物料位置。");return;}if(id&&sameScope(scope,prior)){trail=priorTrail;openDetail(id,method,true);}else if(pendingLink){const requested=pendingLink;pendingLink=null;openDetail(requested);}else{lastDetail=null;buildList();search();}}catch(e){if(n===seq)error(e,loadContext);}}
let suspended=false;
document.addEventListener("visibilitychange",()=>{if(document.hidden){stopPremixCheck();seq++;suspended=true;detailView.replaceChildren();detailView.hidden=true;listView.replaceChildren();listView.hidden=true;return;}if(suspended){suspended=false;loadContext(true);}});
window.addEventListener("pageshow",e=>{if(e.persisted&&!suspended)loadContext(true);});
window.addEventListener("offline",()=>{stopPremixCheck();clearTimeout(searchTimer);seq++;detailView.replaceChildren();detailView.hidden=true;listView.replaceChildren();listView.hidden=true;notice("网络断开，暂不能核对正式资料。请联系当班负责人，不要凭旧页面制作。",["重新核验",()=>loadContext(true)]);});
window.addEventListener("online",()=>{if(!document.hidden)loadContext(true);});
loadContext();
})();
