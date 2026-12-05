"use strict";
const assert=require("node:assert/strict");
const {validIds,stats,randomUnread,progress,create}=require("./reader-ui.js");
assert.deepEqual([...validIds([1,1,2,-1,"3",0,null])],[1,2]);
assert.deepEqual([...validIds(null)],[]);
assert.deepEqual(stats([{id:1},{id:2},{id:2}],new Set([2,99])),{read:1,total:2,percent:50});
assert.deepEqual(stats([],new Set([1])),{read:0,total:0,percent:0});
assert.equal(randomUnread([{id:1},{id:2}],new Set([1]),()=>0).id,2);
assert.equal(randomUnread([{id:1}],new Set([1])),null);
assert.equal(progress(700,1000,600),0);
assert.equal(progress(100,1000,600),50);
assert.equal(progress(-500,1000,600),100);
assert.equal(progress(0,0,600),0);
class E{
 constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.attrs={};this.handlers={};this.hidden=false;this.value=0;}
 append(...nodes){this.children.push(...nodes);}
 after(n){this.follow=n;}
 setAttribute(k,v){this.attrs[k]=v;}
 addEventListener(k,v){this.handlers[k]=v;}
 replaceChildren(...n){this.children=n;}
 getBoundingClientRect(){return {top:100,height:1000};}
}
const elements=[],doc={createElement(tag){const e=new E(tag);elements.push(e);return e;},querySelectorAll(){return elements.filter(e=>e.dataset.readerReadId)}};
let data=[1],filtered=false,selected=null,changed=null;
const controls=new E("div"),intro=new E("div"),text=new E("article");
const books=[{id:1},{id:2},{id:3}];
const ui=create({load:()=>data,save:(_,value)=>{data=value;},document:doc,intro,controls,text,
 books:()=>books,eligible:()=>books.slice(0,2),isFiltered:()=>filtered,onFilter:()=>{filtered=!filtered;},onOpen:id=>{selected=id;},onChanged:id=>{changed=id;},viewport:()=>600});
ui.refresh();
assert.equal(intro.follow.children[0].children[1].textContent,"Прочитано: 1 из 3 · 33%");
assert.equal(intro.children[0].children[0].disabled,false);
intro.children[0].children[0].handlers.click();
assert.equal(selected,2);
ui.updateReader(books[1],true);
assert.equal(controls.children[0].value,50);
assert.equal(text.follow.hidden,false);
const topMark=ui.mark(2),bottomMark=text.follow.children[0];
assert.equal(topMark.attrs["aria-pressed"],"false");
topMark.handlers.click();
assert.deepEqual(data,[1,2]);assert.equal(changed,2);
assert.equal(bottomMark.attrs["aria-pressed"],"true");
assert.equal(intro.children[0].children[0].disabled,true);
bottomMark.handlers.click();assert.deepEqual(data,[1]);assert.equal(topMark.attrs["aria-pressed"],"false");
ui.updateReader(null,false);assert.equal(text.follow.hidden,true);assert.equal(controls.children[0].value,0);
console.log("Shared reader state: read statistics, random selection, reversible marks, scroll progress and empty states OK.");
