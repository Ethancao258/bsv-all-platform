"use strict";
const $=id=>document.getElementById(id);
const labels={C:"现场成品",K:"套餐组合",P:"预调半成品",M:"采购纯饮",R:"配方耗用",Q:"门店报价",T:"门店注册"};
const statusLabels={PENDING_REVIEW:"待另一位管理员审核",REVIEWED_NOT_PUBLISHED:"已审核 · 未发布",VERIFIED_PACKAGE_NOT_PUBLISHED:"候选规范包已校验 · 未发布",RELEASE_REQUESTED:"待受控签名执行",RAW_REVISION_ACTIVE:"原始资料已写入中央数据库 · 销售版本未改变",SALE_ACTIVE:"销售版本已生效 · POS及酒单源站已更新",RELEASE_BLOCKED:"发布未执行 · 需要处理",RELEASE_RECONCILIATION_REQUIRED:"发布结果待核对 · 请勿重试",REJECTED:"已拒绝",IDEMPOTENT_NOOP:"与当前版本相同",PREVIEW_ONLY:"预览完成 · 未写入"};
const fieldsFor={C:["商品名称","销售系列","配方文字","完整制作步骤","标注售价"],K:["套餐名称"],P:["半成品名称","完整制作步骤"],M:["物料名称"],R:["工序名称","完整制作步骤"],Q:["核准售价","币种","销售渠道","生效日期","失效日期"],T:[]};
const forbidden=new Set(["商品ID","半成品ID","物料ID","套餐ID","门店ID"]);
let active="",offset=0,selected=null,excel=null,allowedFields=[],caps={},actor="",recordSeq=0,saleItems=[],saleReady=false,saleSeq=0;
let pending=null,reviewPayload=null,activeGroup="",workspacePreflight=false;
const initialProductParams=new URLSearchParams(location.search);
let initialProduct=/^[CPK]\d{6}$/.test(initialProductParams.get("product")||"")?initialProductParams.get("product"):null;
let initialNew=!initialProduct&&/^[CPK]$/.test(initialProductParams.get("new")||"")?initialProductParams.get("new"):null;
const requiredNames={C:"商品名称",K:"套餐名称",P:"半成品名称",M:"物料名称",R:"记录名称",Q:"报价名称"};
const requiredExtra={R:["出品关联ID","投入物料ID","投料数量","投料单位"],Q:["商品ID","门店ID","核准售价","币种"]};
const hints={"商品名称":"填写员工日常查找时使用的中文名称。","套餐名称":"填写容易辨认的套餐名称。","半成品名称":"填写标签上的预调或半成品名称。","物料名称":"填写采购或库房可识别的物料名称。","英文名称":"如有正式英文名请填写；不确定时不要猜测。","配方文字":"逐行写明实际原料、用量及单位，例如：某原料 30 ml。示例不是营业配方。","完整制作步骤":"按实际操作顺序分行填写；包含杯具、加冰、制作、装饰及出品检查。","标注售价":"填写公司拟定的人民币单杯统一售价，例如 98.50。先提交中央资料审核，再重新核准销售，POS及顾客酒单才按新价格生效。不会改变历史订单或套餐成交价。","核准售价":"只填写已经明确核准的人民币金额。","出品关联ID":"搜索并选择这条配方用于制作的成品或半成品。","投入物料ID":"搜索并选择已有物料，不需要填写编号。","商品ID":"通过名称查找要设置报价的商品。","门店ID":"选择实际适用门店。","投料数量":"填写实际数量，单位在下一项选择或填写。","投料单位":"填写与实际配方相符的计量单位，例如 ml、g、个。","过敏原":"填写已核实的过敏原信息；不确定时不要写无。","保质期":"依据实际核验的保存期限填写，不要估计。","储存条件":"填写实际存放条件，例如冷藏要求；以公司确认标准为准。"};
const specificHints={"产品故事":"写给客人看的介绍；不要包含内部配方、成本或员工操作。","风味描述":"用客人熟悉的味道说明，例如清爽、酸甜、果香。","展示风味说明":"酒单优先显示这项风味；已有此项时修改普通风味可能不改变酒单。","风味标签":"填写真实主要风味，不写未经确认的宣传承诺。","完整商品文案":"只改商品简介；原套餐内容、可选项及购买须知保持不变。","套餐包含内容":"实际交付给顾客的内容；修改需单独销售核准，参考资料不等于已上架。","成品图文件名":"当前只核对原图关联；未接通正式图片发布前不允许手填替换。","制作时长（秒）":"填写核对过的实际时长，单位秒；例如30，不填写单位文字。","酒精属性":"按实际产品确认含酒精或无酒精，不确定不要修改。","销售系列":"影响产品所属系列；在售商品需重新核准才能同步销售端。"};
function fieldHint(k){return specificHints[k]||hints[k]||(/图片|链接/.test(k)?"填写已核实的资料标识；不清楚可暂不填写。":/说明|注意/.test(k)?"填写实际情况与需要提醒同事的事项。":"按实际业务资料填写；不确定的非必填项可暂留空。");}
class CatalogError extends Error{constructor(message,status=0,code="",unknown=false){super(message);this.status=status;this.code=code;this.unknown=unknown;}}
function fieldName(k){return ({出品关联ID:"关联出品",投入物料ID:"投入物料",商品ID:"关联商品",门店ID:"适用门店"})[k]||k;}
function showGroup(title){activeGroup=title;for(const x of $("fields").querySelectorAll(".catalog-field-group"))x.hidden=x.dataset.group!==title;for(const b of $("editSections").querySelectorAll("button"))b.setAttribute("aria-pressed",String(b.dataset.group===title));updateUpmGuide();}
function fieldIssue(input,message){if(input.id==="reason")$("reasonPanel").open=true;const group=input.closest(".catalog-field-group");if(group)showGroup(group.dataset.group);input.setAttribute("aria-invalid","true");const desc=(input.getAttribute("aria-describedby")||"").split(" ").filter(x=>x&&x!=="fieldFeedback");input.setAttribute("aria-describedby",[...desc,"fieldFeedback"].join(" "));$("fieldFeedback").textContent=message;input.focus();input.scrollIntoView({block:"nearest"});say(message,true);}
function updateCount(){const changed=[...$("fields").querySelectorAll("[data-field]")].filter(x=>x.value!==x.dataset.original);const n=changed.length;$("changeCount").textContent=n?"已修改 "+n+" 项 · 带数字的分区含未提交修改":"尚未修改资料";for(const b of $("editSections").querySelectorAll("button")){const count=changed.filter(x=>x.closest(".catalog-field-group")?.dataset.group===b.dataset.group).length;b.textContent=b.dataset.group+(count?" · "+count+"项":"");b.setAttribute("aria-label",b.dataset.group);b.setAttribute("aria-description",count?"有"+count+"项未提交修改":"没有未提交修改");}}
function setEditing(value){const work=document.querySelector(".catalog-work");work.classList.toggle("is-editing",value);work.classList.remove("is-expanded");$("backList").hidden=!value;$("expandEdit").hidden=true;$("productToolbar").classList.toggle("mobile-hide",value);if(value){$("editTitle").focus({preventScroll:true});$("edit").scrollIntoView({block:"start"});}}
function showRecovery(title,copy,actions=[]){$("recovery").hidden=false;$("recoveryTitle").textContent=title;$("recoveryText").textContent=copy;$("recoveryActions").replaceChildren();for(const [label,fn] of actions){const b=el("button",label);b.type="button";b.className="secondary";b.onclick=run(fn);$("recoveryActions").append(b);}$("recoveryTitle").focus({preventScroll:true});$("recovery").scrollIntoView({block:"nearest"});}
let recoveredRequest=null;
function receiptStorageKey(who){return "bsv.catalog.pending.v1:"+who;}
function rememberReceipt(who,id){try{sessionStorage.setItem(receiptStorageKey(who),id);}catch{/* storage unavailable: in-memory retry remains */}}
function forgetReceipt(who,id){try{if(sessionStorage.getItem(receiptStorageKey(who))===id)sessionStorage.removeItem(receiptStorageKey(who));}catch{}}
function closeRecovery(){if(!pending&&!recoveredRequest)$("recovery").hidden=true;}
async function recoverStoredReceipt(){
 if(pending||!caps.draft)return;
 let id;try{id=sessionStorage.getItem(receiptStorageKey(actor));}catch{return;}
 if(!id||!/^[0-9a-f]{32}$/.test(id)){recoveredRequest=null;return;}
 recoveredRequest={actor,id};
 try{const data=await call("/requests/"+id+"?"+new URLSearchParams({expected_actor:actor}));await resolveStoredReceipt(data);}
 catch{showRecovery("需要核对之前的提交","暂未确认结果。不要重复创建，先查询服务器记录。",[["重新核对",recoverStoredReceipt]]);}
}
async function resolveStoredReceipt(data){
 if(!recoveredRequest)return;
 if(data.status==="RECORDED"||data.status==="ABANDONED"){
  const prior=recoveredRequest;forgetReceipt(prior.actor,prior.id);recoveredRequest=null;closeRecovery();
  if(data.status==="RECORDED"){showRecovery("之前的提交已记录","不需要重新填写或提交。请查看审批中的实际状态。",[["查看审批记录",async()=>{showPane("approvals");await drafts();closeRecovery();}]]);}
  else say("未完成的旧提交已安全取消，可以重新编辑。");
  return;
 }
 showRecovery("上一笔提交尚未找到","可能没有到达服务器，也可能仍在传输。可再次核对；若确认不再继续，安全取消旧请求后再重建。输入内容未存入浏览器。",[["重新核对",recoverStoredReceipt],["安全取消未完成提交",async()=>{if(!recoveredRequest)return;if(!confirm("仅取消尚未生成草稿的旧请求。如果草稿已存在，系统将返回原记录，不会删除。"))return;const data=await call("/requests/"+recoveredRequest.id+"/abandon?"+new URLSearchParams({expected_actor:recoveredRequest.actor}),"POST",{});await resolveStoredReceipt(data);}]]);
}
function errorRecovery(err){
 if(pending&&(err.unknown||err.status>=500)){showRecovery("需要确认本次提交结果","输入已保留。不要重复新建草稿，核对同一次提交即可。",[["核对并继续",sendPending]]);return;}
 if(err.status===401){if(!active&&!pending&&!recoveredRequest){setAccess("denied");openCatalogLogin("请登录公司管理账号。");return;}showRecovery("登录已过期","请在个人中心重新登录后回来，保留当前页面，不必重新填写。",pending?[["重新登录后核对提交",sendPending]]:[]);const a=el("a","打开个人中心");a.href="/staff";a.target="_blank";a.rel="noopener noreferrer";$("recoveryActions").append(a);return;}
 if(err.status===403){if(!active&&!pending&&!recoveredRequest){setAccess("denied");openCatalogLogin("当前身份未获得总部商品权限，请切换管理账号。");return;}showRecovery("总部权限未通过","使用原公司统一身份登录，核对所属法人和总部商品授权。现有制作中心的独立账号不能代替总部认证。",pending?[["恢复原账号权限后核对",sendPending]]:[["重新核验权限",refresh]]);const a=el("a","打开原统一身份入口");a.href="/staff";a.target="_blank";a.rel="noopener noreferrer";$("recoveryActions").append(a);return;}
 if(err.code==="ID_HISTORY_REQUIRED"){showRecovery("系统暂不能分配永久编号","已保留本页输入。需要总部核验历史编号账本；不要手填、猜测或重复创建编号。",[["返回继续编辑",async()=>closeRecovery()]]);return;}
 if(err.code==="STALE_BASELINE"){showRecovery("资料版本已经更新","不会覆盖其他人的修改。当前输入保留，请核对服务器最新值，再决定是否合并。",[["比较最新资料",recoverBaseline]]);return;}
 if(err.code==="PREPARE_BUSY"||err.code==="ALREADY_REVIEWED"||err.code==="REVIEW_REQUIRED"||err.code==="PACKAGE_REQUIRED"){showRecovery("请先核对审批进度","此步骤可能已经处理；从实际审批状态继续。",[["查看审批",async()=>{showPane("approvals");await drafts();closeRecovery();}]]);return;}
 showRecovery("操作尚未完成",detailError(err),[["返回当前操作",async()=>closeRecovery()]]);
}
async function recoverBaseline(){
 if(window.BSVKnowledgeManager?.hasUnsaved()){say("请先提交或取消正在编辑的制作资料，再核对中央版本；避免丢失输入。",true);return;}
 if(!selected||$("kind").value!=="edit"){showRecovery("需要重新核对资料","本次操作不适合自动合并。保留本页输入，先查看最新审批记录。",[["查看审批",async()=>{showPane("approvals");await drafts();}]]);return;}
 if(hasUnsavedSale()){showRecovery("另有未提交的销售变更","先检查并完成或取消销售变更，再更新资料版本，以免丢失其他操作。",[["查看销售清单",async()=>showPane("sales")]]);return;}
 const changes=[...$("fields").querySelectorAll("[data-field]")].filter(x=>x.value!==x.dataset.original).map(x=>({key:x.dataset.field,before:x.dataset.original,after:x.value}));
 const reason=$("reason").value,domain=$("domain").value,id=selected.id,prior=active;
 const fresh=await call("/status");if(fresh.actor!==actor||!fresh.capabilities?.draft)throw new CatalogError("账号已变化，请核对权限。",403);
 const d=await call("/records?"+new URLSearchParams({domain,q:id,offset:0}));const row=d.items.find(x=>x.id===id);
 if(!row||d.active_sha256!==fresh.active_sha256){showRecovery("不能安全合并","原资料可能已停用或版本仍在更新。保留输入，联系总部核对。");return;}
 const conflicts=changes.filter(x=>!d.editable_fields.includes(x.key)||String(row.fields[x.key]??"")!==x.before);
 function apply(decisions){
  if(active!==prior||selected?.id!==id||$("domain").value!==domain||$("reason").value!==reason||hasUnsavedSale()||changes.some(x=>[...$("fields").querySelectorAll("[data-field]")].find(i=>i.dataset.field===x.key)?.value!==x.after))throw new CatalogError("本次输入又有修改，请重新比较最新版本。",409,"STALE_BASELINE");
  active=fresh.active_sha256;caps=fresh.capabilities;entryReadiness=fresh.entry_readiness||{id_ready:false,recalculator_configured:false,release_verified:false};selected=row;allowedFields=d.editable_fields;renderEdit();for(const x of $("fields").querySelectorAll("[data-field]")){const change=changes.find(v=>v.key===x.dataset.field);if(change&&decisions[change.key]!=="latest")x.value=change.after;}$("reason").value=reason;clearSales();$("source").textContent="活动版本："+active+" · 当前管理者："+actor;$("saleState").textContent="请重新核对销售状态。";updateCount();closeRecovery();say("已保留确认后的修改并载入最新版本，请检查后提交。");showPane("products");setEditing(true);
 }
 if(!conflicts.length){apply({});return;}
 const decisions={};showRecovery("有 "+conflicts.length+" 项资料同时修改","逐项选择最终值。未经选择不会覆盖其他人的更新。");
 const box=$("recoveryActions");
 const applyButton=el("button","确认这些选择并继续编辑");applyButton.type="button";applyButton.disabled=true;applyButton.onclick=run(async()=>apply(decisions));
 for(const x of conflicts){const rowBox=el("div");rowBox.className="catalog-review-row";rowBox.append(el("strong",fieldName(x.key)),el("p","原值："+x.before),el("p","最新："+String(row.fields[x.key]??"未填写")),el("p","你的修改："+x.after));const select=el("select");select.setAttribute("aria-label",fieldName(x.key)+"合并选择");const placeholder=el("option","请选择保留的值");placeholder.value="";select.append(placeholder);const latest=el("option","采用最新值");latest.value="latest";select.append(latest);if(d.editable_fields.includes(x.key)){const mine=el("option","保留我的修改（需要重新审核）");mine.value="mine";select.append(mine);}else rowBox.append(el("p","该字段当前已不可编辑，仅可采用最新值。"));select.onchange=()=>{decisions[x.key]=select.value;applyButton.disabled=conflicts.some(v=>!decisions[v.key]);};rowBox.append(select);box.append(rowBox);}
 box.append(applyButton);
}
function freezePending(value){const nodes=[...$("edit").querySelectorAll("input,textarea,select,button"),...$("productToolbar").querySelectorAll("input,select,button"),...$("saleForm").querySelectorAll("textarea,button"),...$("saleRows").querySelectorAll("button"),$("refresh"),$("prev"),$("next"),$("saleRefresh"),$("saleSearch")];for(const x of nodes){if(value){x.dataset.wasDisabled=String(x.disabled);x.disabled=true;}else if("wasDisabled" in x.dataset){x.disabled=x.dataset.wasDisabled==="true";delete x.dataset.wasDisabled;}}}
async function sendPending(){const request=pending;if(!request||request.sending)return;request.sending=true;say("正在核对本次提交…");try{const current=await call("/status");if(current.actor!==request.actor)throw new CatalogError("必须使用最初提交的账号核对。",403,"ACTOR_CHANGED");const result=await call(request.photo?"/product-photo":"/drafts","POST",request.payload);forgetReceipt(request.actor,request.payload.request_id);pending=null;freezePending(false);closeRecovery();if(request.photo){const input=$("fields").querySelector(".catalog-photo-editor input[type=file]"),reason=$("fields").querySelector(".catalog-photo-editor textarea");if(input)input.value="";if(reason)reason.value="";$("fields").querySelector(".catalog-local-preview")?.remove();say("图片审核草稿已提交："+result.id+"；尚未正式生效。");}else if(request.payload.kind==="sale"){$("saleList").value="";$("saleUnlist").value="";$("saleReason").value="";renderSaleSelection();renderSaleRows();say("销售审批已提交："+result.id+"；尚未发布。");}else{defaultReason="";$("reason").value="";for(const x of $("fields").querySelectorAll("[data-field]"))if(Object.hasOwn(request.payload.fields||{},x.dataset.field))x.dataset.original=String(request.payload.fields[x.dataset.field]);updateCount();say(request.payload.kind==="create"&&result.record_id?"新增草稿已保存，系统分配永久编号："+result.record_id+"。审核发布后生效。":"草稿已提交："+result.id+"；未生效。");}if(request.stay&&selected){workspaceReceipt("已提交 "+result.id+" · "+(request.photo?"图片审核":request.payload.kind==="sale"?"销售审核":"中央资料审核")+"；员工及顾客端尚未确认生效。");showPane("products");setEditing(true);workspaceProgress();return;}setEditing(false);showPane("approvals");try{await drafts();}catch(e){showRecovery("提交已确认","审批列表暂未加载，不要重新提交。",[["刷新审批",drafts]]);}}catch(error){if(error.unknown||error.status>=500)request.uncertain=true;if(!error.unknown&&error.status<500&&!(request.uncertain&&(error.status===401||error.status===403||error.status===0))){forgetReceipt(request.actor,request.payload.request_id);pending=null;freezePending(false);}throw error;}finally{request.sending=false;}}
async function submitOnce(payload,photo=false,stay=false){if(workspacePreflight)throw Error("正在核对本次提交，请勿重复操作。");if(stay&&(photo||payload.kind==="edit")){
 const id=payload.record_id,version=payload.baseline_sha256;
 if(!selected||selected.id!==id||active!==version||pending||recoveredRequest)throw Error("商品或提交状态已改变，请核对。");
 const submittingActor=actor;let flow;workspacePreflight=true;freezePending(true);
 try{flow=await call("/product-workflow?"+new URLSearchParams({record_id:id}));}finally{workspacePreflight=false;freezePending(false);}
 if(selected?.id!==id||actor!==submittingActor||active!==version||flow.active_sha256!==version||pending||recoveredRequest)throw new CatalogError("商品版本已更新，请核对最新资料。",409,"STALE_BASELINE");
 if(flow.items.some(x=>["资料","图片","顾客文案"].includes(x.channel)&&!workspaceTerminal.has(x.status)))throw Error("本款已有待处理的中央资料或图片变更。请先完成或处理该审批，再核对最新版本。其他未提交输入仍保留。");
 }
 if(recoveredRequest){await recoverStoredReceipt();return;}if(pending)throw new CatalogError("请先核对上一笔提交。",0,"PENDING_RECEIPT",true);if(!globalThis.crypto?.randomUUID)throw new CatalogError("请通过正式HTTPS网页提交。");pending={actor,photo,stay,payload:{...payload,expected_actor:actor,request_id:crypto.randomUUID().replaceAll("-","")}};rememberReceipt(actor,pending.payload.request_id);freezePending(true);await sendPending();}
const paneButtons=[...document.querySelectorAll("[data-catalog-view]")];let workspaceApprovalProduct=null;
function showPane(name){
 if(window.BSVKnowledgeManager?.hasPending()&&name!=="products"){say("请先核对制作知识提交，再切换操作。",true);return;}
 for(const p of document.querySelectorAll("[data-catalog-pane]"))p.hidden=p.dataset.catalogPane!==name;
 for(const b of paneButtons){if(b.dataset.catalogView===name)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current");}
}
for(const b of paneButtons)b.addEventListener("click",()=>{if(!b.hidden){if(b.dataset.catalogView==="approvals")workspaceApprovalProduct=null;showPane(b.dataset.catalogView);if(b.dataset.catalogView==="approvals"&&(caps.draft||caps.review))run(drafts)();}});
const tokens=id=>$(id).value.trim().split(/[\s,，、]+/).filter(Boolean);
let defaultReason="";
const standardUnsaved=()=>[...$("fields").querySelectorAll("[data-field]")].some(x=>x.value!==x.dataset.original)||$("reason").value!==defaultReason;
const photoUnsaved=()=>Boolean($("fields").querySelector(".catalog-photo-editor input[type=file]")?.files?.length||$("fields").querySelector(".catalog-photo-editor textarea")?.value.trim());
const rawUnsaved=()=>standardUnsaved()||photoUnsaved();
const hasUnsaved=()=>rawUnsaved()||Boolean(window.BSVKnowledgeManager?.hasUnsaved());
window.BSVCatalogCanOpenKnowledge=()=>!(pending||recoveredRequest||workspacePreflight);
function allowDiscard(){if(workspacePreflight){say("正在核对本次提交，请勿切换商品。",true);return false;}if(window.BSVKnowledgeManager?.hasPending()){say("请先在制作知识区域核对上一笔提交。",true);return false;}if(pending){errorRecovery(new CatalogError("先核对提交。",0,"PENDING_RECEIPT",true));return false;}return !hasUnsaved()||confirm("当前编辑尚未提交，是否放弃？");}
function hasUnsavedSale(){return Boolean(tokens("saleList").length||tokens("saleUnlist").length||$("saleReason").value.trim());}
function clearEditor(){selected=null;defaultReason="";$("reason").value="";$("kind").value="edit";activeGroup="";$("reasonPanel").open=false;renderEdit();setEditing(false);}
function clearSales(){saleItems=[];saleReady=false;saleSeq++;$("saleList").value="";$("saleUnlist").value="";$("saleRows").replaceChildren();$("saleSubmit").disabled=true;renderSaleSelection();}
function detailError(error){if(error?.status===401)return "总部登录已失效，请使用原公司账号重新登录。";if(error?.status===403)return "总部商品权限未通过，请核对原统一身份及法人授权。";if(error?.code==="ID_HISTORY_REQUIRED")return "永久编号历史尚未核验。系统已阻止新增，请联系总部处理编号账本，无需手填编号。";return error?.message||"操作失败，请检查连接及权限。";}
function setAccess(state,data=null){
 const main=document.querySelector(".catalog-main");
 main.classList.toggle("catalog-access-pending",state!=="ready");
 $("catalogRoleTitle").textContent=state==="ready"?(caps.draft?"管理员模式":"总部只读模式"):state==="denied"?"总部商品权限未通过":"正在核验总部权限";
 $("catalogRoleText").textContent=state==="ready"?("当前操作人员编号："+data.actor+" · "+(data.legal_entity||"授权法人")+" · "+(caps.draft?"业务角色：总部商品维护。审核与正式发布按实际授权执行。":"业务角色：总部资料查询。")):state==="denied"?"制作中心的独立登录并不等于总部授权。请使用原统一身份登录，不要在此页重复录入。":"正在确认真实数据版本及权限。";
 main.classList.toggle("catalog-access-ready",state==="ready");
 $("switchIdentity").hidden=state!=="ready";
 if(state==="ready"){$("catalogLogin").hidden=true;main.classList.remove("catalog-login-only");$("catalogPassword").value="";$("catalogLoginMessage").textContent="";}
}
let loginInProgress=false,sessionCheck=0;
async function identityRequest(path,body){
 const headers={Accept:"application/json"};
 if(body!==undefined){headers["Content-Type"]="application/json";headers["X-CSRF-Token"]=csrf();}
 let response;
 try{response=await fetch(path,{method:body===undefined?"GET":"POST",credentials:"same-origin",cache:"no-store",headers,signal:AbortSignal.timeout(15000),body:body===undefined?undefined:JSON.stringify(body)});}
 catch{throw new CatalogError("认证连接未确认，请重新核验身份。",0,"NETWORK");}
 let data;try{data=await response.json();}catch{throw new CatalogError("认证服务返回异常。",response.status,"INVALID_RESPONSE");}
 if(!response.ok){const e=data.error||data.detail||{};throw new CatalogError("认证请求未通过。",response.status,e.code||"HTTP_"+response.status);}
 return data;
}
function loginError(err){
 const code=err.code||"UNKNOWN";
 const msg=({BAD_CREDENTIALS:"账号或密码未通过原身份系统验证。",INVALID_CREDENTIALS:"账号或密码未通过原身份系统验证。",BAD_ORIGIN:"登录请求来源被服务器拒绝，请联系技术负责人修复认证入口。",CSRF_REJECTED:"登录会话已变化，请重新核验身份。",DB_UNAVAILABLE:"统一身份数据库暂不可用，请勿重复尝试密码。",DISABLED:"当前认证方式未启用，请通过个人中心登录。",NETWORK:"认证连接未确认，请先重新核验身份。",INVALID_RESPONSE:"认证服务响应异常，请联系技术负责人。"})[code]||(err.status===429?"登录过于频繁，请稍后再试。":err.status===401?"账号或密码未通过原身份系统验证。":err.status===403?"认证请求或总部权限被拒绝，请核对当前身份。":"登录服务未完成请求，请联系技术负责人。");
 return msg+"（"+code+"）";
}
async function inspectIdentity(){
 const seq=++sessionCheck;
 try{const me=await identityRequest("/api/v1/auth/session");if(seq!==sessionCheck)return;
 $("catalogCurrentIdentity").textContent=me.linked&&me.tr_code?"当前统一身份："+me.tr_code+"。若不是所需管理账号，请切换。":"已登录，但尚未关联公司人员身份。";
 }catch(e){if(seq!==sessionCheck)return;$("catalogCurrentIdentity").textContent=e.status===401?"当前未登录统一身份。":"当前身份暂不能核验，请检查连接。";}
}
function openCatalogLogin(message=""){
 $("catalogLogin").hidden=false;$("catalogLoginMessage").textContent=message;
 if(!active&&!pending&&!recoveredRequest)document.querySelector(".catalog-main").classList.add("catalog-login-only");
 void inspectIdentity();
}
$("catalogRetry").onclick=run(refresh);
$("switchIdentity").onclick=()=>{if(!allowDiscard()||hasUnsavedSale()||recoveredRequest||pending||hasUnsaved())return;openCatalogLogin("登录成功后将切换当前浏览器的统一身份。");$("catalogUsername").focus();};
$("catalogLoginForm").onsubmit=async e=>{
 e.preventDefault();if(loginInProgress)return;
 if(pending||recoveredRequest||hasUnsaved()||hasUnsavedSale()){$("catalogLoginMessage").textContent="请先处理当前未确认提交或编辑，再切换账号。";return;}
 loginInProgress=true;$("catalogLoginSubmit").disabled=true;$("catalogLoginSubmit").textContent="正在核验…";$("catalogLoginMessage").textContent="";
 try{
  const username=$("catalogUsername").value.trim(),password=$("catalogPassword").value;
  await identityRequest("/api/v1/auth/isolated/login",{username,password});
  $("catalogPassword").value="";
  const session=await identityRequest("/api/v1/auth/session");
  if(!session.authenticated||!session.linked||!session.tr_code)throw new CatalogError("登录成功但未关联人员身份。",403,"IDENTITY_NOT_LINKED");
  try{await refresh();}catch(err){
   if(err.status===401||err.status===403){setAccess("denied");openCatalogLogin("已登录 "+session.tr_code+"，但当前身份没有总部商品权限。请切换到原管理账号。");}
   else{setAccess("denied");openCatalogLogin("身份 "+session.tr_code+" 已确认，但商品数据库暂不可用（"+(err.code||"UNKNOWN")+"）。无需重新输入密码。");}
  }
 }catch(err){$("catalogPassword").value="";$("catalogLoginMessage").textContent=loginError(err);void inspectIdentity();}
 finally{loginInProgress=false;$("catalogLoginSubmit").disabled=false;$("catalogLoginSubmit").textContent="登录管理中心";}
};
const categories=[["C","现场成品"],["P","预调半成品"],["K","套餐组合"],["M","供货物料"],["R","配方记录"],["Q","门店报价"],["T","门店注册"]];
let productPhotoReady=false;
let categoryCounts={},entryReadiness={id_ready:false,recalculator_configured:false,release_verified:false};
function renderCategories(){
 $("categoryTiles").replaceChildren(...categories.slice(0,4).map(([key,label])=>{const btn=el("button");btn.type="button";btn.className="catalog-category secondary";btn.dataset.category=key;btn.setAttribute("aria-pressed",String($("domain").value===key));btn.append(el("strong",label),el("span",String(categoryCounts[key]??"—")+" 项"));btn.onclick=()=>{$("domain").value=key;$("domain").dispatchEvent(new Event("change"));};return btn;}));
}
function syncCategory(){for(const btn of $("categoryTiles").children)btn.setAttribute("aria-pressed",String(btn.dataset.category===$("domain").value));}


const kindLabels={edit:"修改资料",create:"新增资料",excel:"Excel批量修改",retire:"退役申请",rollback:"版本恢复",sale:"商品上下架"};
const csrf=()=>decodeURIComponent((document.cookie.split("; ").find(x=>x.startsWith("bsv_csrf="))||"").split("=").slice(1).join("="));
function say(s,error=false){$("notice").textContent=s;$("notice").className=error?"error":"";}
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
async function call(path,method="GET",body=null,raw=false){
 const headers={Accept:"application/json"};
 if(method!=="GET"){headers["X-CSRF-Token"]=csrf();headers["Content-Type"]=raw?"application/octet-stream":"application/json";}
 let response;try{response=await fetch("/api/v1/hq/catalog"+path,{method,headers,credentials:"same-origin",body:body===null?null:raw?body:JSON.stringify(body)});}catch{throw new CatalogError("网络连接中断。",0,"NETWORK",method!=="GET");}
 let data;try{data=await response.json();}catch{throw new CatalogError("无法读取服务响应。",response.status,"INVALID_RESPONSE",method!=="GET");}
 if(!response.ok){const detail=data.detail||data.error||{};throw new CatalogError(detail.message||(Array.isArray(detail)?"请检查必填项和格式。":"操作未完成（"+response.status+"）"),response.status,detail.code||"");}
 return data;
}
function run(fn){return async e=>{e?.preventDefault();const target=e?.currentTarget;const button=target?.tagName==="BUTTON"?target:target?.tagName==="FORM"?target.querySelector("button:not([type=button])"):null;if(button?.dataset.busy)return;if(button){button.dataset.busy="1";button.setAttribute("aria-busy","true");}try{await fn();}catch(err){say(detailError(err),true);errorRecovery(err);}finally{if(button){delete button.dataset.busy;button.removeAttribute("aria-busy");}}};}
async function refresh(){
 if(!allowDiscard()||(hasUnsavedSale()&&!confirm("尚有未提交的上下架选择，是否放弃？")))return;
 setAccess("pending");$("catalogLogin").hidden=true;document.querySelector(".catalog-main").classList.remove("catalog-login-only");closeRecovery();$("saleReason").value="";active="";caps={};entryReadiness={id_ready:false,recalculator_configured:false,release_verified:false};excel=null;allowedFields=[];recordSeq++;clearEditor();clearSales();$("records").replaceChildren();$("submitExcel").disabled=true;$("source").textContent="正在核验";$("saleTab").hidden=true;showPane("products");
 $("preview").disabled=true;$("file").disabled=true;$("loadDrafts").disabled=true;$("rollback").querySelector("button").disabled=true;
 const data=await call("/status");active=data.active_sha256;caps=data.capabilities||{};productPhotoReady=data.product_photo_ready===true;actor=data.actor;setAccess("ready",data);$("recipeMaintenanceLink").hidden=data.unified_manager_entry===true;
 $("saleTab").hidden=!caps.sale||!caps.draft;$("mediaAuditBtn").hidden=!caps.draft;
 $("preview").disabled=!caps.draft;$("file").disabled=!caps.draft;$("rollback").querySelector("button").disabled=!caps.draft;
 $("loadDrafts").disabled=!caps.draft&&!caps.review;
 $("source").textContent="活动版本："+active+" · 当前管理者："+data.actor;
 entryReadiness=data.entry_readiness||{id_ready:false,recalculator_configured:false,release_verified:false};categoryCounts=data.counts||{};renderCategories();
 $("publicationState").textContent=entryReadiness.release_verified?"正式发布链路已核验；每项修改仍需确认实际生效。":"当前正式发布尚未验收。可以在有权限的区域维护资料；请勿将草稿当成已生效。"+(!entryReadiness.id_ready?" 自动编号待核验。":"")+(!entryReadiness.recalculator_configured?" 公式重算未配置。":"");$("counts").replaceChildren(...Object.keys(labels).map(k=>{let box=el("div",labels[k]);box.append(el("strong",data.counts[k]??0));return box;}));
 const requestedProduct=initialProduct,requestedNew=initialNew;
 if(requestedProduct||requestedNew){$("domain").value=requestedProduct?requestedProduct[0]:requestedNew;priorDomain=$("domain").value;$("search").value=requestedProduct||"";}
 offset=0;await records(requestedProduct);
 say(data.activation==="PRODUCTION"?"资料已加载。":"当前为演练模式；不可执行正式销售发布。");
 if(requestedProduct&&!selected)say("未找到链接指向的正式商品，请核对永久编号。",true);
 if(requestedNew){if(!$("newBtn").disabled)$("newBtn").click();else say("当前类别尚未开放正式新增，请核对权限与编号规则。",true);}
 initialProduct=null;initialNew=null;
 if(caps.sale&&caps.draft){try{await sales();}catch(error){$("saleState").textContent="销售状态暂不可用："+detailError(error);}}
 recoveredRequest=null;await recoverStoredReceipt();
}
async function records(openId=null){
 if(!active)throw Error("请先核验活动版本。");
 const domain=$("domain").value,requestActive=active,seq=++recordSeq;syncCategory();
 allowedFields=[];clearEditor();$("records").replaceChildren();$("total").textContent="正在加载…";$("prev").disabled=true;$("next").disabled=true;
 const d=await call("/records?"+new URLSearchParams({domain,q:$("search").value,offset}));
 if(seq!==recordSeq||domain!==$("domain").value||active!==requestActive)return;
 if(active!==d.active_sha256)throw Error("活动版本已改变，请刷新。");
 allowedFields=d.editable_fields||[];
 $("total").textContent=d.total?"共 "+d.total+" 条 · 第 "+(offset+1)+"–"+Math.min(offset+100,d.total)+" 条":"未找到匹配资料";
 $("prev").disabled=offset===0;$("next").disabled=offset+100>=d.total;
 $("records").replaceChildren(...d.items.map(row=>{let b=el("button");b.append(el("strong",row.name||row.id),el("small",[row.fields?.["英文名称"],row.fields?.["销售系列"]].filter(Boolean).join(" · ")||"点击查看资料"),el("span",caps.draft?"查看与编辑 ›":"查看详情 ›","catalog-record-action"));b.type="button";b.className="catalog-record secondary";b.dataset.record=row.id;b.setAttribute("aria-pressed","false");b.onclick=()=>selectRow(row);return b;}));
 if(!d.items.length)$("records").append(el("p","没有匹配资料。请尝试其他名称、清空搜索或切换商品类别。"));
 clearEditor();if(openId){const exact=d.items.find(row=>row.id===openId);if(exact)selectRow(exact);}
}
async function openLinkedProduct(id){
 if(!/^[CPK]\d{6}$/.test(id)||!allowDiscard()||(hasUnsavedSale()&&!confirm("另有销售变更，是否切换商品？")))return;
 $("domain").value=id[0];priorDomain=id[0];$("search").value=id;offset=0;await records(id);
 if(!selected)say("关联商品未找到，请核对正式主库。",true);
}
function selectRow(row){if(!allowDiscard())return;selected=row;$("kind").value="edit";defaultReason=("日常维护："+row.name+"商品资料").slice(0,500);$("reason").value=defaultReason;$("reasonPanel").open=false;renderEdit();for(const b of $("records").querySelectorAll("[data-record]"))b.setAttribute("aria-pressed",String(b.dataset.record===row.id));setEditing(true);$("editTitle").focus({preventScroll:true});if(window.matchMedia("(max-width:760px)").matches)$("edit").scrollIntoView({block:"start"});}
const publicCopyFields=new Set(["产品故事","风味描述","展示风味说明","风味标签","完整商品文案","对客风味文案"]);
const groups=[
 ["公共信息",/名称|L[1-4]|系列|属性|过敏原|成品图文件名/],
 ["员工制作资料",/配方|制作|操作|工序|杯具|投料|投入物料|出品关联|份量|规格/],
 ["顾客菜单资料",/风味|故事|文案/],
 ["套餐组成",/套餐包含/],
 ["销售与供应",/售价|原价|币种|渠道|计价|生效|失效|扣减|包装|保质期|储存|运输|门店ID|商品ID/],
 ["其他资料",/.*/]
];
function groupFor(k){return groups.find(([_,pattern])=>pattern.test(k))[0];}
function updateUpmGuide(){
 const domain=$("domain").value,selectedGroup=activeGroup;
 $("upmGuide").hidden=!selected||!["C","K","P"].includes(domain);
 $("upmGroupTitle").textContent=({"公共信息":"修改商品的基本信息","员工制作资料":"调整同事实际制作方法","顾客菜单资料":"修改顾客能看到的介绍","套餐组成":"核对套餐实际包含什么","销售与供应":"核对价格、销售与供货资料","其他资料":"维护其他登记资料"})[selectedGroup]||"选择你要修改的内容";
 $("upmGroupHelp").textContent=selectedGroup==="顾客菜单资料"?"只写顾客能看到的介绍与实际风味，不要填写用量、采购成本或内部操作。请单独提交文案；套餐仅可改简介，套餐内容、可选项及购买须知请保留原文。资料审核后，还需独立菜单发布。":selectedGroup==="员工制作资料"?"此处是原商品资料字段。正式结构化制作标准和预调替代做法请使用下方制作维护入口；不要在两处重复录入。":selectedGroup==="公共信息"?"名称、分类和成品图片关联同一个产品。变更审核后可能影响员工和顾客端；图片须经独立审核及公开发布。":selectedGroup==="销售与供应"?"现场成品统一标注售价是拟定新价格，不是现行成交价。先发布中央资料，再重新核准销售。套餐参考价格不能当作成交价。":"当前分区沿用原有业务权限及审核流程。";
 $("upmPreview").hidden=!selected||$("kind").value!=="edit"||!["C","K"].includes(domain)||selectedGroup!=="顾客菜单资料";
}
let upmPreviewSeq=0;
async function previewMenuCopy(){
 if(!selected||!["C","K"].includes($("domain").value))return;
 const id=selected.id,source=active,seq=++upmPreviewSeq,fields={};
 for(const x of $("fields").querySelectorAll("[data-field]"))if(publicCopyFields.has(x.dataset.field)&&x.value!==x.dataset.original){if(!x.value.trim()){fieldIssue(x,"暂不能清空现有文案，请填写新内容。");return;}fields[x.dataset.field]=x.value;}
 const node=$("upmPreviewResult");node.replaceChildren(el("p","正在按真实菜单投影规则预览…"));
 try{
  const d=await call("/menu-copy-preview","POST",{record_id:id,baseline_sha256:source,fields});
  if(seq!==upmPreviewSeq||selected?.id!==id||active!==source)return;
  const item=d.item;node.replaceChildren(el("p","预览 · 尚未发布","small"),el("h3",item.name));
  if(item.name_en)node.append(el("p",item.name_en,"small"));
  if(id.startsWith("K"))node.append(el("p","套餐本阶段仅预览可公开简介；实际包含内容及购买须知保持现有核准版本。","small"));
  for(const [key,label] of [["flavor","风味"],["public_flavor","对客风味"],["story","产品故事"],["description","套餐简介"]])if(item[key])node.append(el("strong",label),el("p",item[key]));
  node.append(el("p","不改变现有菜单的价格、在售状态及套餐实际包含内容。实际菜单展示以正式发布回执为准。","small"));
 }catch(e){if(seq===upmPreviewSeq&&selected?.id===id)node.replaceChildren(el("p",detailError(e), "small"));}
}
$("upmPreviewButton").onclick=run(previewMenuCopy);
function referenceDomains(domain,k){if(k==="出品关联ID"&&domain==="R")return ["C","P"];if(k==="投入物料ID"&&domain==="R")return ["M"];if(k==="商品ID"&&domain==="Q")return ["C","K","M"];if(k==="门店ID"&&domain==="Q")return ["T"];return null;}
function makeReference(label,input,domains){
 const box=el("div");box.className="catalog-ref";input.readOnly=true;input.setAttribute("aria-label","当前关联编号");
 const search=el("input");search.type="search";search.placeholder="搜索名称";search.maxLength=100;search.setAttribute("aria-label","搜索关联物品");
 const select=el("select");select.setAttribute("aria-label","关联物品分类");for(const d of domains){const option=el("option",labels[d]);option.value=d;select.append(option);}
 const btn=el("button","查找");btn.type="button";btn.className="secondary";const out=el("div");out.className="catalog-ref-results";out.setAttribute("aria-live","polite");
 let seq=0;
 async function find(){const n=++seq,source=active;out.textContent="正在查找…";const d=await call("/records?"+new URLSearchParams({domain:select.value,q:search.value,offset:0}));if(n!==seq||!box.isConnected)return;if(source!==active||d.active_sha256!==active)throw Error("活动版本已改变，请刷新。");out.replaceChildren();for(const item of d.items){const key=select.value==="T"?item.fields?.["门店ID"]:item.id;if(!key)continue;const b=el("button",item.name||key);b.className="catalog-record secondary";b.type="button";b.onclick=()=>{input.value=key;input.dispatchEvent(new Event("input",{bubbles:true}));out.textContent="已选择："+item.name;};out.append(b);}if(!d.items.length)out.textContent="未找到物品。";else if(d.total>d.items.length)out.append(el("p","结果较多，请缩小搜索范围。"));}
 btn.onclick=run(find);search.onkeydown=e=>{if(e.key==="Enter"){e.preventDefault();run(find)();}};
 box.append(select,search,btn,out);label.append(input);const wrapper=el("div");wrapper.append(label,box);return wrapper;
}
$("mediaAuditClose").onclick=()=>$("mediaAuditDialog").close();
$("mediaAuditBtn").onclick=run(async()=>{
 if(pending||recoveredRequest||window.BSVKnowledgeManager?.hasPending())throw Error("请先核对正在提交的资料。");
 const out=$("mediaAuditResult"),dialog=$("mediaAuditDialog");out.textContent="正在核对当前正式资料及图片…";dialog.showModal();
 try{
  const result=await call("/product-media-audit");
  if(!dialog.open)return;
  const labels={NO_IMAGE:"未登记图片",REVIEW_REQUIRED:"图片待审核",FILE_MISSING_OR_INVALID:"已核准但文件缺失或无效",MANAGED_VERIFIED:"正式托管图片已核验",LEGACY_AVAILABLE:"原有图片可读取"};
  out.replaceChildren(el("p","本次核对 "+result.total+" 款现场成品。"+(result.upload_configured?"已配置图片维护；上传仍须安全检查。":"尚未配置正式图片上传。")));
  for(const [key,count] of Object.entries(result.counts))out.append(el("p",(labels[key]||"状态待核对")+"："+count));
  const select=el("select");select.setAttribute("aria-label","筛选图片状态");for(const [key,label] of [["ISSUES","只看待处理"],["ALL","全部"],...Object.entries(labels)]){const o=el("option",label);o.value=key;select.append(o);}
  const list=el("div",undefined,"catalog-media-audit-list");
  function render(){list.replaceChildren();const items=result.items.filter(x=>select.value==="ALL"||select.value==="ISSUES"&&(!["MANAGED_VERIFIED","LEGACY_AVAILABLE"].includes(x.state)||!x.replacement_eligible)||x.state===select.value);
   for(const x of items){const row=el("article",undefined,"catalog-entry");row.append(el("strong",x.name),el("p",x.product_id+" · "+(labels[x.state]||"待核对")));if(x.has_asset_id&&!x.replacement_eligible)row.append(el("small","原素材ID关联尚待核实，不允许直接更换。","catalog-field-hint"));list.append(row);}
   if(!items.length)list.append(el("p","当前筛选没有记录。"));}
  select.onchange=render;out.append(select,list);render();
 }catch(e){if(dialog.open)out.textContent=detailError(e);}
});
function photoEditor(section,row){
 const box=el("div",undefined,"catalog-photo-editor");box.append(el("strong","更换正式出品图"),el("small","选择真实成品照片。图片先进入独立审核，批准发布后才关联中央商品；顾客菜单需另行正式发布。","catalog-field-hint"));
 if(!productPhotoReady){box.append(el("p","图片维护尚未接通正式存储及安全扫描，请联系总部。","small"));section.append(box);return;}
 const file=el("input");file.type="file";file.accept="image/jpeg,image/png,image/webp";file.setAttribute("aria-label","选择出品图");
 const current=el("img");current.className="catalog-photo-preview";current.alt="当前中央资料已登记的出品图";current.src="/api/v1/hq/catalog/product-photo/"+encodeURIComponent(row.id)+"/current";current.onerror=()=>current.replaceWith(el("p","当前未找到可核验的已批准图片。","small"));box.append(current);
 file.addEventListener("change",()=>{box.querySelector(".catalog-local-preview")?.remove();if(!file.files?.length||file.files[0].size>2800000||!["image/jpeg","image/png","image/webp"].includes(file.files[0].type))return;const img=el("img");img.className="catalog-photo-preview catalog-local-preview";img.alt="本次选择的本地图片（未上传）";const url=URL.createObjectURL(file.files[0]);img.onload=()=>URL.revokeObjectURL(url);img.onerror=()=>{URL.revokeObjectURL(url);img.remove();};img.src=url;file.after(img);});
 const reason=el("textarea");reason.rows=2;reason.maxLength=500;reason.placeholder="例如：更换为实际出品照片";reason.setAttribute("aria-label","图片修改原因");
 const action=el("button","检查并提交图片审核");action.type="button";action.onclick=run(async()=>{
  if(pending||recoveredRequest||workspacePreflight||window.BSVKnowledgeManager?.hasUnsaved()||hasUnsavedSale())throw Error("请先处理正在提交、制作或销售修改。中央资料区未提交输入仍会保留。");
  if(!file.files?.length||file.files[0].size>2800000)throw Error("请选择2.8MB以内的 JPG、PNG 或 WebP 图片。");
  if(reason.value.trim().length<8)throw Error("请说明实际图片修改原因，至少8个字。");
  const selectedFile=file.files[0],why=reason.value,version=active;
  if(!confirm("确认提交 "+row.name+" 的出品图？本次不会直接改变顾客酒单。"))return;
  const base64=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(",")[1]);reader.onerror=reject;reader.readAsDataURL(selectedFile);});
  if(selected?.id!==row.id||active!==version||!box.isConnected||workspacePreflight||window.BSVKnowledgeManager?.hasUnsaved()||hasUnsavedSale()||file.files[0]!==selectedFile||reason.value!==why)throw Error("商品页面或图片已改变，请重新核对后提交。");
  await submitOnce({record_id:row.id,baseline_sha256:version,reason:why,content_base64:base64},true,true);
 });
 box.append(el("label","选择图片"),file,el("small","JPG、PNG、WebP；最大2.8MB；系统去除原始图片元数据。","catalog-field-hint"),el("label","为什么更换？"),reason,action);section.append(box);
}
let workspaceSeq=0,workspaceProgressSeq=0,workspacePublicSeq=0,workspaceSale=null,workspaceReceipts=[],workspaceProduct=null;
const workspaceTerminal=new Set(["RAW_REVISION_ACTIVE","SALE_ACTIVE","KNOWLEDGE_ACTIVE","REJECTED","IDEMPOTENT_NOOP"]);
async function workspaceProgress(){
 const id=selected?.id,source=active,n=++workspaceProgressSeq,out=$("workspaceProgress");
 if(!id||!["C","P","K"].includes(id[0]))return;
 out.replaceChildren(el("h4","本商品审批与生效进度"),el("p","正在核对实际审批记录…","catalog-field-hint"));
 try{
  const d=await call("/product-workflow?"+new URLSearchParams({record_id:id}));
  if(n!==workspaceProgressSeq||selected?.id!==id||active!==source)return;
  if(d.active_sha256!==source){out.replaceChildren(el("h4","中央版本已更新"),el("p","点击“核对最新版本”，保留未提交输入并比较最新资料。","catalog-field-hint"));return;}
  out.replaceChildren(el("h4","本商品审批与生效进度"));
  for(const x of d.items.slice(0,12)){const line=el("p",x.channel+" · "+(statusLabels[x.status]||({KNOWLEDGE_ACTIVE:"制作版本已登记"}[x.status])||"待核对"),"catalog-field-hint");line.title=x.id;out.append(line);}
  if(!d.items.length)out.append(el("p","当前未找到本商品的审批记录。历史营业参考资料不等于已核准资料。","catalog-field-hint"));
  if(d.items.some(x=>["资料","图片","顾客文案"].includes(x.channel)&&!workspaceTerminal.has(x.status)))out.append(el("p","中央资料类修改需依次处理：先完成现有审批，再核对最新版本，继续提交其余输入。","catalog-field-hint"));
  out.append(workspaceButton("刷新本商品审批状态","不会重置本页未提交输入",workspaceProgress));
 }catch(e){if(n===workspaceProgressSeq&&selected?.id===id)out.replaceChildren(el("h4","审批进度暂不可核验"),el("p",detailError(e),"catalog-field-hint"));}
}
function requestSaleReason(title,description){
 return new Promise(resolve=>{
  const dialog=el("dialog",undefined,"workspace-sale-dialog");dialog.setAttribute("aria-labelledby","workspaceSaleDialogTitle");
  const heading=el("h2",title);heading.id="workspaceSaleDialogTitle";
  const label=el("label","为什么调整销售？");const reason=el("textarea");reason.id="workspaceSaleReason";reason.rows=3;reason.maxLength=500;reason.required=true;reason.minLength=8;label.htmlFor=reason.id;
  const form=el("form"),help=el("p","写明实际原因（至少8个字）。审核发布前不会改变顾客价格。","catalog-field-hint"),error=el("p",undefined,"catalog-field-hint");error.setAttribute("role","status");
  const cancel=el("button","取消","secondary");cancel.type="button";const submit=el("button","提交销售审批");submit.type="submit";
  form.append(heading,el("p",description),label,help,reason,error,cancel,submit);dialog.append(form);document.body.append(dialog);
  let value=null;cancel.onclick=()=>dialog.close();form.onsubmit=e=>{e.preventDefault();if(reason.value.trim().length<8){error.textContent="请填写至少8个字的实际理由。";reason.focus();return;}value=reason.value.trim();dialog.close();};
  dialog.addEventListener("close",()=>{dialog.remove();resolve(value);},{once:true});dialog.showModal();reason.focus();
 });
}
async function checkWorkspacePublic(){
 const id=selected?.id,source=active,n=++workspacePublicSeq,out=$("workspacePublicResult");
 if(!id||!["C","K"].includes(id[0]))return;
 out.replaceChildren(el("p","正在读取顾客正式HTTPS酒单…","catalog-field-hint"));
 try{const d=await call("/product-public-readback?"+new URLSearchParams({record_id:id}));if(n!==workspacePublicSeq||selected?.id!==id||active!==source)return;
  out.replaceChildren(el("p","实际HTTPS回读 · "+(d.observed_at||"本次查询"),"catalog-field-hint"));
  if(!d.item){out.append(el("p","本次顾客酒单中未找到该商品；不据此判断其他销售渠道。"));return;}
  const item=d.item;out.append(el("strong",item.name||id));
  if(item.reference_price?.amount!==undefined&&item.reference_price?.amount!==null)out.append(el("p",(id.startsWith("K")?"公开套餐参考金额：":"公开酒单标注金额：")+String(item.reference_price.amount)+" "+String(item.reference_price.currency||"")));
  for(const [k,label] of [["public_flavor","对客风味"],["flavor","风味"],["story","商品介绍"],["description","套餐介绍"]])if(item[k])out.append(el("strong",label),el("p",item[k]));
  out.append(el("p",item.photo?"酒单已包含图片引用；图片实际可访问性须独立核验。":"酒单无图片引用。","catalog-field-hint"));
  out.append(el("p","此处只证明本次公开JSON返回内容，不等于POS价格或所有平台都已同步。","catalog-field-hint"));
 }catch(e){if(n===workspacePublicSeq&&selected?.id===id)out.replaceChildren(el("p","顾客实际酒单暂不可核验："+detailError(e),"catalog-field-hint"));}
}
function workspaceButton(title,help,fn){const b=el("button",undefined,"secondary workspace-task");b.type="button";b.append(el("strong",title),el("small",help));b.onclick=run(fn);return b;}
function openWorkspaceGroup(group,key){
 if(pending||recoveredRequest)throw Error("先核对上一笔提交。");
 if(window.BSVKnowledgeManager?.closeForWorkspace?.()===false)return;
 const tab=[...$("editSections").querySelectorAll("button")].find(b=>b.dataset.group===group);
 if(!tab){say("当前商品或权限未开放此项维护。",true);return;}
 showGroup(group);
 const target=key?document.getElementById("field-"+key):$("fields").querySelector(".catalog-field-group:not([hidden])");
 const fallback=target||$("fields").querySelector(".catalog-field-group:not([hidden])");if(fallback){fallback.scrollIntoView({block:"nearest"});if(target&&key)target.focus({preventScroll:true});}
}
function workspaceReceipt(text){workspaceReceipts.unshift(text);workspaceReceipts=workspaceReceipts.slice(0,8);$("workspaceReceipt").replaceChildren(el("strong","本页提交记录（不代表正式生效）"),...workspaceReceipts.map(v=>el("p",v,"catalog-field-hint")));}
async function workspaceFacts(){
 const row=selected,source=active,n=++workspaceSeq;
 workspaceSale=null;const out=$("workspaceFacts"),links=$("workspaceLinks");
 if(!row||!["C","P","K"].includes(row.id[0]))return;
 out.replaceChildren();links.replaceChildren(el("p","正在核对正式套餐关联…","catalog-field-hint"));
 const facts=el("div",undefined,"workspace-facts");out.append(facts);
 const add=(title,value,help)=>{const b=el("div");b.append(el("small",title),el("strong",value),el("small",help));facts.append(b);return b;};
 if(row.id.startsWith("C")){
  add("中央标注售价",row.fields["标注售价"]?"¥"+row.fields["标注售价"]:"尚未填写","中央资料金额；不是已核准成交价。");
  const sale=add("当前核准销售价","正在核对…","以正式销售版本为准，不等于已核验公网显示。");
  if(caps.sale){try{const d=await call("/sales");if(n!==workspaceSeq||selected?.id!==row.id||active!==source)return;
   if(d.raw_sha256!==source)throw Error("商品版本已更新，请核对最新版本。");
   const item=d.items.find(x=>x.id===row.id);
   if(!item)throw Error("未找到该商品销售记录");
   workspaceSale={data:d,item,source};
   sale.querySelector("strong").textContent=!d.sale_release_id?"销售尚未接管":item.listed&&Number.isInteger(item.approved_price_cents)?"¥"+(item.approved_price_cents/100).toFixed(2):item.listed?"售价未返回":"未在售";
   sale.lastChild.textContent=d.pending_release_id?"另有销售发布进行中。":item.changed?"中央资料已变化，须重新核准销售。":"销售快照已读取；顾客菜单需实际回读。";
   if(caps.draft&&d.sale_release_id&&!d.pending_release_id){
    const actions=el("div",undefined,"workspace-sale-actions");
    const otherChanged=d.items.some(x=>x.id!==row.id&&x.listed&&x.changed);
    if(otherChanged)actions.append(el("p","其他在售商品也发生变化，须由总部使用批量销售复核，不能只提交本款。","catalog-field-hint"));
    else for(const [action,label] of [["LIST",item.listed?"重新核准本款销售":"申请本款上架"],["UNLIST","申请本款下架"]]){
     if(action==="UNLIST"&&!item.listed||action==="LIST"&&!(Number.isInteger(item.price_cents)&&item.price_cents>0))continue;
     const b=workspaceButton(label,action==="LIST"?"核准中央名称与价格，正式发布后同步销售端。":"正式审核发布后停止本款销售。",async()=>{
      if(pending||recoveredRequest||hasUnsaved()||hasUnsavedSale())throw Error("请先处理当前尚未提交的修改。");
      if(selected?.id!==row.id||active!==source||workspaceSale?.item.id!==row.id)throw Error("商品版本已变，请重新核对。");
      const reason=await requestSaleReason(row.name+" · "+label,action==="LIST"?"中央已登记售价 "+(item.price_cents/100).toFixed(2)+" 元；核准并正式发布后同步POS与顾客酒单。":"正式审核发布后停止该商品的销售。");
      if(reason===null)return;
      const latest=await call("/sales");
      if(selected?.id!==row.id||active!==source||hasUnsaved()||hasUnsavedSale()||pending||recoveredRequest||latest.raw_sha256!==source||latest.sale_release_id!==d.sale_release_id||latest.pending_release_id||latest.items.some(x=>x.id!==row.id&&x.listed&&x.changed)||JSON.stringify(latest.items.find(x=>x.id===row.id))!==JSON.stringify(item))throw Error("销售状态已改变，请核对最新版本。");
      await submitOnce({kind:"sale",domain:"C",baseline_sha256:source,fields:{[row.id]:action},reason:reason.trim()},false,true);
     });actions.append(b);
    }out.append(actions);
   }
  }catch(e){if(n!==workspaceSeq||selected?.id!==row.id)return;sale.querySelector("strong").textContent="暂不可核验";sale.lastChild.textContent=detailError(e);}}else sale.querySelector("strong").textContent="无销售查询权限";
 }else add("商品类型",row.id.startsWith("K")?"套餐":"预调半成品",row.id.startsWith("K")?"套餐参考价不是成交价。":"半成品不自动成为顾客在售商品。");
 try{const data=await call("/product-links?"+new URLSearchParams({record_id:row.id}));if(n!==workspaceSeq||selected?.id!==row.id||active!==source)return;
  if(data.active_sha256!==source)throw Error("中央资料已更新，请核对最新版本。");
  links.replaceChildren(el("h4",row.id.startsWith("K")?"本套餐的结构化关联":"本商品被哪些套餐引用"),el("p","只显示正式主库登记的固定ID关联；不代表套餐已核准销售。修改成品售价不会自动改变套餐价或权益。","catalog-field-hint"));
  for(const item of data.items){const b=el("div",undefined,"workspace-link");b.append(el("strong",item.name+" · "+item.bundle_id),el("p",[item.slot_name,item.quantity?"数量："+item.quantity:"",item.candidate_id].filter(Boolean).join(" · "),"catalog-field-hint"));const target=row.id.startsWith("K")?item.candidate_id:item.bundle_id;if(typeof target==="string"&&/^[CPK]\d{6}$/.test(target)&&target!==row.id)b.append(workspaceButton("打开关联商品 "+target,"按永久编号进入同一维护工作台",()=>openLinkedProduct(target)));links.append(b);}
  if(!data.items.length)links.append(el("p","当前正式主库没有登记结构化关联；文字套餐可能仍包含本商品，请核对。","catalog-field-hint"));
  if(data.unresolved_slots)links.append(el("p","当前范围有 "+data.unresolved_slots+" 个未能核实的候选关联槽位。","catalog-field-hint"));
 }catch(e){if(n===workspaceSeq&&selected?.id===row.id)links.replaceChildren(el("p","套餐关联暂不可核验："+detailError(e),"catalog-field-hint"));}
}
function renderWorkspace(){
 const id=selected?.id,visible=$("kind").value==="edit"&&Boolean(id&&["C","P","K"].includes(id[0]));$("productWorkspace").hidden=!visible;workspaceSeq++;workspaceProgressSeq++;workspacePublicSeq++;workspaceSale=null;$("workspacePublicResult").replaceChildren();
 if(id!==workspaceProduct){workspaceProduct=id;workspaceReceipts=[];$("workspaceReceipt").replaceChildren();}
 if(!visible)return;
 $("productWorkspaceTitle").textContent=selected.name+" · 一站式维护";$("productWorkspaceId").textContent="永久编号 "+id+" · 在本页维护同一款商品，按实际权限提交各渠道审核。";
 const tasks=$("workspaceTasks");tasks.replaceChildren();
 const groups=new Set([...$("editSections").querySelectorAll("button")].map(b=>b.dataset.group));
 for(const [group,title,help,key] of [["公共信息","名称与出品图","两端共用名称、分类和已批准图片"],["销售与供应",id.startsWith("C")?"价格与销售":id.startsWith("K")?"套餐参考价格":"供货与储存",id.startsWith("C")?"修改标注售价；核准后影响顾客及POS":id.startsWith("K")?"查看或维护已开放的参考资料，不等于成交价":"维护包装、保质期及储存资料",id.startsWith("C")?"标注售价":null],["顾客菜单资料","顾客介绍","顾客看到的故事、风味和文案"],["套餐组成","套餐资料","核对包含内容及已登记关联"]]){
  if(groups.has(group))tasks.append(workspaceButton(title,help,()=>openWorkspaceGroup(group,key)));
 }
 if(!id.startsWith("K"))tasks.append(workspaceButton("员工制作与门店位置","标准做法、预调及本店物料位置",()=>{if(pending||recoveredRequest)throw Error("先核对上一笔提交。");if(!window.BSVKnowledgeManager?.openForWorkspace)throw Error("制作知识编辑器未接通，请联系总部。");window.BSVKnowledgeManager.openForWorkspace("standard");$("knowledgeMount").scrollIntoView({block:"nearest"});}));
 tasks.append(workspaceButton("本商品资料及销售审批","只查看本款商品的资料、图片与销售审批；返回本页继续编辑",async()=>{if(window.BSVKnowledgeManager?.hasPending())throw Error("请先核对制作提交。");workspaceApprovalProduct=id;showPane("approvals");await drafts();}));
 if(!id.startsWith("K"))tasks.append(workspaceButton("本商品制作审批","核对标准做法、位置及预调审核记录",()=>{if(pending||recoveredRequest)throw Error("请先核对上一笔提交。");window.BSVKnowledgeManager?.openForWorkspace?.("queue");$("knowledgeMount").scrollIntoView({block:"nearest"});}));
 $("workspacePublic").hidden=id.startsWith("P");$("workspacePublicCheck").onclick=run(checkWorkspacePublic);
 $("workspaceRefresh").onclick=run(async()=>{if(pending||recoveredRequest)throw Error("先核对上一笔提交。");if(photoUnsaved())throw Error("请先提交或取消所选图片，再刷新版本。");await recoverBaseline();});
 workspaceFacts();workspaceProgress();
}
function renderEdit(){
 const kind=$("kind").value,domain=$("domain").value,readOnly=domain==="T";
 $("record").value=kind==="create"?"":selected?.id||"";
 $("autoIdNote").hidden=kind!=="create";
 $("recordMeta").hidden=kind==="create"||!selected;
 $("recordDisplay").textContent=kind==="create"?"":selected?.id||"";
 $("newBtn").textContent="＋ 新增"+(domain==="C"?"产品":labels[domain]);
 $("editorMode").textContent=kind==="create"?"新增资料 · 未生效":kind==="retire"?"停用申请 · 保留历史":"编辑现有资料";
 $("retireAction").hidden=kind!=="edit"||!selected||!caps.draft||readOnly;
 $("editTitle").textContent=kind==="create"?"新增 "+labels[domain]:selected?.name||"选择资料";
 $("fields").replaceChildren();$("editSections").replaceChildren();$("fieldFeedback").textContent="";upmPreviewSeq++;$("upmPreviewResult").replaceChildren();$("upmGuide").hidden=true;$("upmPreview").hidden=true;
 const editable=Boolean(active&&caps.draft&&allowedFields.length&&!readOnly);
 $("createAvailability").textContent=!editable?"当前类别未开放编辑或缺少相应权限。":!entryReadiness.id_ready?"系统编号未就绪，暂不能新增。无需手填编号。":"新增由系统分配永久编号，资料审核并发布后才生效。";
 $("editStatus").textContent=kind==="retire"?"退役只登记申请，不直接删除历史记录或自动下架。":editable?"修改字段后提交审核；资料和销售状态独立。":"当前仅可查看已授权资料。";
 $("editActions").hidden=!editable||(!selected&&kind!=="create");
 $("kind").disabled=!editable;
 if(kind!=="retire"){
  const entries=kind==="create"?allowedFields.map(k=>[k,""]):Object.entries(selected?.fields||{});
  const sections=new Map();
  for(const [k,v] of entries){if(forbidden.has(k)&&!allowedFields.includes(k)&&domain!=="T")continue;const title=groupFor(k);if(!sections.has(title)){const fieldset=el("fieldset");fieldset.className="catalog-field-group";fieldset.dataset.group=title;fieldset.append(el("legend",title));sections.set(title,fieldset);}
   const section=sections.get(title),label=el("label",fieldName(k));
   if(!editable||!allowedFields.includes(k)||k==="成品图文件名"){const value=el("p",String(v??"未填写"));value.className="catalog-read-value";section.append(el("strong",k),value,el("small",k==="成品图文件名"?"图片文件由正式资产流程管理，不需要手填文件名。":"当前为只读资料，无需填写。","catalog-field-hint"));if(k==="成品图文件名"&&kind==="edit"&&domain==="C"&&editable&&selected)photoEditor(section,selected);continue;}
   const long=/配方|步骤|文案|故事|说明|内容|条件/.test(k),input=el(long?"textarea":"input");if(long)input.rows=4;else input.type="text";input.maxLength=4000;input.dataset.field=k;input.value=v??"";input.dataset.original=input.value;input.id="field-"+k;label.htmlFor=input.id;const required=kind==="create"&&[requiredNames[domain],...(requiredExtra[domain]||[])].includes(k);if(required){label.append(el("span"," 必填","catalog-required"));input.setAttribute("aria-required","true");}const hint=el("small",fieldHint(k));hint.className="catalog-field-hint";hint.id="hint-"+k;label.append(hint);input.setAttribute("aria-label",fieldName(k));input.setAttribute("aria-describedby",hint.id);if(/售价|投料数量/.test(k))input.inputMode="decimal";
   const domains=referenceDomains(domain,k);if(domains)section.append(makeReference(label,input,domains));else{label.append(input);section.append(label);}
  }
  for(const [title] of groups)if(sections.has(title)){const b=el("button",title);b.type="button";b.dataset.group=title;b.className="secondary";b.onclick=()=>showGroup(title);$("editSections").append(b);$("fields").append(sections.get(title));}
  if(sections.size)showGroup(sections.has(activeGroup)?activeGroup:sections.keys().next().value);
 }
 updateCount();
 $("submitEdit").disabled=!editable||(!selected&&kind!=="create");$("newBtn").disabled=!editable||!entryReadiness.id_ready;updateUpmGuide();
 renderWorkspace();
 document.dispatchEvent(new CustomEvent("bsv:catalog-selection",{detail:{productId:kind==="edit"&&selected&&["C","P","K"].includes(domain)?selected.id:null,name:selected?.name||""}}));
}
async function draft(scope="all"){
 if(photoUnsaved()){say("图片尚未提交，请先完成图片审核申请或清除图片及修改原因，再提交其他资料。",true);return;}
 if(window.BSVKnowledgeManager?.hasUnsaved()){say("请先提交或取消当前制作资料，再提交中央商品资料。",true);return;}
 const kind=$("kind").value,domain=$("domain").value,fields={};if(!active||!caps.draft)throw Error("需要资料编辑权限。");if(kind==="create"&&!entryReadiness.id_ready)throw new CatalogError("系统编号未就绪。",409,"ID_HISTORY_REQUIRED");
 for(const x of $("edit").querySelectorAll("[aria-invalid=true]"))x.removeAttribute("aria-invalid");$("fieldFeedback").textContent="";
 const inputs=[...$("fields").querySelectorAll("[data-field]")],get=k=>inputs.find(x=>x.dataset.field===k);
 if(kind==="create")for(const k of [requiredNames[domain],...(requiredExtra[domain]||[])]){const x=get(k);if(!x)throw Error("当前模板未开放必填项："+fieldName(k));if(!x.value.trim()){fieldIssue(x,"请先填写或选择"+fieldName(k)+"。");return;}}
 for(const x of inputs){const k=x.dataset.field,changed=x.value!==x.dataset.original;if(kind==="edit"&&["C","K"].includes(domain)&&scope!=="all"&&publicCopyFields.has(k)!==(scope==="copy"))continue;if(kind!=="create"&&changed&&!x.value.trim()){fieldIssue(x,"此项暂不能清空。请填新内容或恢复原值。");return;}
 if(x.value.trim()&&(kind==="create"||changed)){if(/^(标注售价|核准售价)$/.test(k)&&(!/^\d+(\.\d{1,2})?$/.test(x.value.trim())||Number(x.value)<=0)){fieldIssue(x,"请输入大于零、最多两位小数的人民币金额，例如 98.50。");return;}if(k==="投料数量"&&(!/^\d+(\.\d+)?$/.test(x.value.trim())||Number(x.value)<=0)){fieldIssue(x,"请输入大于零的实际用量，例如 30。");return;}if(k==="制作时长（秒）"&&(!/^\d+$/.test(x.value.trim())||!Number.isSafeInteger(Number(x.value)))){fieldIssue(x,"请输入非负整数秒，例如 30。");return;}fields[k]=x.value;}}
 if(kind==="edit"&&!Object.keys(fields).length){$("fieldFeedback").textContent="尚未修改，请先调整需要变更的内容。";return;}
 if(kind==="edit"&&["C","K"].includes(domain)&&scope!=="all"){for(const k of Object.keys(fields))if(publicCopyFields.has(k)!==(scope==="copy"))delete fields[k];if(!Object.keys(fields).length)return;}
 if(kind==="edit"&&["C","K"].includes(domain)&&Object.keys(fields).some(k=>publicCopyFields.has(k))&&Object.keys(fields).some(k=>!publicCopyFields.has(k))){
  const copyKeys=Object.keys(fields).filter(k=>publicCopyFields.has(k));const otherKeys=Object.keys(fields).filter(k=>!publicCopyFields.has(k));$("fieldFeedback").textContent="请先分开提交。对客文案："+copyKeys.map(fieldName).join("、")+"；其他资料："+otherKeys.map(fieldName).join("、")+"。输入仍保留；选择先提交哪一类，另一类不用重填。第一类正式生效后请核对最新版本再继续。";
  for(const [key,label] of [["other","先提交基础资料与售价"],["copy","先提交顾客文案"]]){const b=el("button",label,"secondary");b.type="button";b.onclick=run(()=>draft(key));$("fieldFeedback").append(b);}return;
 }
 if(Object.keys(fields).length>30){$("fieldFeedback").textContent="本次超过30项，请分成两次提交。";return;}
 const reason=$("reason");if(reason.value.trim().length<8){fieldIssue(reason,"请说明修改原因，至少8个字。");return;}
 reviewPayload={kind,baseline_sha256:active,domain,record_id:kind==="create"?"":selected?.id||"",fields,reason:reason.value};
 const out=$("editReviewChanges");out.replaceChildren(el("p",kind==="retire"?"仅登记退役申请，不自动下架。":"商品："+(selected?.name||fields[requiredNames[domain]]||labels[domain])));
 for(const [k,v] of Object.entries(fields)){const row=el("div");row.className="catalog-review-row";row.append(el("strong",fieldName(k)),el("p","原值："+String(get(k)?.dataset.original||"未填写")),el("p","新值："+v));out.append(row);}
 $("editReview").showModal();
}
$("editReviewBack").onclick=()=>{$("editReview").close();reviewPayload=null;};
$("editReviewConfirm").onclick=run(async()=>{if(!reviewPayload||pending)return;const payload=reviewPayload;reviewPayload=null;$("editReview").close();await submitOnce(payload,false,payload.kind==="edit"&&["C","P","K"].includes(payload.domain));});
$("editReview").addEventListener("cancel",()=>{reviewPayload=null;});
$("fields").addEventListener("input",e=>{if(e.target.matches("[data-field]")){e.target.removeAttribute("aria-invalid");$("fieldFeedback").textContent="";upmPreviewSeq++;$("upmPreviewResult").replaceChildren();updateCount();}});
$("backList").onclick=()=>{if(allowDiscard()){clearEditor();$("search").focus();}};
$("expandEdit").onclick=()=>{const open=document.querySelector(".catalog-work").classList.toggle("is-expanded");$("expandEdit").textContent=open?"恢复双栏":"扩大编辑区域";};
async function preview(){
 excel=null;$("submitExcel").disabled=true;$("diff").replaceChildren();
 const file=$("file").files[0];if(!file||!file.name.toLowerCase().endsWith(".xlsx"))throw Error("请选择.xlsx文件。");
 if(file.size>4*1024*1024)throw Error("文件超过当前4 MiB上限。");
 const d=await call("/preview","POST",file,true);
 if(d.baseline_sha256!==active||$("file").files[0]!==file)throw Error("活动版本或所选文件已改变，请重新预览。");
 excel={file,data:d};$("diff").append(el("h3",statusLabels[d.status]||d.status));
 for(const [key,label] of [["added","新增"],["modified","修改"],["pending_retire","待退役"],["formula_cells","公式变化"]]){
 const rows=d.changes[key]||[];$("diff").append(el("p",label+"："+rows.length));for(const x of rows.slice(0,50))$("diff").append(el("p",typeof x==="string"?x:x.sheet+" / "+x.record_id+" "+(x.changed_fields||[]).join("、")));
 if(rows.length>50)$("diff").append(el("p","仅展示前50条；总数如上。"));
 }
 renderCellReview($("diff"),d.changes.cell_review);
 $("submitExcel").disabled=!d.review_ready||d.status==="IDEMPOTENT_NOOP";say("预览完成，未写入商品主库。");
}
function renderCellReview(box,review){if(!review)return;box.append(el("h3","逐格差异 · "+review.total+"处"));for(const x of review.cells||[]){box.append(el("p",x.address+" · "+x.field+"： "+String(x.before??"空")+" → "+String(x.after??"空")+(x.formula_cache?"（公式缓存，未验证计算）":"")));}if(review.blocked_count){box.append(el("p","受保护或未登记变更："+review.blocked_count));for(const x of review.blocked||[])box.append(el("p",x));}if(review.truncated)box.append(el("p","超过单次300处可完整审核上限，请拆分批次。"));}
function approvalAction(x){
 if(x.status==="PENDING_REVIEW"){return caps.review&&x.created_by!==actor&&(x.kind!=="sale"||caps.sale)?"审核本次变更":"等待另一位授权管理者审核";}
 if(x.status==="REVIEWED_NOT_PUBLISHED"){
  if(x.kind==="retire")return "退役执行尚未接通，不会自动删除或下架";
  if(x.reviewed_by!==actor)return "等待原审核人继续";
  if(["edit","excel","create"].includes(x.kind))return caps.review?"检查资料并准备生效":"等待授权审核人";
  return caps.release?"确认是否生效":"等待发布权限";
 }
 if(x.status==="VERIFIED_PACKAGE_NOT_PUBLISHED")return caps.release&&x.reviewed_by===actor?"确认资料生效":"等待授权审核人发布";
 if(x.status==="RELEASE_REQUESTED")return "等待系统完成发布，勿重复提交";
 if(x.status==="RELEASE_BLOCKED"||x.status==="RELEASE_RECONCILIATION_REQUIRED")return "需要核对发布记录，暂勿重试";
 return "";
}
const finalStates=new Set(["RAW_REVISION_ACTIVE","SALE_ACTIVE","REJECTED","IDEMPOTENT_NOOP"]);
let draftView="active",cachedDrafts=[];
let draftReadSeq=0;
async function drafts(){
 const id=workspaceApprovalProduct,n=++draftReadSeq;
 const d=await call("/drafts"+(id?"?"+new URLSearchParams({record_id:id}):""));if(n!==draftReadSeq||id!==workspaceApprovalProduct)return;cachedDrafts=d.items||[];renderDrafts();
}
$("workspaceApprovalBack").onclick=()=>{if(selected?.id!==workspaceApprovalProduct){say("请返回商品列表重新选择。",true);return;}showPane("products");setEditing(true);};
$("workspaceApprovalAll").onclick=run(async()=>{workspaceApprovalProduct=null;await drafts();});
function renderDrafts(){
 $("workspaceApprovalContext").hidden=!workspaceApprovalProduct;$("workspaceApprovalName").textContent=workspaceApprovalProduct?"当前只查看："+(selected?.id===workspaceApprovalProduct?selected.name:workspaceApprovalProduct)+" · "+workspaceApprovalProduct:"";
 const all=cachedDrafts;const filtered=all.filter(x=>draftView==="history"?finalStates.has(x.status):!finalStates.has(x.status));
 const own=x=>approvalAction(x).startsWith("审核本次")||approvalAction(x).startsWith("检查资料")||approvalAction(x).startsWith("确认");
 filtered.sort((a,b)=>Number(own(b))-Number(own(a)));
 $("drafts").replaceChildren();$("draftSummary").textContent="进行中 "+all.filter(x=>!finalStates.has(x.status)).length+" 项 · 历史 "+all.filter(x=>finalStates.has(x.status)).length+" 项";
 for(const x of filtered){const box=el("div");box.className="catalog-entry";const subject=x.kind==="sale"?Object.keys(x.fields||{}).length+" 款商品":x.fields?.["商品名称"]||x.fields?.["套餐名称"]||x.fields?.["半成品名称"]||kindLabels[x.kind]||"资料变更";
 box.append(el("strong",subject+" · "+(statusLabels[x.status]||x.status)),el("p",x.reason));
 if(x.managed_photo){const image=el("img");image.src="/api/v1/hq/catalog/drafts/"+encodeURIComponent(x.id)+"/photo";image.alt="本次待审核出品图";image.className="catalog-photo-preview";image.loading="lazy";image.onerror=()=>image.replaceWith(el("p","图片暂不可核验，请不要审核通过。","small"));box.append(el("p","商品出品图 · "+x.record_id),image,el("small","此处为本次提交的图片，不代表已正式发布。","catalog-field-hint"));}
 const action=approvalAction(x);if(action)box.append(el("p","下一步："+action,"small"));
 const copyOnly=x.kind==="edit"&&["C","K"].includes(x.domain)&&Object.keys(x.fields||{}).length>0&&Object.keys(x.fields||{}).every(k=>publicCopyFields.has(k));
 if(copyOnly)box.append(el("p",x.status==="RAW_REVISION_ACTIVE"?"中央资料已生效；本记录不证明顾客酒单已更新，请核对独立菜单发布回执及实际酒单。":"本次为顾客文案变更；资料审核与顾客菜单发布是两个独立步骤。","small"));
 if(x.kind==="edit"&&x.domain==="C"&&x.status==="RAW_REVISION_ACTIVE"&&Object.keys(x.fields||{}).some(k=>["商品名称","英文名称","标注售价","销售系列","L1","L2","L3","L4","酒精属性"].includes(k))){
  box.append(el("p","中央共享资料已更新。若原商品在售，请刷新后在上下架页面核对差异，使用重新核准流程同步销售端；未获批准不自动发布。","small"));
  if(caps.sale&&caps.draft){const b=el("button",workspaceApprovalProduct?"返回本商品并核对最新价格":"查看销售复核");b.type="button";b.className="secondary";b.onclick=run(async()=>{if(workspaceApprovalProduct===x.record_id&&selected?.id===x.record_id){if(pending||photoUnsaved()||window.BSVKnowledgeManager?.hasUnsaved())throw Error("请先处理图片或制作资料中的未提交修改。");showPane("products");await recoverBaseline();return;}if(pending||hasUnsaved()||hasUnsavedSale()){say("先完成或取消其他未提交操作，再刷新销售版本。",true);return;}await refresh();if(!active||!caps.sale||!caps.draft)return;showPane("sales");$("saleSearch").value=x.record_id;renderSaleRows();});box.append(b);}
 }
 const meta=el("details");meta.append(el("summary","记录详情"),el("p","编号："+(x.record_id||x.id)),el("p","提交者："+x.created_by+" · "+x.created_at));box.append(meta);
 if(x.preview?.changes?.cell_review){const detail=el("details");detail.append(el("summary","查看完整逐格差异"));renderCellReview(detail,x.preview.changes.cell_review);box.append(detail);}
 if(x.fields)for(const [k,v] of Object.entries(x.fields)){const fact=x.sale_facts?.[k];box.append(el("p",fact?k+" · "+fact.name+" · "+(fact.price_cents===null?"无有效价格":"¥"+(fact.price_cents/100).toFixed(2))+" · "+(v==="LIST"?"上架":"下架"):k+"："+v));}
 if(x.status==="PENDING_REVIEW"&&caps.review&&x.created_by!==actor&&(x.kind!=="sale"||caps.sale)){let reason=el("textarea");reason.placeholder="审核理由（至少8字）";reason.maxLength=500;box.append(reason);
 for(const decision of ["approve","reject"]){let b=el("button",decision==="approve"?"审核通过（不发布）":"拒绝");b.type="button";b.onclick=run(async()=>{if(reason.value.trim().length<8)throw Error("请填写审核理由。");await call("/drafts/"+x.id+"/review","POST",{decision,reason:reason.value});say("审核已记录；未发布。");await drafts();});box.append(b);}}
 if(x.status==="REVIEWED_NOT_PUBLISHED"&&caps.review&&x.reviewed_by===actor&&["edit","excel","create"].includes(x.kind)){let b=el("button","生成待发布规范包");b.type="button";b.onclick=run(async()=>{await call("/drafts/"+x.id+"/prepare","POST",{});say("候选包已校验，尚未发布。");await drafts();});box.append(b);}
 if(caps.release&&x.reviewed_by===actor&&(x.status==="VERIFIED_PACKAGE_NOT_PUBLISHED"||(["rollback","sale"].includes(x.kind)&&x.status==="REVIEWED_NOT_PUBLISHED"))){let b=el("button",x.kind==="sale"?"确认发布至POS与顾客酒单":"申请资料生效（不自动上架）");b.type="button";b.onclick=run(async()=>{if(!confirm(x.kind==="sale"?"确认更新正式门店可售商品及顾客酒单？":"提交受控资料发布申请？销售版本暂不改变。"))return;await call("/drafts/"+x.id+"/release-request","POST",{});say("发布申请已登记，等待受控签名执行。");await drafts();});box.append(b);}
 if(x.package){meta.append(el("p","资料包版本："+x.package.archive_sha256));if(x.package.computed_changes?.length){const detail=el("details");detail.append(el("summary","重算结果："+x.package.computed_changes.length+"处"));renderCellReview(detail,{total:x.package.computed_changes.length,cells:x.package.computed_changes});box.append(detail);}}
 $("drafts").append(box);}
 if(!filtered.length)$("drafts").append(el("p",draftView==="history"?"暂无已完成记录。":"目前没有进行中的变更。"));
}
for(const button of document.querySelectorAll("[data-draft-view]"))button.onclick=()=>{draftView=button.dataset.draftView;for(const b of document.querySelectorAll("[data-draft-view]"))b.setAttribute("aria-pressed",String(b===button));renderDrafts();};
let priorDomain=$("domain").value,priorKind=$("kind").value,searchDelay=null,searchComposing=false;
function queueProductSearch(){clearTimeout(searchDelay);if(!active||pending||hasUnsaved()||searchComposing)return;searchDelay=setTimeout(()=>{if(!hasUnsaved()&&!pending){offset=0;run(records)();}},280);}
$("search").addEventListener("compositionstart",()=>{searchComposing=true;clearTimeout(searchDelay);});$("search").addEventListener("compositionend",()=>{searchComposing=false;queueProductSearch();});$("search").addEventListener("input",queueProductSearch);
$("refresh").onclick=run(refresh);$("domain").onchange=run(async()=>{if(!allowDiscard()){$("domain").value=priorDomain;return;}priorDomain=$("domain").value;offset=0;$("kind").value="edit";await records();});
$("searchBtn").onclick=run(async()=>{clearTimeout(searchDelay);if(!allowDiscard())return;offset=0;await records();});$("search").onkeydown=e=>{if(e.key==="Enter"){e.preventDefault();$("searchBtn").click();}};$("prev").onclick=run(async()=>{if(!allowDiscard())return;offset=Math.max(0,offset-100);await records();});$("next").onclick=run(async()=>{if(!allowDiscard())return;offset+=100;await records();});
$("newBtn").onclick=()=>{if(!active||!caps.draft||!allowedFields.length||$("domain").value==="T"||!entryReadiness.id_ready)return;if(!allowDiscard())return;selected=null;$("kind").value="create";defaultReason="新增"+labels[$("domain").value]+"资料，提交总部审核";$("reason").value=defaultReason;$("reasonPanel").open=false;priorKind="create";renderEdit();setEditing(true);$("editTitle").focus({preventScroll:true});if(window.matchMedia("(max-width:760px)").matches)$("edit").scrollIntoView({block:"start"});};$("kind").onfocus=()=>{priorKind=$("kind").value;};$("kind").onchange=()=>{if(!allowDiscard()){$("kind").value=priorKind;return;}$("reason").value="";priorKind=$("kind").value;renderEdit();};$("edit").onsubmit=run(draft);
$("retireAction").onclick=()=>{if(!selected||!caps.draft||!allowDiscard())return;$("kind").value="retire";defaultReason="";$("reason").value="";$("reasonPanel").open=true;renderEdit();$("reason").focus();};
window.addEventListener("beforeunload",e=>{if(workspacePreflight||pending||hasUnsaved()||hasUnsavedSale()){e.preventDefault();e.returnValue="";}});
$("preview").onclick=run(preview);$("file").onchange=()=>{excel=null;$("submitExcel").disabled=true;$("diff").replaceChildren();};
$("submitExcel").onclick=run(async()=>{if(!excel)throw Error("请先预览。");const {file,data}=excel;const d=await call("/excel-drafts?"+new URLSearchParams({sha:data.source_sha256,baseline:data.baseline_sha256}),"POST",file,true);$("submitExcel").disabled=true;say("Excel草稿已提交："+d.id+"；未发布。");await drafts();});
$("loadDrafts").onclick=run(drafts);$("loadVersions").onclick=run(async()=>{const d=await call("/versions");$("versions").replaceChildren();for(const x of d.items){const b=el("button",x.sha256+" · "+x.imported_at);b.type="button";b.className="catalog-record secondary";b.disabled=x.sha256===active;b.onclick=()=>{$("targetSha").value=x.sha256;$("rollbackReason").focus();};$("versions").append(b);}});$("rollback").onsubmit=run(async()=>{await call("/drafts","POST",{kind:"rollback",baseline_sha256:active,record_id:$("targetSha").value,reason:$("rollbackReason").value});say("恢复申请已提交；未切换活动版本。");await drafts();});
function renderSaleSelection(){
 const out=$("saleSelection");out.replaceChildren();
 for(const [id,action] of [["saleList","上架"],["saleUnlist","下架"]])for(const key of tokens(id)){const item=saleItems.find(x=>x.id===key);const b=el("button",(action==="上架"&&item?.listed&&item?.changed?"重新核准":action)+" · "+(item?.name||key)+" · 移除");b.type="button";b.className="catalog-selection secondary";b.onclick=()=>{$(id).value=tokens(id).filter(x=>x!==key).join(" ");renderSaleSelection();renderSaleRows();};out.append(b);}
 const count=tokens("saleList").length+tokens("saleUnlist").length;
 if(!count)out.append(el("p","请从上方商品列表选择操作。"));
 $("saleSubmit").disabled=!saleReady||!count||!active||!caps.sale||!caps.draft;
}
function renderSaleRows(){
 const term=$("saleSearch").value.trim().toLocaleLowerCase();const rows=$("saleRows");rows.replaceChildren();
 for(const x of saleItems.filter(x=>[x.name,x.id].some(v=>String(v||"").toLocaleLowerCase().includes(term)))){
  const line=el("div");line.className="catalog-sale-row";const info=el("div");info.append(el("strong",x.name),el("p",(x.price_cents===null?"未定价":"¥"+(x.price_cents/100).toFixed(2))+" · "+(x.changed?"原在售资料有变更":x.listed?"已上架":"未上架")));line.append(info);
  if(x.listed&&x.changed){const oldPrice=Number.isInteger(x.approved_price_cents)?"¥"+(x.approved_price_cents/100).toFixed(2):"原核准价格未返回";info.append(el("p","原核准："+(x.approved_name||"原核准名称未返回")+" · "+oldPrice,"small"));info.append(el("p","需确认本次资料变更；重新核准保留在售，不自动下架。","small"));}
  for(const [field,label] of [["saleList",x.listed?(x.changed?"重新核准":"保持在售"):"上架"],["saleUnlist","下架"]]){const b=el("button",label);b.type="button";b.className="secondary";b.disabled=!saleReady||(field==="saleList"&&x.price_cents===null);b.setAttribute("aria-pressed",String(tokens(field).includes(x.id)));b.onclick=()=>{const other=field==="saleList"?"saleUnlist":"saleList";$(other).value=tokens(other).filter(k=>k!==x.id).join(" ");$(field).value=[...new Set([...tokens(field),x.id])].join(" ");renderSaleSelection();renderSaleRows();};line.append(b);}rows.append(line);
 }
 if(!rows.children.length)rows.append(el("p","未找到匹配的商品。"));
}
async function sales(){
 saleReady=false;renderSaleSelection();const seq=++saleSeq,source=active;$("saleState").textContent="正在核验销售状态…";
 try{const d=await call("/sales");if(seq!==saleSeq||source!==active)return;if(d.raw_sha256!==active)throw Error("商品活动版本已更新，请刷新全部数据。");
 saleItems=d.items||[];saleReady=!d.pending_release_id;
 const changed=saleItems.filter(x=>x.listed&&x.changed).length;
 $("saleState").textContent=(d.sale_release_id?"已有批准的销售版本":"首次销售接管尚未完成")+(changed?" · "+changed+" 款在售资料已改变，需明确重新核准或下架":"")+(d.pending_release_id?" · 正在发布，请勿重复提交":"");
 renderSaleRows();renderSaleSelection();
 }catch(error){if(seq===saleSeq){saleReady=false;saleItems=[];$("saleRows").replaceChildren();$("saleState").textContent="销售状态暂不可用："+detailError(error);renderSaleSelection();}throw error;}
}
$("saleSearch").oninput=renderSaleRows;$("saleRefresh").onclick=run(sales);
$("saleForm").onsubmit=run(async()=>{if(!saleReady||!active||!caps.sale||!caps.draft)throw Error("销售状态尚未确认。");const fields={};for(const [id,action] of [["saleList","LIST"],["saleUnlist","UNLIST"]])for(const key of tokens(id)){if(fields[key])throw Error("同一商品动作冲突："+key);if(!saleItems.some(x=>x.id===key))throw Error("商品已不在当前销售资料中，请刷新。");fields[key]=action;}if(!Object.keys(fields).length)throw Error("请先选择商品");if($("saleReason").value.trim().length<8){$("saleReason").focus();throw Error("请说明上下架原因，至少8个字。");}if(!confirm("确认提交 "+Object.keys(fields).length+" 款商品的上下架审批？审核发布后才会影响顾客酒单。"))return;await submitOnce({kind:"sale",domain:"C",baseline_sha256:active,fields,reason:$("saleReason").value});});
run(refresh)();
