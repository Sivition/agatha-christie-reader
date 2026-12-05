/* Shared reader-state module. No API calls, personal data or content loading. */
(function(root,factory){
  const api=factory();
  if(typeof module==="object"&&module.exports)module.exports=api;
  else root.ReaderUI=api;
})(typeof window==="undefined"?globalThis:window,function(){
  "use strict";
  function validIds(values){return new Set(Array.isArray(values)?values.filter(id=>Number.isSafeInteger(id)&&id>0):[])}
  function stats(books,ids){
    const unique=new Set(books.map(b=>b.id));
    const total=unique.size,read=[...unique].filter(id=>ids.has(id)).length;
    return {read,total,percent:total?Math.round(read*100/total):0};
  }
  function randomUnread(books,ids,random=Math.random){
    const pool=books.filter(b=>!ids.has(b.id));
    return pool.length?pool[Math.min(pool.length-1,Math.floor(random()*pool.length))]:null;
  }
  function progress(top,height,viewportHeight){
    if(![top,height,viewportHeight].every(Number.isFinite)||height<=0)return 0;
    return Math.max(0,Math.min(100,Math.round((viewportHeight-top)*100/height)));
  }
  function create(options){
    const {load,save,document:doc}=options;
    const ids=validIds(load("read-v1",[]));
    const el=(tag,cls,text)=>{const e=doc.createElement(tag);if(cls)e.className=cls;if(text)e.textContent=text;return e};
    const btn=(text,onClick,cls)=>{const e=el("button",cls,text);e.type="button";e.addEventListener("click",onClick);return e};
    const card=el("section","reader-ui-stats");
    card.hidden=true;
    card.setAttribute("aria-label","Моё чтение");
    const title=el("div");
    title.append(el("h2","","Моё чтение"));
    const count=el("p");title.append(count);
    const filter=btn("Прочитанные",()=>options.onFilter());
    filter.setAttribute("aria-pressed","false");
    const bar=el("progress");bar.max=100;bar.value=0;bar.setAttribute("aria-label","Прочитано произведений");
    card.append(title,filter,bar);
    options.intro.after(card);
    const actions=el("div","reader-ui-actions");
    const random=btn("Случайное непрочитанное",()=>{const book=randomUnread(options.eligible(),ids);if(book)options.onOpen(book.id);});
    random.disabled=true;actions.append(random);options.intro.append(actions);
    const readingProgress=el("progress","reader-ui-progress");readingProgress.max=100;readingProgress.value=0;readingProgress.setAttribute("aria-label","Позиция в тексте");
    options.controls.append(readingProgress);
    const finish=el("section","reader-ui-finish");finish.hidden=true;options.text.after(finish);
    let shown=null;
    function refresh(){
      const s=stats(options.books(),ids);
      count.textContent="Прочитано: "+s.read+" из "+s.total+" · "+s.percent+"%";
      bar.value=s.percent;card.hidden=s.total===0;
      filter.setAttribute("aria-pressed",String(options.isFiltered()));
      random.disabled=!options.eligible().some(b=>!ids.has(b.id));
    }
    function syncMark(e,id){
      e.textContent=ids.has(id)?"Прочитано · отменить":"Отметить прочитанным";
      e.setAttribute("aria-pressed",String(ids.has(id)));
    }
    function mark(id){
      const e=btn("",()=>{if(ids.has(id))ids.delete(id);else ids.add(id);save("read-v1",[...ids]);for(const markButton of doc.querySelectorAll("[data-reader-read-id]"))if(markButton.dataset.readerReadId===String(id))syncMark(markButton,id);refresh();options.onChanged(id);},"reader-ui-mark");
      e.dataset.readerReadId=String(id);syncMark(e,id);return e;
    }
    function updateReader(book,ready){
      const ok=Boolean(book&&ready);
      if(!ok){shown=null;finish.hidden=true;readingProgress.value=0;return;}
      if(shown!==book.id){shown=book.id;finish.replaceChildren(mark(book.id));}
      finish.hidden=false;
      const rect=options.text.getBoundingClientRect();
      readingProgress.value=progress(rect.top,rect.height,options.viewport());
    }
    return {ids,refresh,mark,updateReader};
  }
  return {validIds,stats,randomUnread,progress,create};
});
