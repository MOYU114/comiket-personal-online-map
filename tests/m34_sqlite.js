const {DatabaseSync}=require('node:sqlite'), assert=require('node:assert/strict');

const db=new DatabaseSync(':memory:');
const driver={async open(){},async execute(s){db.exec(s)},async query(s,a){return db.prepare(s).all(...a)},async run(s,a){return db.prepare(s).run(...a)}};
const provider=require('../static/core/data_provider.js').createAndroidSqliteProvider({driver,config:require('../data/event_config.json')});
(async()=>{
 const r=await provider.planRoute({day:1,entryId:'__route__'});
 const start={kind:'lane',map_id:'e123',x:94.93,y:58.45}, end={...start,y:57.15};
 const body={day:1,entry:r.entry.id,ticket:r.ticket_type,version:r.edit.version,ordered_ids:[],locks:[],start,end};
 const preview=(await provider.previewRoute(body)).route;
 assert.equal((await provider.planRoute({day:1,entryId:'__route__'})).start,null);
 for(const out of [preview,(await provider.confirmRoute(body)).route,await provider.planRoute({day:1})]) {
   assert.equal(out.steps.length,0);
   assert(out.total_meters>0);
   assert.deepEqual(out.segments,preview.segments);
   assert.deepEqual(out.start,start);
   assert.deepEqual(out.end,end);
 }
 db.close();
})().catch(e=>{console.error(e);process.exitCode=1});
