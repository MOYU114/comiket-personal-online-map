(function (root) {
  'use strict';
  function shape(c, cg) {
    const pts = cg.computeHalfCellPolygon([c.x0,c.y0,c.x1,c.y1], c.dir, 'ab', {aPt:c.a,bPt:c.b});
    return pts ? 'M'+cg.polygonToWorld(pts,1800,1270).map(p => p.map(v => v.toFixed(3)).join(' ')).join('L')+'Z' : '';
  }
  function indexCells(cells,mapId,cg) {
    const byKey = new Map(), columns = new Map();
    for (const [key,c] of Object.entries(cells)) {
      if (c.map_id !== mapId) continue;
      const x = (c.x0+c.x1)/2, y = (c.y0+c.y1)/2;
      const path = shape(c,cg);
      if (!path || !Number.isFinite(x+y)) continue;
      const item = {key,c,x,y,path};
      byKey.set(key,item);
      const bucket = Math.floor(x);
      if (!columns.has(bucket)) columns.set(bucket,[]);
      columns.get(bucket).push(item);
    }
    function rect(a,b) {
      const left = Math.min(a.x,b.x), right = Math.max(a.x,b.x);
      const top = Math.min(a.y,b.y), bottom = Math.max(a.y,b.y);
      const keys = [];
      for (let i=Math.max(0,Math.floor(left)); i<=Math.min(100,Math.floor(right)); i++) {
        for (const c of columns.get(i) || []) {
          if (c.x>=left && c.x<=right && c.y>=top && c.y<=bottom) keys.push(c.key);
        }
      }
      return keys;
    }
    return {byKey,rect,path:keys => Array.from(keys,k => byKey.get(k)?.path || '').join('')};
  }
  function selection(initial) {
    const keys = new Set(initial), past = [], future = [];
    function diff(input,mode) {
      const add = [], remove = [];
      for (const key of new Set(input)) {
        if (keys.has(key)) { if (mode !== 'add') remove.push(key); }
        else if (mode !== 'subtract') add.push(key);
      }
      return {add,remove};
    }
    function apply({add,remove}) {
      for (const k of add) keys.add(k);
      for (const k of remove) keys.delete(k);
    }
    return {keys,past,future,diff,
      commit(d) { if (d.add.length+d.remove.length) { apply(d); past.push(d); future.length = 0; } },
      undo() { const d=past.pop(); if (d) { apply({add:d.remove,remove:d.add}); future.push(d); } },
      redo() { const d=future.pop(); if (d) { apply(d); past.push(d); } }
    };
  }
  function topLayers(rows,ignore) {
    const seen = new Set(), layers = [];
    for (const row of rows) {
      if (!row.visible || row.id === ignore) continue;
      const keys = row.cell_keys.filter(k => !seen.has(k));
      for (const k of keys) seen.add(k);
      if (keys.length) layers.push({row,keys});
    }
    return layers;
  }
  function tint(color) {
    const rgb = [1,3,5].map(i => parseInt(color.slice(i,i+2),16));
    const fraction = Math.min(1,110/Math.max(1,255-Math.min(...rgb)));
    return '#' + rgb.map(v => Math.round(255-(255-v)*fraction).toString(16).padStart(2,'0')).join('');
  }
  function bindGestures(stage,ops) {
    const pointers = new Map();
    let first, pair, multi=false, frame=0;
    const stop = e => { e.stopImmediatePropagation(); if (e.cancelable) e.preventDefault(); };
    const xy = e => ({x:e.clientX,y:e.clientY});
    function measure() {
      const [a,b] = pointers.values();
      return {x:(a.x+b.x)/2,y:(a.y+b.y)/2,d:Math.max(1,Math.hypot(a.x-b.x,a.y-b.y))};
    }
    function abort() {
      cancelAnimationFrame(frame); frame=0; first=null; pair=null; ops.clear();
    }
    function reset() { abort(); pointers.clear(); multi=false; }
    stage.addEventListener('pointerdown',e => {
      if (!ops.active() || e.button !== 0 || e.target.closest('button,input,.map-popover,.region-bar')) return;
      stop(e); stage.setPointerCapture(e.pointerId);
      pointers.set(e.pointerId,xy(e));
      if (pointers.size>1) { multi=true; abort(); pair=measure(); }
      else if (!multi) first=xy(e);
    },true);
    stage.addEventListener('pointermove',e => {
      if (!pointers.has(e.pointerId)) return;
      stop(e); pointers.set(e.pointerId,xy(e));
      if (multi) {
        if (pointers.size !== 2) return;
        const now=measure();
        if (pair) ops.pinch(pair,now);
        pair=now;
      } else if (first && !frame) {
        frame=requestAnimationFrame(() => { frame=0; if (first) ops.drag(first,pointers.get(e.pointerId),false); });
      }
    },true);
    function end(e) {
      if (!pointers.delete(e.pointerId)) return;
      stop(e);
      if (!multi && first && e.type==='pointerup') ops.drag(first,xy(e),true);
      abort();
      if (!pointers.size) multi=false;
      else if (pointers.size===2) pair=measure();
    }
    for (const name of ['pointerup','pointercancel','lostpointercapture']) stage.addEventListener(name,end,true);
    for (const name of ['touchstart','touchmove','touchend','touchcancel','click','dblclick','contextmenu']) {
      stage.addEventListener(name,e => {
        if (ops.active() && !e.target.closest('button,input,.region-bar')) stop(e);
      },{capture:true,passive:false});
    }
    root.addEventListener('blur',reset);
    return reset;
  }
  const api = {shape,indexCells,selection,topLayers,tint,bindGestures};
  root.ComiketRegionCells=api;
  if (typeof module !== 'undefined') module.exports=api;
})(globalThis);
