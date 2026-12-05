'use strict';
const $=id=>document.getElementById(id);
const tg=window.Telegram?.WebApp;
const prefix='christie-reader-v1:';
function load(key,fallback){try{const v=localStorage.getItem(prefix+key);return v===null?fallback:JSON.parse(v)}catch{return fallback}}
function save(key,value){try{localStorage.setItem(prefix+key,JSON.stringify(value))}catch{}}
const names={all:'Доступно в канале',bibliography:'Полный каталог',collections:'Собрания и сборники',nonfiction:'Документальные книги',continuations:'Продолжения Пуаро',poirot:'Эркюль Пуаро',marple:'Мисс Марпл',tommy:'Томми и Таппенс',other:'Другие детективы',stories:'Рассказы и сборники',plays:'Пьесы',westmacott:'Мэри Уэстмакотт',audio:'Аудиокниги',favorites:'Избранное'};
names.read='Прочитанные';
let books=[],section='all',current=null,requestId=0,positionKey=null;
const er=window.EditionReader;
let favorites=new Set((Array.isArray(load('favorites',[]))?load('favorites',[]):[]).map(Number));
let font=Math.max(14,Math.min(28,Number(load('font',18))||18));
let theme=load('theme','auto');
if(!['auto','light','dark'].includes(theme))theme='auto';
const media=window.matchMedia('(prefers-color-scheme: dark)');
function applyTheme(){document.documentElement.dataset.theme=theme==='auto'?(tg?.colorScheme||(media.matches?'dark':'light')):theme;$('theme').setAttribute('aria-label','Тема: '+(theme==='auto'?'автоматическая':theme==='dark'?'тёмная':'светлая'));$('theme').title=$('theme').getAttribute('aria-label');document.documentElement.style.setProperty('--reader-size',font+'px')}
$('theme').addEventListener('click',()=>{theme=document.documentElement.dataset.theme==='dark'?'light':'dark';save('theme',theme);applyTheme()});
media.addEventListener?.('change',applyTheme);tg?.onEvent?.('themeChanged',applyTheme);applyTheme();tg?.ready?.();tg?.expand?.();
function node(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e}
function button(text,fn,cls){const e=node('button',text,cls);e.type='button';e.addEventListener('click',fn);return e}
function normalize(v){return String(v??'').toLocaleLowerCase('ru').replace(/ё/g,'е').replace(/[^\p{L}\p{N}]+/gu,' ').trim()}
function rightsConfirmed(b){return b.rights?.status==='verified'&&typeof b.rights?.source==='string'&&b.rights.source.trim().length>0}
function textAvailable(b){return b.available===true&&rightsConfirmed(b)&&typeof b.textPath==='string'&&/^data\/texts\/[0-9]+\.txt$/.test(b.textPath)}
function audioLinks(b){return Array.isArray(b.telegramAudio)?b.telegramAudio.filter(a=>typeof a.url==='string'&&/^https:\/\/t\.me\/books_AgKr\/[1-9][0-9]*$/i.test(a.url)):[]}
function telegramFiles(b){return Array.isArray(b.telegramFiles)?b.telegramFiles.filter(a=>typeof a.url==='string'&&/^https:\/\/t\.me\/books_AgKr\/[1-9][0-9]*$/i.test(a.url)):[]}
function published(b){return textAvailable(b)||telegramFiles(b).length>0||audioLinks(b).length>0}
function openLink(url){if(/^https:\/\/t\.me\//.test(url)&&tg?.initData&&tg.openTelegramLink){tg.openTelegramLink(url);return}if(tg?.initData&&tg.openLink){tg.openLink(url);return}window.open(url,'_blank','noopener,noreferrer')}
function downloadEdition(a){if(!er?.download(a))openLink(a.url)}
function favButton(b){const e=button(favorites.has(b.id)?'★':'☆',()=>{if(favorites.has(b.id))favorites.delete(b.id);else favorites.add(b.id);save('favorites',[...favorites]);if(current){const on=favorites.has(b.id);e.textContent=on?'★':'☆';e.setAttribute('aria-pressed',String(on));e.setAttribute('aria-label',on?'Убрать из избранного':'Добавить в избранное')}else render()},'favorite');e.setAttribute('aria-pressed',String(favorites.has(b.id)));e.setAttribute('aria-label',favorites.has(b.id)?'Убрать из избранного':'Добавить в избранное');return e}
function changeRoute(params,replace=false){const url=new URL(location.href);url.searchParams.delete('book');url.searchParams.delete('section');for(const [k,v] of Object.entries(params))if(v!==undefined&&v!==null)url.searchParams.set(k,String(v));history[replace?'replaceState':'pushState']({},'',url)}
function render(){readingUI.refresh();const q=normalize($('search').value);const terms=q.split(' ').filter(Boolean);const visible=books.filter(b=>{const inSection=section==='bibliography'||(section==='all'?published(b):section==='favorites'?favorites.has(b.id):section==='read'?readingUI.ids.has(b.id):section==='audio'?audioLinks(b).length>0:published(b)&&b.category===section);const hay=normalize([b.title,b.original,b.year,names[b.category],...(Array.isArray(b.aliases)?b.aliases:[])].join(' '));return inSection&&terms.every(t=>hay.includes(t))}).sort((a,b)=>Number(published(b))-Number(published(a))||((a.year||9999)-(b.year||9999))||a.id-b.id);$('section-title').textContent=names[section];$('count').textContent=visible.length+' из '+(section==='bibliography'||section==='read'?books.length:books.filter(published).length);const grid=$('catalog');grid.replaceChildren();if(!visible.length){grid.append(node('p',section==='audio'?'Аудиозаписи не найдены.':section==='favorites'?'Добавьте книги в избранное, нажав на звёздочку.':'Произведения не найдены.','empty'));return}for(const b of visible){const card=node('article',undefined,'book-card'),top=node('div',undefined,'book-top');top.append(node('span',names[b.category]||'Произведение','book-category'),favButton(b));const actions=node('div',undefined,'book-actions');const files=telegramFiles(b),audio=audioLinks(b);if(files.length){actions.append(button('Читать',()=>openBook(b.id,true),'primary'));if(files.length===1)actions.append(button('Скачать',()=>downloadEdition(files[0])));}else if(textAvailable(b))actions.append(button('Читать',()=>openBook(b.id,true),'primary'));if(audio.length)actions.append(button(audio.length===1?'Слушать в Telegram':('Слушать · '+audio.length+' частей'),()=>audio.length===1?openLink(audio[0].url):openBook(b.id,true),'primary'));actions.append(button('О книге',()=>openBook(b.id,true)));card.append(top,node('h3',b.title),node('p',b.original,'original'),node('p',(b.year?b.year+' · ':'')+([files.length?files.length+' изд.':textAvailable(b)?'Текст':null,audio.length?audio.length+' аудио':null].filter(Boolean).join(' · ')||'Публикация пока не привязана'),'book-meta'),actions);if(readingUI.ids.has(b.id))top.prepend(node('span','Прочитано','reader-ui-read-marker'));grid.append(card)}}
function recordPosition(){readingUI.updateReader(current,Boolean(positionKey&&!$('reader-controls').hidden));if(current&&positionKey&&!$('reader-controls').hidden)save(positionKey,Math.max(0,window.scrollY))}
function showLibrary(next=section,push=false){recordPosition();requestId++;current=null;positionKey=null;section=Object.hasOwn(names,next)?next:'all';$('reader').hidden=true;$('library').hidden=false;$('book-text').replaceChildren();$('reader-controls').hidden=true;for(const e of $('sections').querySelectorAll('button[data-section]')){const active=e.dataset.section===section;e.classList.toggle('selected',active);e.setAttribute('aria-pressed',String(active))}if(push)changeRoute({section});tg?.BackButton?.hide?.();render();window.scrollTo({top:0,behavior:'instant'})}
async function openBook(id,push=false){const b=books.find(x=>x.id===Number(id));if(!b){showLibrary('all',false);$('catalog').prepend(node('p','Запрошенное произведение отсутствует в каталоге.','empty'));return}recordPosition();const ticket=++requestId;current=b;positionKey=null;readingUI.updateReader(null,false);$('library').hidden=true;$('reader').hidden=false;$('reader-controls').hidden=true;$('book-text').replaceChildren();const d=$('book-details');d.replaceChildren();const top=node('div',undefined,'book-top');top.append(node('span',names[b.category]||'Произведение','book-category'),favButton(b));d.append(top,node('h2',b.title),node('p',b.original,'original'),node('p',b.year?'Год первой публикации: '+b.year:'Издание из канала'));if(b.description)d.append(node('p',b.description));d.append(readingUI.mark(b.id));const actions=node('div',undefined,'book-actions');if(!published(b))actions.append(button('Официальный каталог',()=>openLink('https://www.agathachristie.com/stories')));for(const [i,a] of audioLinks(b).entries())actions.append(button(a.title||('Аудиозапись '+(i+1)),()=>openLink(a.url),'primary'));d.append(actions);const files=telegramFiles(b);if(files.length){const editions=node('section',undefined,'edition-list');editions.append(node('h3',files.length>1?'Выберите издание':'Электронная книга'));for(const a of files){const row=node('div',undefined,'edition-row'),label=node('p',a.title.replace(/\s*·\s*№\d+$/,'').replace(/\.fb2\b|\.epub\b/gi,''),'edition-name'),controls=node('div',undefined,'edition-buttons');const hosted=er?.entry(a);if(hosted)controls.append(button('Читать',()=>readEdition(b,a),'primary'));else if(['fb2','epub'].includes(er?.format(a)))controls.append(button('Читать файл',()=>readEdition(b,a,true),'primary'));else controls.append(button('Открыть файл',()=>openLink(a.url),'primary'));controls.append(button('Скачать '+(er?.format(a)||'файл').toUpperCase(),()=>downloadEdition(a)));row.append(label,controls);if(!hosted)row.append(node('small','Сначала скачайте файл из Telegram, затем выберите его через «Читать файл».','edition-note'));editions.append(row)}d.append(editions)}else if(!textAvailable(b)&&!audioLinks(b).length)d.append(node('p','Электронная книга пока не привязана к публикации канала.','original'));if(audioLinks(b).length)d.append(node('p','Аудиозаписи открываются в Telegram. Для прослушивания частей выбирайте их по порядку.','original'));if(push)changeRoute({book:b.id});tg?.BackButton?.show?.();window.scrollTo({top:0,behavior:'instant'});if(!textAvailable(b)){if(files.length===1&&er?.entry(files[0]))await readEdition(b,files[0]);return;} $('book-text').textContent='Загрузка текста…';try{const res=await fetch(b.textPath);if(!res.ok)throw Error('HTTP '+res.status);const text=await res.text();if(ticket!==requestId)return;positionKey='position:'+b.id;$('reader-editions').hidden=true;$('book-text').textContent=text;$('reader-controls').hidden=false;readingUI.updateReader(current,true);requestAnimationFrame(()=>{if(ticket===requestId)window.scrollTo(0,Math.max(0,Number(load(positionKey,0))||0))})}catch{if(ticket===requestId)$('book-text').textContent='Не удалось загрузить текст. Попробуйте позже.'}}

async function readEdition(b,a,local=false){
 if(current!==b||!er)return;
 recordPosition();
 const ticket=++requestId;
 positionKey=null;
 readingUI.updateReader(null,false);
 $('reader-controls').hidden=true;
 $('book-text').textContent=local?'Выберите скачанный файл книги…':'Загрузка книги…';
 try{
   const result=local?await er.local(a):await er.hosted(a);
   if(ticket!==requestId||current!==b)return;
   if(result===null){$('book-text').textContent='';return;}
   const text=local?result.text:result;
   positionKey='position:edition:'+er.number(a)+(local?':local:'+result.key:'');$('reader-editions').hidden=false;
   $('book-text').replaceChildren(node('h3',local?result.name:a.title.replace(/\s*·\s*№\d+$/,''),'reading-title'),node('div',text,'reading-body'));
   $('reader-controls').hidden=false;readingUI.updateReader(current,true);
   requestAnimationFrame(()=>{
     if(ticket!==requestId)return;
     const saved=load(positionKey,null);
     const top=$('reader-controls').getBoundingClientRect().top+window.scrollY;
     window.scrollTo({top:saved===null?top:Math.max(0,Number(saved)||0),behavior:'instant'});
   });
 }catch(e){if(ticket===requestId&&current===b)$('book-text').textContent='Не удалось открыть книгу. '+(e?.message||'Попробуйте ещё раз.')}
}

$('search').addEventListener('input',render);$('sections').addEventListener('click',e=>{const btn=e.target.closest('button[data-section]');if(btn)showLibrary(btn.dataset.section,true)});$('back').addEventListener('click',()=>showLibrary(section,true));
const readingBack=button('← Каталог',()=>showLibrary(section,true));readingBack.id='reader-back';$('reader-controls').prepend(readingBack);
const readingEditions=button('Издания',()=>{if(!current)return;recordPosition();requestId++;positionKey=null;$('reader-controls').hidden=true;$('book-text').replaceChildren();readingUI.updateReader(null,false);window.scrollTo({top:0,behavior:'instant'});});readingEditions.id='reader-editions';$('reader-controls').insertBefore(readingEditions,$('font-minus'));tg?.BackButton?.onClick?.(()=>showLibrary(section,true));$('font-minus').addEventListener('click',()=>{font=Math.max(14,font-1);save('font',font);applyTheme()});$('font-plus').addEventListener('click',()=>{font=Math.min(28,font+1);save('font',font);applyTheme()});let scrollTimer;window.addEventListener('scroll',()=>{clearTimeout(scrollTimer);scrollTimer=setTimeout(recordPosition,250)},{passive:true});window.addEventListener('pagehide',recordPosition);$('channel').addEventListener('click',e=>{e.preventDefault();openLink('https://t.me/books_AgKr')});
function route(initial=false){const p=new URLSearchParams(location.search);const start=initial?String(tg?.initDataUnsafe?.start_param||''):'';if(p.has('book'))return openBook(p.get('book'));if(p.has('section'))return showLibrary(p.get('section'));if(/^book_[0-9]+$/.test(start))return openBook(start.slice(5));if(/^section_[a-z]+$/.test(start))return showLibrary(start.slice(8));return showLibrary('all')}
window.addEventListener('popstate',()=>route());
async function init(){try{await er?.init();const res=await fetch('data/catalog.json',{cache:'no-cache'});if(!res.ok)throw Error('HTTP '+res.status);const data=await res.json();if(!Array.isArray(data))throw Error('Invalid catalog');const ids=new Set();for(const b of data){if(!Number.isInteger(b.id)||b.id<1||ids.has(b.id)||typeof b.title!=='string'||!b.title.trim()||typeof b.original!=='string'||!Object.hasOwn(names,b.category))throw Error('Invalid catalog entry');ids.add(b.id)}books=data.sort((a,b)=>(a.year||9999)-(b.year||9999)||a.id-b.id);route(true)}catch{$('catalog').replaceChildren(node('p','Не удалось загрузить каталог. Откройте приложение через HTTP/HTTPS, а не напрямую из файла.','empty'))}}
for(const [id,title] of [['collections','Собрания'],['nonfiction','Документальные'],['continuations','Продолжения Пуаро'],['bibliography','Полный каталог']]){if(!$('sections').querySelector('[data-section="'+id+'"]')){const b=node('button',title);b.dataset.section=id;$('sections').append(b)}}
$('sections').querySelector('[data-section="all"]').textContent='Доступно';
const readingUI=window.ReaderUI.create({
 document,load,save,intro:document.querySelector('#library .intro'),controls:$('reader-controls'),text:$('book-text'),
 books:()=>books,eligible:()=>books.filter(b=>textAvailable(b)||(rightsConfirmed(b)&&telegramFiles(b).some(a=>er?.canRead(a)&&er?.entry(a)))),
 isFiltered:()=>section==='read',onFilter:()=>showLibrary(section==='read'?'all':'read',true),onOpen:id=>openBook(id,true),
 onChanged:()=>{if(!$('library').hidden)render()},viewport:()=>window.innerHeight
});
window.addEventListener('resize',()=>readingUI.updateReader(current,Boolean(positionKey&&!$('reader-controls').hidden)));
init();
