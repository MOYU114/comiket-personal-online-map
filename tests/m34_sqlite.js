const {DatabaseSync}=require('node:sqlite'), assert=require('node:assert/strict');

const db=new DatabaseSync(':memory:');
const driver={async open(){},async execute(s){db.exec(s)},async query(s,a){return db.prepare(s).all(...a)},async run(s,a){return db.prepare(s).run(...a)}};
const provider=require('../static/core/data_provider.js').createAndroidSqliteProvider({driver,config:require('../data/event_config.json')});
(async()=>{
 const r=await provider.planRoute({day:1});
 const start={kind:'lane',map_id:'e123',x:94.93,y:58.45}, end={...start,y:57.15};
 const graph = require('../static/core/router.js').loadNavGraph('C109').maps[start.map_id];
 const onLane = p => graph.edges.some(([a,b]) => {
   const [x,y] = graph.nodes[a], dx = graph.nodes[b][0]-x, dy = graph.nodes[b][1]-y;
   const t = Math.max(0, Math.min(1, ((p.x-x)*dx+(p.y-y)*dy)/(dx*dx+dy*dy || 1)));
   return Math.hypot(x+t*dx-p.x, y+t*dy-p.y) < .001;
 });
 const body={day:1,ticket:r.ticket_type,version:r.edit.version,ordered_ids:[],locks:[],start,end};
 const preview=(await provider.previewRoute(body)).route;
 assert.equal((await provider.planRoute({day:1})).start,null);
 for(const out of [preview,(await provider.confirmRoute(body)).route,await provider.planRoute({day:1})]) {
   assert.equal(out.steps.length,0);
   assert(out.total_meters>0);
   assert.deepEqual(out.segments,preview.segments);
   for (const [side,requested] of [['start',start],['end',end]]) {
     assert.deepEqual(out[side],preview[side]);
     const p = out[side];
     assert.equal(p.kind,'lane');
     assert.equal(p.map_id,requested.map_id);
     assert.equal(p.y,requested.y);
     assert(Math.abs(p.x-requested.x)<.5 && onLane(p));
   }
 }
 db.close();
})().catch(e=>{console.error(e);process.exitCode=1});
