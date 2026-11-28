/* Edition reader: no external libraries, credentials or remote HTML. */
'use strict';
window.EditionReader=(()=>{
 const maxBytes=32*1024*1024;
 let index={};
 const number=f=>String(f?.url||'').match(/^https:\/\/t\.me\/books_AgKr\/([1-9]\d*)$/i)?.[1];
 const format=f=>String(f?.title||'').match(/\.(fb2|epub)\b/i)?.[1]?.toLowerCase()||'file';
 async function init(){
   try{
     const r=await fetch('data/editions/index.json',{cache:'no-cache'});
     if(!r.ok)return;
     const data=await r.json();
     if(!data||typeof data!=='object'||Array.isArray(data))return;
     for(const [id,v] of Object.entries(data)){
       if(/^[1-9]\d*$/.test(id)&&v?.text==='data/editions/'+id+'.json'&&v?.rights==='owner-authorized'&&typeof v.source==='string'&&v.source.trim())index[id]=v;
     }
   }catch{}
 }
 const entry=f=>index[number(f)]||null;
 function fromFB2(buffer){
   if(buffer.byteLength>maxBytes)throw Error('Файл слишком большой.');
   const bytes=new Uint8Array(buffer);
   let encoding='utf-8';
   if(bytes[0]===255&&bytes[1]===254)encoding='utf-16le';
   else if(bytes[0]===254&&bytes[1]===255)encoding='utf-16be';
   else{
     const head=new TextDecoder('windows-1252').decode(bytes.slice(0,512));
     const enc=head.match(/<\?xml[^>]*encoding\s*=\s*['"]([^'"]+)['"]/i)?.[1];
     if(enc)encoding=enc;
   }
   const xml=new TextDecoder(encoding,{fatal:true}).decode(bytes);
   if(/<!DOCTYPE|<!ENTITY/i.test(xml))throw Error('Небезопасный XML.');
   const doc=new DOMParser().parseFromString(xml,'application/xml');
   if(doc.getElementsByTagName('parsererror').length||doc.documentElement.localName!=='FictionBook')throw Error('Некорректный FB2.');
   const bodies=[...doc.documentElement.children].filter(x=>x.localName==='body');
   const lines=[];
   function walk(e){
     const n=e.localName;
     if(['binary','image','description'].includes(n))return;
     if(['p','v','subtitle','text-author'].includes(n)){const t=e.textContent.trim();if(t)lines.push(t);return;}
     if(n==='empty-line'){lines.push('');return;}
     for(const child of e.children)walk(child);
   }
   for(const body of bodies)walk(body);
   const text=lines.join('\n\n').trim();
   if(!text)throw Error('В файле нет читаемого текста.');
   return text;
 }
 async function hosted(f){
   const e=entry(f);
   if(!e)throw Error('Текст пока не подключён.');
   const r=await fetch(e.text,{cache:'no-cache'});
   if(!r.ok)throw Error('Не удалось загрузить издание.');
   const d=await r.json();
   if(String(d.id)!==number(f)||typeof d.text!=='string'||!d.text.trim()||d.text.length>maxBytes)throw Error('Неверные данные издания.');
   return d.text;
 }
 function local(f){
   return new Promise((resolve,reject)=>{
     const input=document.createElement('input');
     input.type='file';input.accept='.fb2,application/x-fictionbook+xml,text/xml,application/xml';
     input.style.position='fixed';input.style.left='-10000px';document.body.append(input);
     input.addEventListener('cancel',()=>{input.remove();resolve(null)},{once:true});
     input.addEventListener('change',async()=>{
       const file=input.files?.[0];input.remove();
       if(!file){resolve(null);return;}
       try{
         if(!/\.fb2$/i.test(file.name))throw Error('Выберите файл FB2.');
         if(file.size>maxBytes)throw Error('Файл слишком большой.');
         resolve(fromFB2(await file.arrayBuffer()));
       }catch(e){reject(e)}
     },{once:true});
     input.click();
   });
 }
 return {init,number,format,entry,hosted,local,fromFB2};
})();
