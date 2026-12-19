// M28: only the four idempotent startup reads have a retry budget.
(() => {
  const labels = {core:'核心资源', config:'活动配置', identity:'验证登录状态', booths:'展位清单', route:'动线', map:'地图', idb:'离线存储'};
  const paths = {'/api/config':'config','/api/auth/me':'identity','/api/booths':'booths','/api/route':'route'};
  const active = new Set();
  const events = [];
  let phase = 'core', slow = false, finished = false;
  const nav = performance.getEntriesByType('navigation')[0];
  function emit(stage, status, start = 0, end = performance.now()) {
    const detail = Object.freeze({stage, status, durationMs:Math.max(0, Math.round(end-start)), build:window.__CMK_BUILD__});
    events.push(detail);
    if (events.length > 32) events.shift();
    performance.mark(`cmk:${stage}:${status}`);
    window.dispatchEvent(new CustomEvent('comiket:pwa-startup',{detail}));
  }
  emit('navigation','html',0,nav?.responseStart);
  emit('sw',nav?.workerStart ? 'controlled':'direct',nav?.workerStart || nav?.responseStart,nav?.responseStart);
  const description = () => [...active].map(s=>labels[s]).join('、') || labels[phase] || '启动';
  function progress() {
    if (!slow || finished || !document.body) return;
    const el = document.getElementById('startupStage') || document.createElement('div');
    el.id = 'startupStage';
    el.setAttribute('role','status');
    el.style.cssText = 'position:fixed;top:12px;left:12px;z-index:2147482999;padding:12px;background:#fff;color:#153254;border:1px solid #94a3b8;border-radius:8px';
    el.textContent = `正在加载：${description()}`;
    if (!el.isConnected) document.body.append(el);
  }
  const timers = [setTimeout(()=>{ slow=true; progress(); },3000),setTimeout(()=>{
    if (!finished) window.ComiketStartupGuard.showPanel(description());
  },15000)];
  function stop() {
    finished = true;
    timers.forEach(clearTimeout);
    document.getElementById('startupStage')?.remove();
    emit('interactive','ready');
  }
  async function request(url, options) {
    const path = url.split('?')[0];
    const stage = (options.method || 'GET') === 'GET' && paths[path];
    if (!stage || options.signal) {
      const res = await fetch(url,options);
      return [res,await res.json().catch(()=>({}))];
    }
    const start = performance.now();
    phase = stage;
    active.add(stage);
    progress();
    try {
      for (let attempt=0; attempt<2; attempt++) {
        const ctl = new AbortController();
        const timer = setTimeout(()=>ctl.abort(),attempt ? 7000:8000);
        try {
          const res = await fetch(url,{...options,signal:ctl.signal,cache:'no-store'});
          const data = await res.json().catch(err=>{ if (res.ok || ctl.signal.aborted) throw err; return {}; });
          if (res.ok && (!data || (stage==='identity' && !(data.authenticated===false || (data.authenticated===true && data.user?.id))) ||
              (stage==='booths' && !Array.isArray(data.booths)) || (stage==='config' && !data.event_code) || (stage==='route' && !Array.isArray(data.steps)))) throw new SyntaxError('invalid payload');
          emit(stage,res.ok ? 'ok' : `http_${res.status}`,start);
          return [res,data];
        } catch(err) {
          if (!attempt && ctl.signal.aborted) { emit(stage,'retry',start); continue; }
          emit(stage,ctl.signal.aborted ? 'timeout' : err instanceof SyntaxError ? 'invalid':'network',start);
          if (ctl.signal.aborted) {
            // Only our own expired GET budget may trigger offline reads.
            throw Object.assign(new Error("读取超时"), {name:"NetworkError", code:"CMK_READ_TIMEOUT"});
          }
          throw err;
        } finally { clearTimeout(timer); }
      }
    } finally { active.delete(stage); progress(); }
  }
  // A manually selected snapshot is a local view, never an authenticated response.
  async function offerOffline(actions) {
    const owner = window.__COMIKET_UI__?.user;
    if (!owner || !window.ComiketIDBStore) return;
    const store = ComiketIDBStore.getStore();
    try {
      const snap = await store.getSnapshot(owner.id);
      if (!snap || !Array.isArray(snap.booths)) return;
      const btn = document.createElement('button');
      btn.textContent = '查看离线清单';
      btn.addEventListener('click',async()=>{
        const ops = await store.listPending(owner.id);
        if (owner !== window.__COMIKET_UI__.user || (await store.getMeta('auth_user'))?.id !== owner.id) return;
        const list = document.createElement('div');
        list.style.cssText='max-height:50vh;overflow:auto;white-space:pre-wrap';
        list.textContent = ComiketIDBStore.applyPendingOps(snap.booths,ops).map(b=>`${b.booth} ${b.artist}`).join('\n') || '离线清单为空';
        btn.replaceWith(list);
      });
      actions.append(btn);
    } catch (_) { emit('idb','unavailable'); }
  }
  window.ComiketStartup = { request, emit, stop, offerOffline, description, snapshot:()=>events.slice() };
})();
