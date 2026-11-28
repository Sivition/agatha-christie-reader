'use strict';
const $=id=>document.getElementById(id);
const tg=window.Telegram?.WebApp;
const prefix='christie-reader-v1:';
function load(key,fallback){try{const v=localStorage.getItem(prefix+key);return v===null?fallback:JSON.parse(v)}catch{return fallback}}
function save(key,value){try{localStorage.setItem(prefix+key,JSON.stringify(value))}catch{}}
const names={all:'Все произведения',poirot:'Эркюль Пуаро',marple:'Мисс Марпл',tommy:'Томми и Таппенс',other:'Другие детективы',stories:'Рассказы и сборники',plays:'Пьесы',westmacott:'Мэри Уэстмакотт',audio:'Аудиокниги',favorites:'Избранное'};
let books=[],section='all',current=null,requestId=0;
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
function audioLinks(b){return rightsConfirmed(b)&&Array.isArray(b.audio)?b.audio.filter(a=>a.rightsStatus==='verified'&&typeof a.rightsSource==='string'&&a.rightsSource.trim()&&typeof a.url==='string'&&/^https:\/\/t\.me\/books_AgKr\/[1-9][0-9]*$/i.test(a.url)):[]}
function openLink(url){if(/^https:\/\/t\.me\//.test(url)&&tg?.initData&&tg.openTelegramLink){tg.openTelegramLink(url);return}if(tg?.initData&&tg.openLink){tg.openLink(url);return}window.open(url,'_blank','noopener,noreferrer')}
function favButton(b){const e=button(favorites.has(b.id)?'★':'☆',()=>{if(favorites.has(b.id))favorites.delete(b.id);else favorites.add(b.id);save('favorites',[...favorites]);if(current){const on=favorites.has(b.id);e.textContent=on?'★':'☆';e.setAttribute('aria-pressed',String(on));e.setAttribute('aria-label',on?'Убрать из избранного':'Добавить в избранное')}else render()},'favorite');e.setAttribute('aria-pressed',String(favorites.has(b.id)));e.setAttribute('aria-label',favorites.has(b.id)?'Убрать из избранного':'Добавить в избранное');return e}
function changeRoute(params,replace=false){const url=new URL(location.href);url.searchParams.delete('book');url.searchParams.delete('section');for(const [k,v] of Object.entries(params))if(v!==undefined&&v!==null)url.searchParams.set(k,String(v));history[replace?'replaceState':'pushState']({},'',url)}
