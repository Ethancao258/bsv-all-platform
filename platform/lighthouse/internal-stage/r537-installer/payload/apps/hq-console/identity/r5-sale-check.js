;(()=>{
 const panel=document.querySelector('#productWorkspace'),key=document.querySelector('#productWorkspaceId');
 if(!panel||!key)return;
 const box=document.createElement('section'),button=document.createElement('button'),out=document.createElement('p');
 button.type='button';button.className='secondary';button.textContent='核对本商品售价与发布版本';
 out.setAttribute('role','status');box.append(button,out);panel.append(box);
 let seq=0;
 const current=()=>key.textContent.match(/\b[CKP]\d{6}\b/)?.[0];
 new MutationObserver(()=>{seq++;out.textContent='';button.disabled=false;box.hidden=!current()}).observe(key,{childList:true,subtree:true,characterData:true});
 button.onclick=async()=>{
   const id=current(),n=++seq;if(!id)return;
   const ok=()=>seq===n&&id===current()&&!panel.hidden;
   button.disabled=true;out.textContent='正在核对中央销售版本…';
   try{
     if(id[0]!=='C'){out.textContent='此项不在现场成品销售清单中。请核对独立套餐或预调规则。';return;}
     const r=await fetch('/api/v1/hq/catalog/sales',{credentials:'same-origin',cache:'no-store',headers:{Accept:'application/json'}});
     if(!ok())return;
     if(!r.ok){out.textContent=({401:'请重新登录',403:'请核对销售查看权限及模块开关'})[r.status]||'销售版本暂不可读';return;}
     const d=await r.json();if(!ok())return;
     const x=d.items.find(i=>i.id===id),money=v=>Number.isSafeInteger(v)&&v>0?'¥'+(v/100).toFixed(2):'未核准';
     const status=d.pending_release_id?'发布中，请勿重复提交':!d.sale_release_id?'尚无生效销售版本':d.raw_sha256!==d.sale_source_sha256?'资料版本已变化，请核对后再发布':!x?.listed?'未上架':x.changed?'在售价或名称待复核':'中央版本已核准';
     out.textContent=[id,status,'当前资料价 '+money(x?.price_cents),'批准价 '+money(x?.approved_price_cents),'销售版本 '+(d.sale_release_id||'无'),'各店是否可售以该店 POS 回读为准'].join(' · ');
   }catch{if(ok())out.textContent='核验失败，请检查网络后重试。';}finally{if(n===seq)button.disabled=false;}
 };
})();
