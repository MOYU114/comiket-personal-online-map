// Run via tests/m30_preview.py against a disposable, seeded LocalApp.
const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
const path=require('node:path');
const job=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
async function run(browser,width) {
  const mobile=width===375;
  const ctx=await browser.newContext({viewport:{width,height:mobile?812:900},isMobile:mobile,hasTouch:mobile});
  await ctx.addCookies(job.cookies);
  const p=await ctx.newPage(), errors=[];
  p.setDefaultTimeout(8000);
  p.on('pageerror',e=>{errors.push(e.message);console.error(e.message)});
  p.on('response',r=>{if(r.url().endsWith('/api/regions')&&!r.ok()) console.error('regions',r.status())});
  const tap=async selector=>mobile?p.tap(selector):p.click(selector);
  const act=name=>tap(`[data-region="${name}"]:visible`);
  const shot=async name=>p.screenshot({path:path.join(job.out,`${mobile?'mobile-375':'desktop-1440'}-${name}.png`),animations:'disabled'});
  const cdp=await ctx.newCDPSession(p);
  const touch=(type,...points)=>cdp.send('Input.dispatchTouchEvent',{type,touchPoints:points.map(([x,y],id)=>({x,y,id}))});
  const point=([x,y])=>p.evaluate(([x,y])=>{
    const pt=new DOMPoint(x*18,y*12.7).matrixTransform(document.querySelector('#mapSvg').getScreenCTM());
    return [pt.x,pt.y];
  },[x,y]);
  async function drag(a,b) {
    a=await point(a); b=await point(b);
    if (mobile) { await touch('touchStart',a); await touch('touchMove',b); await touch('touchEnd'); }
    else { await p.mouse.move(...a); await p.mouse.down(); await p.mouse.move(...b,{steps:4}); await p.mouse.up(); }
  }
  const count=()=>p.locator('#regionCount').innerText();
  const start=async()=>{
    await p.waitForFunction(()=>window.__COMIKET_UI__?.user?.id && window.__COMIKET_UI__.booths.length);
    await p.evaluate(()=>{ui.mapId='e123';ui.day=1;renderAll();focusPointOnMap(86.3,51,9)});
    if(!await p.evaluate(()=>ui.showCellGrid)) await tap(mobile?'#btnMobileGridToggle':'#chkShowCellGrid');
    await p.waitForSelector('#regionTools:visible');
    await p.waitForSelector('.editor-cell-block');
    await p.evaluate(()=>focusPointOnMap(86.3,51,9));
  };
  await p.goto(job.base); await start();
  const route=()=>p.evaluate(async()=>{
    const r=await api('/api/route',{method:'POST',body:JSON.stringify({day:1})});
    const steps=(r.route||r).steps; return steps.map(s=>[s.booth_id,s.corridor_pts]);
  });
  const before=await route(); assert(before.length>1);
  assert.equal(await p.locator('.editor-cell-block').first().getAttribute('fill'),'#cbd2dc');
  await shot('01-grid'); await tap('#regionTools [data-region=new]');
  await drag([83.2,48.2],[84.95,54.25]);
  const one=await count(); assert(!one.includes(' 0 '));
  if(mobile) {
    const a=await point([84,49]), b=await point([86,51]);
    await touch('touchStart',a); await touch('touchMove',b); await touch('touchStart',b,a);
    await touch('touchMove',[b[0]+12,b[1]+8],[a[0]+4,a[1]]); await touch('touchEnd');
    assert.equal(await count(),one);
  } else await p.evaluate(()=>{zoomAround(1.04);panByPx(8,4)});
  await drag([85.49,49.8],[87.22,54.17]); await drag([87.65,48],[89.26,51.38]);
  const full=await count();assert.notEqual(full,one);
  await act('subtract'); await drag([85.4,50.5],[86.2,51.45]);
  const final=await count();assert.notEqual(final,full);
  await act('undo'); assert.equal(await count(),full); await act('redo');assert.equal(await count(),final);
  await shot('02-selection'); await act('done');
  await p.fill('#regionName','蔚蓝档案集中区域'); await p.fill('#regionNote','这一片主要是同一作品的同人本。\n上午跑完优先级摊位后回来扫街。');
  await tap('[aria-label="浅绿"]'); await p.locator('#regionOpacity').fill('73');
  await act('adjust');await act('done'); assert.equal(await p.inputValue('#regionOpacity'),'73');
  await shot('03-properties'); await act('save');
  await p.waitForSelector('#regionLayer path[id^="region-"]');
  await p.waitForFunction(()=>!document.querySelector('#regionPending').textContent);
  assert.deepEqual(await route(),before);
  await shot('04-saved');
  await p.evaluate(()=>{
    const a=ui.booths.find(b=>b.day==1 && /カ.*12a$/i.test(b.booth));
    if (!a?.cell_bbox) throw Error('missing real half-cell fixture');
    const original=ui.booths;
    const half=seat=>document.querySelector(`#layerBoothCells [data-id="${seat}"] .booth-cell-poly`);
    try {
      const pair=['a','b'].map((seat,i)=>({...a,id:seat,booth:a.booth.slice(0,-1)+seat,priority:i?'B':'A',bought:false}));
      ui.booths=pair; renderMap();
      if(half('a').getAttribute('points')===half('b').getAttribute('points') || half('a').getAttribute('fill')===half('b').getAttribute('fill')) throw Error('half geometry/style collapsed');
      pair[0].priority='NONE';renderMap();
      if(Number(getComputedStyle(half('a')).fillOpacity)!==0 || !Number(getComputedStyle(half('b')).fillOpacity) || !document.querySelector('#regionLayer path')) throw Error('priority restoration');
    } finally {ui.booths=original;renderMap()}
  });
  await act('list');
  assert.equal(await p.locator('#regionPanel article').count(),1);
  await shot('05-manage');await act('edit');await shot('06-reedit');
  await act('cancel');
  await p.reload(); await start();await p.waitForSelector('#regionLayer path[id^="region-"]');
  await ctx.setOffline(true); await act('list');await act('edit');
  await p.fill('#regionNote','离线编辑\n<纯文本>');await act('save');await p.waitForSelector('#regionPending:visible');
  await ctx.setOffline(false);await p.waitForFunction(()=>!document.querySelector('#regionPending').textContent);
  await act('list');assert.match(await p.innerText('#regionPanel article'),/离线编辑/);
  p.once('dialog',d=>d.accept());await act('delete');await p.waitForFunction(()=>!document.querySelector('#regionPanel article') && !document.querySelector('#regionPending').textContent);
  assert.deepEqual(errors,[]);console.log(width,one,full,final,'route',before.length,'refresh, offline edit, reconnect and delete OK');
  await ctx.close();
}
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try {for(const width of [1440,375]) await run(browser,width);} finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
