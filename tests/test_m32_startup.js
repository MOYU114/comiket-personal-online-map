const assert = require('node:assert/strict');
const vm = require('node:vm');
const config = require('../data/event_config.json');
const nav = require('../data/nav_graph_C109.json');
const code = require('node:fs').readFileSync(require.resolve('../static/core/pwa_startup.js'),'utf8');
const noop = () => {};
const graph = {event:config.event_code,graph_version:1,maps:{...nav.maps}};
delete graph.maps.s12;
let payload, bar, calls = 0;
const ui = {config:{...config,graph_version:1},user:{id:1},day:1};
const ctx = {ui,routeRefresh:0,AbortController,performance,CustomEvent:class {},
  setTimeout:noop,clearTimeout:noop,addEventListener:noop,dispatchEvent:noop,
  document:{body:{append:b=>bar=b},getElementById:()=>bar,
    createElement:()=>({style:{},addEventListener:noop,remove:()=>{bar=null;}})},
  ComiketRouter:{setNavGraph:noop},refreshRouteAndRender:async()=>{calls++;return true;},
  fetch:async()=>{if (!payload) throw Error('network');return {ok:true,json:async()=>payload};}};
ctx.window=ctx;
vm.runInNewContext(code,ctx);
const startup=ctx.ComiketStartup;
async function check(data,ids,allowed,state) {
  payload=data;
  ui.booths=ids.map(map_id=>({map_id,day:1}));
  const before=JSON.stringify(ui.booths), count=calls;
  await startup.startRoute({});
  assert.equal(JSON.stringify(ui.booths),before);
  assert.equal(startup.graphStatus('s12').state,state);
  assert.equal(startup.canPlan(),allowed);
  assert.equal(calls-count,Number(allowed));
}
(async()=>{
  const mixed=['s12','e7'];
  await check(graph,['s12'],false,'missing');
  assert(bar.textContent.includes(config.maps.s12.route_unavailable_message));
  await check(graph,mixed,true,'missing');
  assert(bar.textContent.includes(config.maps.s12.route_unavailable_message));
  assert(ctx.__COMIKET_NAV_GRAPH__.maps.e7 && !ctx.__COMIKET_NAV_GRAPH__.maps.s12);
  await check(graph,['e7'],true,'missing');
  assert.equal(bar,null);
  await check({...graph,maps:{...graph.maps,e7:{}}},mixed,false,'missing');
  for (const value of [null,{},[],{...graph.maps.e7,scale_x:0}]) {
    await check({...graph,maps:{...graph.maps,s12:value}},mixed,false,'error');
  }
  for (const data of [null,{...graph,event:'other'},... [null,[],{}].map(maps=>({...graph,maps}))]) {
    await check(data,mixed,false,'error');
  }
  await check({...graph,graph_version:0},mixed,false,'stale');
  ui.config.maps={...config.maps,s12:{...config.maps.s12,route_optional_when_missing:'true'}};
  await check(graph,mixed,false,'error');
  ui.config.maps=config.maps;
  const real=process.argv[2] ? JSON.parse(require('node:fs').readFileSync(process.argv[2],'utf8')).maps.s12 : graph.maps.e7;
  await check({...graph,maps:{...graph.maps,s12:real}},mixed,true,'ready');
  assert.equal(bar,null);
  console.log('M32 startup OK');
})().catch(err=>{console.error(err);process.exitCode=1;});
