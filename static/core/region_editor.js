(function (root) {
  'use strict';
  const cells = root.ComiketRegionCells;
  const palette = ['#ff9b99','#ffbc91','#ffe588','#98e69d','#85e5de','#90c4ff','#c6a4ff','#ffa5d7'];
  const labels = ['浅红','浅橙','浅黄','浅绿','浅青','浅蓝','浅紫','浅粉'];
  const $ = id => document.getElementById(id);
  const button = (action,label,cls='') => `<button type="button" class="${cls}" data-region="${action}">${label}</button>`;
  function create({ui,stage,api,prepare,toast,focus,zoom,add,escapeHtml:esc}) {
    let scope='', data, index, rows=[], draft, history, mode='add', busy=false, filter, pending=0;
    const cache = new WeakMap();
    stage.insertAdjacentHTML('beforeend',`<div id="regionTools" class="region-bar" hidden>
      ${button('new','＋ 标记区域','primary')}${button('list','我的区域')}<small id="regionPending"></small></div>
      <div id="regionSelection" class="region-bar" hidden>
        <strong id="regionCount" aria-live="polite"></strong>
        ${button('add','追加选择')}${button('subtract','扣除选择')}${button('pan','平移')}
        ${button('undo','撤销')}${button('redo','重做')}${button('cancel','取消')}${button('done','完成','primary')}
      </div><div id="regionBox" hidden></div>`);
    const dialog=document.createElement('dialog');
    dialog.id='regionPanel'; dialog.setAttribute('aria-labelledby','regionTitle'); document.body.append(dialog);
    const tools=$('regionTools'), bar=$('regionSelection'), box=$('regionBox');
    const selecting=() => Boolean(draft && !dialog.open);
    const store=root.ComiketRegionStore.create({store:root.ComiketIDBStore.getStore(),
      request:body => api('/api/regions',{method:'POST',body:JSON.stringify(body),skipAuthRedirect:true}),
      onChange(list,count) {
        rows=list; pending=count; $('regionPending').textContent=count?'待同步':'';
        paint(); if (dialog.open && !draft) listPanel(filter);
      },
      onError(err,count) { if (count) toast('区域已保存在本机，联网后重试同步'); else toast('区域同步暂不可用，显示本机数据'); }
    });
    root.addEventListener('online',store.refresh);
    root.addEventListener('focus',store.refresh);
    function mount(entry) {
      const enabled=ui.showCellGrid && !ui.editingRoute && ui.day > 0 && ui.mapId!=='overview' && ui.user?.id;
      const identity=enabled ? JSON.stringify([ui.user.id,ui.config.event_code,ui.day,ui.mapId]) : '';
      if (scope!==identity) {
        scope=identity; rows=[]; index=data=null; cancel();
        if (enabled) store.open({user_id:ui.user.id,event_code:ui.config.event_code,day:ui.day,map_id:ui.mapId});
      }
      if (enabled && entry?.index && entry!==data) {
        data=entry;
        if (!cache.has(entry)) cache.set(entry,cells.indexCells(entry.cells,ui.mapId,root.ComiketCellGeometry));
        index=cache.get(entry);
      }
      tools.hidden=!index || !!draft;
      paint();
    }
    function paint() {
      $('regionLayer')?.remove();
      const anchor=$('layerBoothCells');
      if (!anchor || !index) return;
      const layer=document.createElementNS('http://www.w3.org/2000/svg','g');
      layer.id='regionLayer'; layer.setAttribute('pointer-events','none'); anchor.before(layer);
      function path(id,d,fill,opacity,stroke='none') {
        const p=document.createElementNS(layer.namespaceURI,'path');
        for (const [k,v] of Object.entries({id,d,fill,'fill-opacity':opacity,stroke,'vector-effect':'non-scaling-stroke'})) p.setAttribute(k,v);
        layer.append(p);
      }
      for (const {row,keys} of cells.topLayers(rows,draft?.id)) {
        path('region-'+row.id,index.path(keys),cells.tint(row.color),row.opacity);
      }
      if (draft) {
        path('regionDraft',index.path(history.keys),cells.tint(draft.color),draft.opacity,dialog.open?'none':'#12639a');
        path('regionPlus','','#70d9f8',0.68,'#08769b'); path('regionMinus','','#ff9999',0.8,'#b32745');
      }
    }
    function status(n=history.keys.size) {
      $('regionCount').textContent=`已选 ${n} 格`;
      for (const b of bar.querySelectorAll('button')) {
        const action=b.dataset.region;
        if (['add','subtract','pan'].includes(action)) b.setAttribute('aria-pressed',String(action===mode));
        b.disabled=(action==='undo' && !history.past.length) || (action==='redo' && !history.future.length) || (action==='done' && !history.keys.size);
      }
      stage.classList.toggle('region-drawing',selecting() && mode!=='pan');
    }
    function clear() {
      box.hidden=true; $('regionPlus')?.setAttribute('d',''); $('regionMinus')?.setAttribute('d','');
      if (draft) status();
    }
    const reset=cells.bindGestures(stage,{
      active:() => selecting() && mode!=='pan', clear,
      pinch(a,b) {
        const rect=stage.getBoundingClientRect();
        zoom(b.d/a.d,a.x-rect.left,a.y-rect.top); root.panByPx(b.x-a.x,b.y-a.y);
      },
      drag(start,end,commit) {
        if (!selecting() || !end) return;
        const r=stage.getBoundingClientRect();
        const point=p => {
          const w=root.MapViewport.screenToWorld(p.x-r.left,p.y-r.top);
          return {x:w.x/18,y:w.y/12.7};
        };
        const a=point(start), b=point(end), dx=Math.abs(start.x-end.x), dy=Math.abs(start.y-end.y);
        let diff;
        if (Math.max(dx,dy)<5) {
          const key=data.index.hitTest(b.x,b.y)?.cellKey;
          diff=history.diff(key?[key]:[],'toggle');
        } else {
          box.hidden=false;
          Object.assign(box.style,{left:Math.min(start.x,end.x)-r.left+'px',top:Math.min(start.y,end.y)-r.top+'px',width:dx+'px',height:dy+'px'});
          diff=history.diff(index.rect(a,b),mode);
        }
        if (commit) { history.commit(diff); updateSelection(); }
        else {
          $('regionPlus')?.setAttribute('d',index.path(diff.add)); $('regionMinus')?.setAttribute('d',index.path(diff.remove));
          status(history.keys.size+diff.add.length-diff.remove.length);
        }
      }
    });
    function updateSelection() { $('regionDraft')?.setAttribute('d',index.path(history.keys)); status(); }
    function cancel() {
      draft=history=filter=null; reset(); dialog.close(); dialog.replaceChildren();
      bar.hidden=true; tools.hidden=!index; stage.classList.remove('region-drawing','region-editing'); paint();
    }
    function begin(row) {
      if (!index || !prepare()) return;
      draft=row ? {...row} : {id:crypto.randomUUID(),event_code:ui.config.event_code,day:ui.day,map_id:ui.mapId,
        color:palette[5],opacity:0.65,note:'',name:'',cell_keys:[],visible:true,z:Math.max(Date.now(),(rows[0]?.z||0)+1)};
      history=cells.selection(draft.cell_keys.filter(k=>index.byKey.has(k)));
      mode='add'; tools.hidden=true; stage.classList.add('region-editing');
      if (row && history.keys.size) properties(); else adjust();
    }
    function adjust() { dialog.close(); bar.hidden=false; status(); paint(); }
    function panel(title,html) {
      dialog.innerHTML=`<header><h2 id="regionTitle">${title}</h2>${button('cancel','关闭')}</header>${html}`;
      if (!dialog.open) dialog.showModal();
    }
    function properties() {
      if (!history.keys.size) return;
      bar.hidden=true; stage.classList.remove('region-drawing');
      const selected=Array.from(history.keys,k=>index.byKey.get(k).c);
      const names=key=>esc([...new Set(selected.map(c=>c[key]))].join(' / '));
      panel('编辑标记区域',`<p class="region-summary">${names('hall')} · ${names('block')}　<strong>${selected.length} 个摊位格</strong></p>
        <label>区域名称<input id="regionName" maxlength="80" placeholder="留空自动命名"></label>
        <div class="region-colors">${palette.map((c,i)=>`<button type="button" data-color="${c}" aria-label="${labels[i]}"></button>`).join('')}</div>
        <div class="region-options"><label>自定义颜色<input id="regionColor" type="color"></label>
        <label>透明度 <output id="regionAlpha"></output><input type="range" id="regionOpacity" min="10" max="85"></label><span id="regionSample">预览</span></div>
        <label>区域备注<textarea rows="3" id="regionNote" maxlength="4000" placeholder="例如：下午回来扫街"></textarea></label>
        <footer>${button('adjust','继续调整范围')}${button('cancel','取消')}${button('save','保存区域','primary')}</footer>`);
      $('regionName').value=draft.name; $('regionNote').value=draft.note;
      $('regionColor').value=draft.color; $('regionOpacity').value=draft.opacity*100;
      for (const b of dialog.querySelectorAll('[data-color]')) b.style.backgroundColor=cells.tint(b.dataset.color);
      preview(); paint();
    }
    function preview() {
      draft.name=$('regionName').value; draft.note=$('regionNote').value;
      draft.color=$('regionColor').value; draft.opacity=Number($('regionOpacity').value)/100;
      $('regionAlpha').textContent=$('regionOpacity').value+'%';
      $('regionSample').style.backgroundColor=cells.tint(draft.color)+Math.round(255*draft.opacity).toString(16).padStart(2,'0');
      for (const b of dialog.querySelectorAll('[data-color]')) b.setAttribute('aria-pressed',String(b.dataset.color===draft.color));
      $('regionDraft')?.setAttribute('fill',cells.tint(draft.color)); $('regionDraft')?.setAttribute('fill-opacity',draft.opacity);
    }
    function keyOf(hit) {
      if (hit?.cellKey && index?.byKey.has(hit.cellKey)) return hit.cellKey;
      if (!hit?.cell_bbox || !data || hit.map_id!==ui.mapId) return null;
      const [x,y,u,v]=hit.cell_bbox; return data.index.hitTest((x+u)/2,(y+v)/2)?.cellKey;
    }
    function belongs(hit) {
      const key=keyOf(hit); return key && rows.some(row=>row.cell_keys.includes(key));
    }
    function link(pop,hit) {
      if (!belongs(hit) || draft || ui.editingRoute) return;
      const b=document.createElement('button'); b.type='button'; b.className='btn btn-sm'; b.textContent='查看所属区域';
      b.addEventListener('click',()=>{ pop.classList.remove('open'); listPanel(hit); }); pop.append(b);
    }
    function listPanel(hit) {
      filter=hit;
      const key=keyOf(hit), list=rows.filter(row=>!key || row.cell_keys.includes(key));
      panel(key?'所属标记区域':'我的标记区域',`<div class="region-actions">${button('new','＋ 新建','primary')}
        ${key?button('list','全部区域'):''}${hit?.cellKey?button('booth','添加此摊位'):''}${pending?'本机已保存 · 待同步':''}</div>`+
        (list.map(row=>`<article data-row="${esc(row.id)}"><strong><i></i>${esc(row.name)}</strong> · ${row.cell_keys.length}格 · ${row.visible?'显示':'隐藏'}
          <p>${esc(row.note || '暂无备注')}</p><div class="region-actions">${button('edit','编辑')}${button('locate','定位')}${button('visible',row.visible?'隐藏':'显示')}${button('up','上移')}${button('down','下移')}${button('delete','删除','danger')}</div></article>`).join('')||'<p>还没有标记，点「新建」后可多次框选。</p>'));
      dialog.querySelectorAll('article').forEach((el,i)=>{ el.querySelector('i').style.backgroundColor=cells.tint(list[i].color); });
    }
    function locate(row) {
      const cs=row.cell_keys.map(k=>index.byKey.get(k)?.c).filter(Boolean);
      if (!cs.length) return toast('本图暂无对应摊位');
      const min=k=>Math.min(...cs.map(c=>c[k])), max=k=>Math.max(...cs.map(c=>c[k]));
      const x=min('x0'), y=min('y0'), u=max('x1'), v=max('y1');
      cancel(); focus((x+u)/2,(y+v)/2,Math.min(78/(u-x),78/(v-y)));
    }
    async function persist(changes,close=false) {
      busy=true;
      const current=scope;
      try { await store.save(changes); if (current===scope && close) cancel(); }
      catch { toast('本机保存失败，请检查可用空间后重试'); }
      finally { busy=false; }
    }
    function action(name,id) {
      if (busy || !index) return;
      const i=rows.findIndex(r=>r.id===id), row=rows[i];
      switch (name) {
        case 'new': return begin();
        case 'list': return listPanel();
        case 'booth': { const hit=filter; cancel(); return add(hit); }
        case 'edit': return begin(row);
        case 'cancel': return cancel();
        case 'done': return properties();
        case 'adjust': return adjust();
        case 'save': return persist([{...draft,name:draft.name.trim()||`标记区域 ${rows.length+1}`,cell_keys:[...history.keys].sort()}],true);
        case 'locate': return locate(row);
        case 'visible': return persist([{...row,visible:!row.visible}]);
        case 'delete': if (confirm('仅删除此区域标记？清单和路线将保留。')) persist([{id,deleted:true}]); return;
        case 'up': case 'down': {
          const other=rows[i+(name==='up'?-1:1)];
          if (other) persist([{...row,z:other.z},{...other,z:row.z}]); return;
        }
        case 'add': case 'subtract': case 'pan': reset(); mode=name; status(); return;
        case 'undo': case 'redo': reset(); history[name](); updateSelection(); return;
      }
    }
    for (const node of [bar,tools,dialog]) node.addEventListener('click',e=>{
      e.stopPropagation(); const b=e.target.closest('button'); if (!b) return;
      if (b.dataset.color) { $('regionColor').value=b.dataset.color; preview(); }
      else action(b.dataset.region,b.closest('article')?.dataset.row);
    });
    dialog.addEventListener('input',preview);
    dialog.addEventListener('cancel',e=>{e.preventDefault(); action('cancel');});
    document.addEventListener('keydown',e=>{
      if (!draft && !dialog.open) return;
      if (e.key==='Escape') { e.preventDefault(); e.stopImmediatePropagation(); action('cancel'); return; }
      if (!selecting() || !(e.ctrlKey || e.metaKey) || !['z','y'].includes(e.key.toLowerCase())) return;
      e.preventDefault(); e.stopImmediatePropagation(); action(e.shiftKey || e.key.toLowerCase()==='y'?'redo':'undo');
    },true);
    return {mount,link,restore:store.restore,active:()=>!!draft,
      reset(){ store.reset(); rows=[]; index=data=null; scope=''; cancel(); },
      inspect(hit){ if (!draft && ui.mapMode==='pan' && belongs(hit)) { listPanel(hit); return true; } return false; }};
  }
  root.ComiketRegionEditor={create};
})(globalThis);
