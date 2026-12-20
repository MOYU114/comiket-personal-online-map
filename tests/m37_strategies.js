'use strict';
const assert = require('node:assert/strict');
const router = require('../static/core/router.js');
const groups = require('../static/core/route_groups.js');
const {booths,config,expected,limits} = JSON.parse(require('node:fs').readFileSync(0,'utf8'));
const ids = booths.map(b => b.id);
const original = router.planRoute(booths,{config,mode:'custom',orderedIds:ids,strictMesh:true});
assert.deepEqual(original.steps.map(s => s.booth_id),ids);
let index = 0;
for (const step of [1,3]) {
  for (const [strategy,limit] of Object.entries(limits)) {
    const selected = ids.filter((_,i) => !(i%step));
    const reports = [];
    const reorder = groups.generator(strategy,[],new Set(selected),reports,{start:null,end:null});
    const start = performance.now();
    const route = router.planRoute(booths,{config,mode:'custom',strictMesh:true,keepCompleted:true,reorder,
      orderedIds:strategy === 'heat' ? ids : null});
    const ms = performance.now()-start;
    console.log('M37 JS',strategy,selected.length,ms.toFixed(1),'ms');
    const result = route.steps.map(s => s.booth_id);
    assert.ok(route.total_meters > 0);
    assert.notDeepEqual(result,ids);
    assert.deepEqual(result.slice().sort(),ids);
    assert.ok(result.every((id,i) => !(i%step) || id === ids[i]));
    assert.deepEqual(result,expected[index++]);
    assert.ok(ms <= limit);
  }
}
const sample = booths.slice(0,10);
sample[2].bought = true;
const reports = [];
const heat = Object.fromEntries(sample.map(b => [b.id,router.computeBoothHeat(b)]));
const reorder = groups.generator('heat',[ids.slice(3,5),ids.slice(6,8)],new Set(ids.filter((_,i) => i !== 4)),reports,
  {start:{kind:'booth',booth_id:ids[0]},end:{kind:'booth',booth_id:ids[9]}});
router.optimizeGeometric = router.optimizeTimeAware = router.travelCost = () => assert.fail('heat ran search');
assert.deepEqual(reorder(sample,null,0,heat,config,null).map(b => b.id),[0,8,2,3,4,6,7,5,1,9].map(i => ids[i]));
for (const label of ['端点','已买','选区外']) assert.ok(reports.some(r => r.reason.includes(label)));
