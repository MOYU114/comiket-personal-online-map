const assert = require('node:assert/strict');
const cells = require('../static/core/region_cells.js');
const geom = require('../static/core/cell_geometry.js');
const store = require('../static/core/region_store.js');
const source = require('../data/booth_cells_C109.json').cells;
const idx = cells.indexCells(source,'e123',geom);
const q=(x,y,u,v)=>idx.rect({x,y},{x:u,y:v});
const first=q(83,48,85,54), second=q(85,50,87.3,56), third=q(87.6,47,89.6,53);
assert(first.includes('e123:カ:12') && second.includes('e123:オ:12') && third.includes('e123:エ:12'));
assert.equal(q(85.04,48,85.22,54).length,0);
assert.equal(q(84.85,50.8,85,51.2).length,0);
const s=cells.selection([]);
for(const part of [first,second,third,first]) s.commit(s.diff(part,'add'));
assert.equal(s.past.length,3);
const n=s.keys.size;
s.commit(s.diff(['e123:オ:12'],'subtract'));
s.commit(s.diff(['e123:エ:12'],'toggle'));
assert.equal(s.keys.size,n-2); s.undo(); s.undo(); assert.equal(s.keys.size,n);
s.redo(); s.redo(); assert.equal(s.keys.size,n-2);
const snapshot=JSON.parse(JSON.stringify([...s.keys]));
assert.deepEqual(cells.selection(snapshot).keys,s.keys);
const a={id:'a',z:1,visible:true,cell_keys:snapshot}, b={...a,id:'b',z:2,cell_keys:first};
assert.equal(cells.topLayers(store.sorted([a,b]))[0].row.id,'b');
assert(!cells.topLayers([b,a])[1].keys.some(k=>first.includes(k)));
assert.deepEqual(cells.topLayers([{...b,visible:false},a])[0].keys,snapshot);
assert.deepEqual(store.merge([b,a],[{id:'b',deleted:true}]),[a]);
assert.equal(cells.tint('#000000'),'#919191');
assert.equal(idx.path(snapshot).split('M').length-1,n-2);
async function offline(){
  const db=new Map(), sent=[];
  let rows, online=false;
  const config={store:{async getMeta(k){return db.get(k)},async setMeta(k,v){db.set(k,structuredClone(v))}},
    online:()=>online, onChange:r=>{rows=r}, onError:e=>{throw e}, request:async body=>{sent.push(body);return {regions:store.merge([],body.changes)}}};
  const scope={user_id:'u',event_code:'C109',map_id:'e123'};
  const local=store.create(config); local.open(scope); await local.save([a]);
  assert.equal(rows.length,1); assert.equal(sent.length,0);
  const restored=store.create(config);
  for(const delta of [{map_id:'e7'},{event_code:'C110'},{user_id:'v'},{}]) {
    restored.open({...scope,...delta}); await new Promise(setImmediate);
    assert.equal(rows.length,Object.keys(delta).length?0:1);
  }
  assert.deepEqual(rows[0].cell_keys,snapshot);
  online=true; await restored.refresh(); assert.equal(sent.flatMap(r=>r.changes).length,1);
  assert.equal(rows[0].id,'a');
  console.log('M30 region history, geometry, layers and offline restore OK');
}
offline().catch(e=>{console.error(e);process.exitCode=1});
