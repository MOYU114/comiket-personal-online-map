const assert = require('node:assert/strict');
const router = require('../static/core/router.js');
const plans = require('../static/core/route_plan.js');
const config = require('../data/event_config.json');
const rows = JSON.parse(require('node:fs').readFileSync(0,'utf8'));
const last = rows.pop();
const meta = new Map();
let optimized = 0;
const plan = router.planRoute;
router.planRoute = (items, opts) => {
  if (!opts.orderedIds || opts.reorder) optimized++;
  return plan(items, opts);
};
const api = plans.create({dbName:'sample', loadConfig:async()=>config, listBooths:async()=>api.project(structuredClone(rows)),
  getMeta:async k=>meta.get(k), setMeta:async (k,v)=>meta.set(k,v), weights:async()=>undefined});
(async()=>{
  const read = async()=> (await api.read({day:1,entry:'__route__'})).route;
  const first = await read();
  assert.equal((await read()).edit.version, first.edit.version);
  rows.push(last);
  const added = await read();
  assert.equal(added.edit.insert_id, last.id);
  const body = {day:1, version:added.edit.version, ordered_ids:added.ordered_ids, locks:[], insert_id:last.id};
  const preview = (await api.preview(body)).route;
  assert.deepEqual(preview.ordered_ids.filter(id=>id!==last.id), first.ordered_ids);
  assert.deepEqual((await read()).ordered_ids, added.ordered_ids);
  assert.equal(optimized,0);
})().catch(e=>{console.error(e);process.exitCode=1});
