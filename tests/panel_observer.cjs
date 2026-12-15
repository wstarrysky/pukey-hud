// Exercise the actual page controller with a synthetic DOM and a private in-memory feed.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {join} = require('node:path');

class Element {
  dataset = {};
  children = [];
  options = [];
  attrs = {};
  classList = {toggle() {}, contains() {return false}};
  setAttribute(k,v) {this.attrs[k] = String(v)}
  addEventListener() {}
  replaceChildren(...children) {this.children = children}
  remove() {this.removed = true}
  closest() {return this}
  get selectedOptions() {return [this.options[this.selectedIndex]]}
}
const els = new Map();
function $(sel) {
  if (sel === 'dialog[open]') return null;
  if (!els.has(sel)) els.set(sel, new Element());
  return els.get(sel);
}
$('#inputs').firstElementChild = new Element();
$('#inputs').lastElementChild = new Element();
const state = {phase:'play', level:5, round:3, turn:4, drinks:[1,1,5], hand:[], rules:[]};
const paused = {source:'live', id:1, battle_id:'old', stop:'paused', decision:null, options:[], state};
const manual = {source:'live', id:2, observer:true, state, options:[], decision:{action:'use', title:'查验'}};
const waiting = {source:'live', id:3, observer:true, state:{phase:'wait'}, decision:null,
                 observation_message:'等待 <公开局面>'};
const history = {id:1, timeline:[{...paused,source:'replay'}]};
const calls = [];
let replay = () => history;
let stream;
class EventSource {
  constructor(url) {this.url=url; stream=this}
  close() {}
}
const ctx = vm.createContext({
  window:{EventSource,addEventListener(){}}, EventSource, location:{search:''}, URLSearchParams,
  document:{querySelector:$, querySelectorAll:()=>[], addEventListener(){},
            documentElement:{hasAttribute:key=>key==='data-desktop-feed'}},
  Option:class { constructor(text,value){Object.assign(this,{text,value,textContent:text})} },
  ResizeObserver:class {observe(){}}, requestAnimationFrame(){}, setInterval(){},
  setTimeout(){}, clearTimeout(){},
  fetch:async url=>{
    calls.push(url);
    const json = async () => {
      if (url==='/api/frames') return {frames:[paused,manual]};
      if (url==='/api/battles') return {battles:[{id:'old',label:'归档',outcome:'paused'}]};
      if (url==='/api/replay') return replay();
      throw Error(url);
    };
    return {ok:true,json};
  }
});
const code=fs.readFileSync(join(__dirname,'../pukey/panel/app.js'),'utf8');
const ui=vm.runInContext(code+'\n;({receive, openBattle, frame, pending})',ctx);

(async () => {
  await ui.pending;
  assert.equal(ui.frame()?.observer,true);
  assert.equal($('#source').textContent,'手动观察');
  assert.match($('#advice').innerHTML,/手动建议.*查验/);
  assert.equal($('#read').removed,true);
  assert.equal($('#live').removed,true);
  assert.equal(stream.url,'/api/events?after=2');
  assert(!calls.includes('/api/replay'));
  await ui.openBattle('old',false);
  stream.onmessage({data:JSON.stringify({frames:[waiting]})});
  assert.equal(ui.frame().source,'replay');
  $('#follow').onclick();
  assert.equal(ui.frame().id,3);
  assert.match($('#advice').innerHTML,/等待 &#60;公开局面&#62;/);
  assert(!$('#advice').innerHTML.includes('查验'));
  assert.equal($('#edit').disabled,true);
  await ui.receive([{...manual,id:4,decision:null,state:{...state,drinks:null},observation_message:'缺少酒单'}]);
  assert.match($('#advice').innerHTML,/缺少酒单/);
  assert.equal($('#edit').disabled,true);
  await ui.receive([{...manual,id:5,observer:false,battle_id:'new',key:'right'}]);
  assert.equal($('#source').textContent,'实机');
  let resolveReplay;
  replay=()=>new Promise(resolve=>{resolveReplay=resolve});
  const stale=ui.receive([{...paused,id:6}]);
  await new Promise(resolve=>setImmediate(resolve));
  await ui.receive([{...manual,id:7}]);
  resolveReplay(history);
  await stale;
  assert.equal(ui.frame().id,7);
  assert.equal($('#follow').attrs['aria-pressed'],'true');
  $('#prev').onclick();
  await ui.receive([{...waiting,id:8}]);
  assert.equal(ui.frame().id,6);
  $('#follow').onclick();
  assert.equal(ui.frame().id,8);
  stream.onmessage({data:JSON.stringify({frames:[{...manual,id:9}]})});
  assert.equal(ui.frame().id,9);
  assert.equal($('#edit').disabled,false);
  assert(!calls.includes('/api/live'));
})().catch(err=>{console.error(err);process.exitCode=1});
