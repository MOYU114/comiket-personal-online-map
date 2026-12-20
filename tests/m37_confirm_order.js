const assert = require('node:assert/strict');
const {readFileSync, mkdtempSync, unlinkSync, rmdirSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {join} = require('node:path');
const {DatabaseSync} = require('node:sqlite');
const plan = require('../static/core/route_plan.js');
const config = require('../data/event_config.json');
const {rows, expected, before, selected, strategy, limit} = JSON.parse(readFileSync(0, 'utf8'));
const ids = r => r.steps.map(step => step.booth_id);
const dir = mkdtempSync(join(tmpdir(), 'm37-check-'));
const path = join(dir, 'plan.sqlite');
let db;
function open() {
  if (db) db.close();
  db = new DatabaseSync(path);
  db.exec('CREATE TABLE IF NOT EXISTS sync_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)');
  const getMeta = key => db.prepare('SELECT value FROM sync_meta WHERE key=?').get(key)?.value;
  const setMeta = (key,value) => db.prepare('INSERT OR REPLACE INTO sync_meta VALUES (?,?)').run(key,value);
  if (!getMeta('rows')) setMeta('rows', JSON.stringify(rows));
  const api = plan.create({dbName:'confirm-order', loadConfig:async()=>config, getMeta, setMeta,
    weights:async()=>undefined, listBooths:async()=>api.project(JSON.parse(getMeta('rows'))),
    bump:async()=>1, writeOrder:async(day,keys)=>{
      assert.equal(day,1);
      const updated = JSON.parse(getMeta('rows')).map(b=>({...b,route_order:keys.indexOf(b.id)+1}));
      setMeta('rows',JSON.stringify(updated));
    }});
  return api;
}
(async()=>{
  const read = async engine=>(await engine.read({day:1,entry:'__route__'})).route;
  const api = open(), first = await read(api);
  assert.deepEqual(ids(first),before);
  const body = {day:1,entry:first.entry.id,ticket:first.ticket_type,locks:[],version:first.edit.version,ordered_ids:before};
  const start = performance.now();
  const route = (await api.preview({...body,strategy,selected_ids:selected})).route;
  const elapsed = performance.now()-start;
  console.log('M37 JS preview',strategy,selected.length,elapsed.toFixed(2),'ms');
  assert.deepEqual(ids(route),expected);
  const reopened = open();
  assert.deepEqual(ids(await read(reopened)),before);
  const saved = await reopened.confirm({...body,ordered_ids:ids(route)});
  assert.deepEqual(ids(saved.route),expected);
  assert.deepEqual(ids(await read(open())),expected);
  if (process.env.CI || process.env.COMIKET_PERF_STRICT) assert(elapsed<=limit,`${strategy} ${elapsed} > ${limit}`);
})().catch(error=>{console.error(error);process.exitCode=1;}).finally(()=>{
  if (db) { db.close(); unlinkSync(path); rmdirSync(dir); }
});
