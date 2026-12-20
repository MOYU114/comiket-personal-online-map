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
  const db=require('../static/core/idb_store.js').createMemoryStore();
  const scope={user_id:'u',event_code:'C109',map_id:'e123'};
  const key='regions:v1:'+JSON.stringify(['u','C109','e123']);
  const sent=[], errors=[];
  let remote=[], release, started;
  const waiting=new Promise(resolve=>{started=resolve});
  const barrier=new Promise(resolve=>{release=resolve});
  function client(online,delay=false){
    return store.create({store:db,online:()=>online,onChange:()=>{},onError:e=>errors.push(e),
      async request(body){
        assert.equal(body.user_id,'u');assert.equal(body.event_code,'C109');
        sent.push(...body.changes);
        remote=store.merge(remote,body.changes);
        const regions=structuredClone(remote);
        if(delay){delay=false;started();await barrier;}
        return {regions};
      }});
  }
  const left=client(false),right=client(false);
  await Promise.all([left.open(scope),right.open(scope)]);
  await Promise.all([left.save([a]),right.save([b])]);
  assert.deepEqual((await db.getMeta(key)).pending.map(c=>c.id).sort(),['a','b']);
  left.reset();right.reset();
  for(const delta of [{user_id:'other'},{event_code:'C110'}]){
    const other=client(false);await other.open({...scope,...delta});await other.save([{...a,id:'foreign'}]);
  }
  const cold=client(true,true),writer=client(false);
  const replay=cold.restore('u','C109',['e7','e123']);
  await waiting;await writer.open(scope);
  await writer.save([{id:'a',deleted:true},{...b,note:'newer'},{...a,id:'c'}]);
  release();await replay;
  assert.deepEqual(remote.map(r=>r.id).sort(),['b','c']);
  assert.equal(remote.find(r=>r.id==='b').note,'newer');
  assert.deepEqual((await db.getMeta(key)).rows,remote);
  assert.deepEqual((await db.getMeta(key)).pending,[]);
  assert(!sent.some(r=>r.id==='foreign'||'localRevision' in r));
  await writer.save([{id:'b',deleted:true}]);await cold.refresh();
  assert.deepEqual(remote.map(r=>r.id),['c']);
  const legacy={rows:[a],pending:[a]};await db.setMeta(key,legacy);
  let finish,begin;
  const blocked=new Promise(r=>{finish=r}), ready=new Promise(r=>{begin=r});
  const account=store.create({store:db,online:()=>true,onChange:()=>{},onError:e=>errors.push(e),
    request:async()=>{begin();await blocked;return {regions:[a]}}});
  const old=account.restore('u','C109',['e123']);await ready;account.reset();finish();await old;
  assert.deepEqual(await db.getMeta(key),legacy);
  await cold.refresh();assert.deepEqual((await db.getMeta(key)).pending,[]);
  assert.deepEqual(errors,[]);
  console.log('M30 history, geometry, concurrent writes, stale reply, cold replay, legacy and isolation OK');
}
const watchdog=setTimeout(()=>{throw Error('region replay timed out')},8000);
offline().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>clearTimeout(watchdog));
