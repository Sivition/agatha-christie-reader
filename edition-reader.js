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
       if(/^[1-9]\d*$/.test(id)&&['fb2','epub'].includes(v?.format)&&v.file==='data/editions/'+id+'.'+v.format&&v?.rights==='owner-authorized'&&typeof v.source==='string'&&v.source.trim())index[id]=v;
     }
   }catch{}
 }
 const entry=f=>{const e=index[number(f)];return e&&e.format===format(f)?e:null;};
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

 // EPUB uses a ZIP container; read only its manifest, spine, and XHTML documents.
 async function fromEPUB(buffer){
   if(buffer.byteLength>maxBytes)throw Error('Файл слишком большой.');
   const v=new DataView(buffer), bytes=new Uint8Array(buffer);
   let end=-1;
   for(let p=bytes.length-22;p>=Math.max(0,bytes.length-65557);p--){
     if(v.getUint32(p,true)===0x06054b50&&p+22+v.getUint16(p+20,true)===bytes.length){end=p;break;}
   }
   if(end<0||v.getUint16(end+4,true)!==0||v.getUint16(end+6,true)!==0)throw Error('Некорректный архив EPUB.');
   const count=v.getUint16(end+10,true), map=new Map();
   if(count>10000)throw Error('Слишком много записей EPUB.');
   let p=v.getUint32(end+16,true);
   const decoder=new TextDecoder('utf-8',{fatal:true});
   for(let i=0;i<count;i++){
     if(p+46>end||v.getUint32(p,true)!==0x02014b50)throw Error('Некорректный каталог ZIP.');
     const n=v.getUint16(p+28,true),x=v.getUint16(p+30,true),c=v.getUint16(p+32,true);
     if(p+46+n+x+c>end)throw Error('Некорректный каталог ZIP.');
     const name=decoder.decode(bytes.slice(p+46,p+46+n));
     if(map.has(name))throw Error('Повторяющееся имя в EPUB.');
     map.set(name,{flags:v.getUint16(p+8,true),method:v.getUint16(p+10,true),compressed:v.getUint32(p+20,true),size:v.getUint32(p+24,true),offset:v.getUint32(p+42,true)});
     p+=46+n+x+c;
   }
   let total=0;
   async function get(name){
     const e=map.get(name);
     if(!e||e.flags&1||e.size>maxBytes||total+e.size>maxBytes)throw Error('Недоступная запись EPUB.');
     const p=e.offset;
     if(p+30>bytes.length||v.getUint32(p,true)!==0x04034b50)throw Error('Некорректная запись ZIP.');
     const start=p+30+v.getUint16(p+26,true)+v.getUint16(p+28,true);
     if(start+e.compressed>bytes.length)throw Error('Повреждённый архив EPUB.');
     let out=bytes.slice(start,start+e.compressed);
     if(e.method===8){
       if(!window.DecompressionStream)throw Error('Обновите Telegram для чтения EPUB.');
       const reader=new Blob([out]).stream().pipeThrough(new DecompressionStream('deflate-raw')).getReader();
       const chunks=[];let size=0;
       try{while(true){const {done,value}=await reader.read();if(done)break;size+=value.length;if(size>e.size||size>maxBytes)throw Error('Превышен размер EPUB.');chunks.push(value);}}
       catch(err){await reader.cancel();throw err;}
       out=new Uint8Array(size);let offset=0;for(const chunk of chunks){out.set(chunk,offset);offset+=chunk.length;}
     }else if(e.method!==0)throw Error('Неподдерживаемый метод ZIP.');
     if(out.length!==e.size)throw Error('Повреждённый EPUB.');
     total+=out.length;
     return decoder.decode(out);
   }
   const xml=s=>{if(/<!DOCTYPE|<!ENTITY/i.test(s))throw Error('Небезопасный XML.');const d=new DOMParser().parseFromString(s,'application/xml');if(d.getElementsByTagName('parsererror').length)throw Error('Некорректный XML EPUB.');return d;};
   const by=(d,n)=>[...d.getElementsByTagNameNS('*',n)];
   const root=by(xml(await get('META-INF/container.xml')),'rootfile')[0]?.getAttribute('full-path');
   if(!root)throw Error('Нет описания EPUB.');
   const opf=xml(await get(root)), manifest=new Map(by(opf,'item').map(e=>[e.getAttribute('id'),e]));
   const base=root.split('/').slice(0,-1).join('/');
   function path(href){
     if(!href||/^[a-z][a-z0-9+.-]*:|^\/\//i.test(href))throw Error('Внешняя запись EPUB.');
     const parts=(base+'/'+decodeURIComponent(href.split('#')[0])).split('/'),out=[];
     for(const part of parts){if(!part||part==='.')continue;if(part==='..'){if(!out.length)throw Error('Некорректный путь EPUB.');out.pop();}else out.push(part);}
     return out.join('/');
   }
   const lines=[];
   for(const itemref of by(opf,'itemref')){
     if(itemref.getAttribute('linear')==='no')continue;
     const item=manifest.get(itemref.getAttribute('idref'));
     if(!item||!['application/xhtml+xml','text/html'].includes(item.getAttribute('media-type')))continue;
     const html=await get(path(item.getAttribute('href')));
     // Parse detached XML; never attach arbitrary markup or load its resources.
     const clean=html.replace(/<!DOCTYPE[^>]*>/gi,'');
     const d=xml(clean),body=by(d,'body')[0];
     if(!body)continue;
     function walk(e){
       if(['script','style','svg','iframe','object','img','video','audio','nav'].includes(e.localName))return;
       if(['p','h1','h2','h3','h4','h5','h6','li','pre','blockquote'].includes(e.localName)){
         const t=e.textContent.trim();if(t)lines.push(t);return;
       }
       for(const child of e.childNodes){if(child.nodeType===3&&child.textContent.trim())lines.push(child.textContent.trim());else if(child.nodeType===1)walk(child);}
     }
     walk(body);
   }
   const text=lines.join('\n\n').trim();
   if(!text)throw Error('В EPUB нет читаемого текста.');
   return text;
 }
 async function parse(buffer,fmt){return fmt==='epub'?fromEPUB(buffer):fromFB2(buffer);}

 async function hosted(f){
   const e=entry(f);
   if(!e)throw Error('Текст пока не подключён.');
   const r=await fetch(e.file);
   if(!r.ok)throw Error('Не удалось загрузить издание.');
   if(Number(r.headers.get('content-length'))>maxBytes)throw Error('Файл слишком большой.');
   return parse(await r.arrayBuffer(),e.format);
 }
 function local(f){
   return new Promise((resolve,reject)=>{
     const input=document.createElement('input');
     input.type='file';input.accept=format(f)==='epub'?'.epub,application/epub+zip':'.fb2,application/x-fictionbook+xml,text/xml,application/xml';
     input.style.position='fixed';input.style.left='-10000px';document.body.append(input);
     input.addEventListener('cancel',()=>{input.remove();resolve(null)},{once:true});
     input.addEventListener('change',async()=>{
       const file=input.files?.[0];input.remove();
       if(!file){resolve(null);return;}
       try{
         const fmt=format(f);if(!file.name.toLowerCase().endsWith('.'+fmt))throw Error('Выберите файл '+fmt.toUpperCase()+'.');
         if(file.size>maxBytes)throw Error('Файл слишком большой.');
         const buffer=await file.arrayBuffer();const text=await parse(buffer,fmt);const digest=await crypto.subtle.digest('SHA-256',buffer);const key=[...new Uint8Array(digest)].map(x=>x.toString(16).padStart(2,'0')).join('');resolve({text,name:file.name,key});
       }catch(e){reject(e)}
     },{once:true});
     input.click();
   });
 }
 function download(f){const e=entry(f);if(!e)return false;const a=document.createElement('a');a.href=e.file;a.download=String(f.title||'book').replace(/\s*·\s*№\d+$/,'');document.body.append(a);a.click();a.remove();return true;}
 return {init,number,format,entry,hosted,local,fromFB2,fromEPUB,download};
})();
