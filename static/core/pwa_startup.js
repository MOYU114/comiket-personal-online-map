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
  const remaining = ms => Math.max(0,ms-performance.now());
  const binding = "cmk.offline.owner";
  let local = false, dirty = false, reconnecting = false;
  let generation = 0;
  let retryTimer, attempts = 0;
  const channel = typeof BroadcastChannel === "function" ? new BroadcastChannel("cmk-auth-change") : null;
  function scheduleRecovery() {
    clearTimeout(retryTimer);
    if (!local || !navigator.onLine) return;
    // One delayed check, including captive networks where online never fires.
    if (attempts < 3) retryTimer=setTimeout(reconnect, [2500,8000,20000][attempts++]);
  }
  function bind(id) {
    if (id) generation++;
    try {
      if (id) sessionStorage.setItem(binding, String(id));
      else sessionStorage.removeItem(binding);
    } catch (_) {}
  }
  function notice(text) {
    const bar = document.getElementById("cmkConnection") || document.createElement("button");
    bar.id = "cmkConnection";
    bar.type = "button";
    bar.style.cssText = "position:fixed;bottom:72px;left:12px;z-index:1600;padding:9px;background:white;color:#164598;border:1px solid #164598;border-radius:8px";
    bar.textContent = text;
    if (!bar.isConnected) { bar.addEventListener("click", reconnect); document.body.append(bar); }
  }
  async function reconnect() {
    if (!local || reconnecting || !navigator.onLine) return;
    reconnecting = true;
    const owner = ui.user;
    try {
      const response = await fetch("/api/auth/me",{cache:"no-store", signal:AbortSignal.timeout(4500)});
      if (owner !== ui.user || !local) return;
      if (!response.ok && response.status !== 401) return;
      const me = response.status === 401 ? {authenticated:false} : await response.json();
      if (owner !== ui.user || !local) return;
      if (me.authenticated === false || (me.user?.id && me.user.id !== owner.id)) {
        revoke(); handleUnauthorized(); return;
      }
      if (me.authenticated !== true || me.user?.id !== owner.id) return;
      ui.authState = "authenticated";
      const pending = await ComiketIDBStore.getStore().listPending(owner.id);
      if (owner !== ui.user) return;
      if (pending.length) await window.__COMIKET_WEB_PROVIDER__?.replayPending();
      if (owner !== ui.user) return;
      if (pending.length || dirty || ui.routeDraft) {
        notice("已联网 · 保留当前清单"); emit("identity","reverified"); return;
      }
      await loadUserData();
      if (owner === ui.user) { local=false; document.getElementById("cmkConnection")?.remove(); }
    } catch (_) { if (local) notice("离线清单 · 重新连接"); }
    finally { reconnecting=false; if (local && ui.authState==="offline") scheduleRecovery(); }
  }
  function revoke() {
    generation++;
    clearTimeout(retryTimer);
    dirty=false;
    local=false; bind(null); document.getElementById("cmkConnection")?.remove();
  }
  function announce() { channel?.postMessage("invalidate"); }
  if (channel) channel.onmessage = event => {
    if (event.data !== "invalidate") return;
    revoke();
    if (window.__COMIKET_UI__?.user) {
      clearSessionState();
      openAuthOverlay("其他窗口已变更登录状态，请重新验证");
    }
  };
  // Local display only. Shared IndexedDB metadata cannot grant a tab access.
  async function authorizedLocal(store, expected, epoch = generation) {
    try {
      const id = sessionStorage.getItem(binding);
      if (!id || epoch !== generation || (expected != null && String(expected) !== id)) return null;
      const [me, user] = await Promise.all([store.getMeta("auth_me"), store.getMeta("auth_user")]);
      if (epoch !== generation || sessionStorage.getItem(binding) !== id ||
          me?.authenticated !== true || !me.user?.id || !user?.id ||
          String(me.user.id) !== id || String(user.id) !== id ||
          (window.__COMIKET_UI__?.user && String(window.__COMIKET_UI__.user.id) !== id)) return null;
      return {...me, offline:true};
    } catch (_) { return null; }
  }
  async function restore(provider, epoch) {
    const store = ComiketIDBStore.getStore();
    const id = sessionStorage.getItem(binding);
    const cfg = await store.getMeta("config");
    if (generation !== epoch || ui.user || finished || !cfg?.maps || !cfg.event_code) return;
    applyConfig(cfg); buildDayTabs(); renderMap(); emit("map","public");
    if (!id) return;
    const grant = await authorizedLocal(store,id,epoch);
    if (!grant || finished || ui.user) return;
    const user = grant.user;
    const [snapshot,ops] = await Promise.all([store.getSnapshot(id),store.listPending(id)]);
    if (String(snapshot?.userId)!==id || !Array.isArray(snapshot.booths) || !(await authorizedLocal(store,id,epoch))) return;
    const day = ui.day;
    let route;
    try { route = await provider.localRoute({day},id); } catch (_) { /* Keep the authorized list visible. */ }
    if (finished || ui.user || sessionStorage.getItem(binding)!==id || !(await authorizedLocal(store,id,epoch))) return;
    if (generation !== epoch || finished || ui.user || ui.config?.event_code !== cfg.event_code) return;
    local=true; ui.user=user; ui.authState="offline";
    ui.booths=ComiketIDBStore.applyPendingOps(snapshot.booths,ops);
    renderUserArea(); buildDayTabs();
    if (route && route.day === day && ui.day === day && !ui.routeDraft) displayConfirmedRoute(route);
    else renderAll();
    window.ComiketOffline?.refreshStatus?.().catch(()=>{});
    emit("offline","restored");
    document.getElementById("startupStage")?.remove();
    notice("本地清单 · 正在验证");
    for (const event of ["input","change","pointerdown"]) document.addEventListener(event,e=>{if(local && e.target.id!=="cmkConnection")dirty=true;},true);
  }
  async function begin(provider, read) {

    const epoch=generation;
    const identity=read("/api/auth/me",{skipAuthRedirect:true}).then(me=>{
      if (generation===epoch && !me.offline && (me.authenticated===false || (local && me.user?.id!==ui.user?.id))) {
        generation++; bind(null);
        if (local) clearSessionState();
        openAuthOverlay(me.session_expired ? "登录状态已过期，请重新登录" : "请登录");
        ui.authState=me.session_expired ? "expired" : "anonymous";
      }
      return me;
    });
    const network=Promise.all([read("/api/config",{skipAuthRedirect:true}),identity]);
    const cached=restore(provider,epoch).catch(()=>emit("offline","unavailable"));
    try {
      const [cfg,me]=await network;
      if (generation!==epoch && (me.authenticated!==false || ui.user)) return null;
      if (me.offline && !(await authorizedLocal(ComiketIDBStore.getStore(),me.user?.id,epoch))) throw new Error("离线身份不可用");
      if (!local && !me.offline) generation++;
      if (me.offline) await Promise.race([cached,new Promise(resolve=>setTimeout(resolve,80))]);
      if (local && me.offline) { scheduleRecovery(); return null; }
      if (local && (!me.authenticated || me.user?.id!==ui.user?.id)) {revoke();clearSessionState();}
      if (local && me.authenticated && me.user.id===ui.user?.id && (dirty || ui.routeDraft || (await ComiketIDBStore.getStore().listPending(me.user.id)).length)) {
        ui.authState="authenticated";notice("已联网 · 保留当前清单");return null;
      }
      local=false; document.getElementById("cmkConnection")?.remove();
      return [cfg,me];
    } catch(err) {
      if (err.status===401) { revoke(); throw err; }
      if (!local) throw err;
      notice("本地清单 · 重新连接"); scheduleRecovery(); return null;
    }
  }
  window.addEventListener("online",reconnect);
  window.addEventListener("focus",reconnect);
  try {new PerformanceObserver(list=>{for(const e of list.getEntries()) if(e.name==="first-contentful-paint")emit("fcp","paint",0,e.startTime);}).observe({type:"paint",buffered:true});} catch (_) {}
  const timers = [setTimeout(()=>{ slow=true; progress(); },remaining(3000)),setTimeout(()=>{if(local)notice("本地清单 · 重新连接");},remaining(8000)),setTimeout(()=>{
    if (local) notice("本地清单 · 重新连接");
    else if (!finished) window.ComiketStartupGuard.showPanel(description());
  },remaining(15000))];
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
        const timer = setTimeout(()=>ctl.abort(),finished ? (attempt ? 7000:8000) : remaining(attempt ? 15000 : 8000));
        try {
          const res = await fetch(url,{...options,signal:ctl.signal,cache:'no-store'});
          const data = await res.json().catch(err=>{ if (res.ok || ctl.signal.aborted) throw err; return {}; });
          if (res.ok && (!data || (stage==='identity' && !(data.authenticated===false || (data.authenticated===true && data.user?.id))) ||
              (stage==='booths' && !Array.isArray(data.booths)) || (stage==='config' && !data.event_code) || (stage==='route' && !Array.isArray(data.steps)))) throw new SyntaxError('invalid payload');
          emit(stage,res.ok ? 'ok' : `http_${res.status}`,start);
          return [res,data];
        } catch(err) {
          if (!attempt && ctl.signal.aborted && (finished || remaining(15000)>0)) { emit(stage,'retry',start); continue; }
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
        if (owner !== window.__COMIKET_UI__.user || !(await authorizedLocal(store,owner.id)) || owner !== window.__COMIKET_UI__.user) return;
        const list = document.createElement('div');
        list.style.cssText='max-height:50vh;overflow:auto;white-space:pre-wrap';
        list.textContent = ComiketIDBStore.applyPendingOps(snap.booths,ops).map(b=>`${b.booth} ${b.artist}`).join('\n') || '离线清单为空';
        btn.replaceWith(list);
      });
      actions.append(btn);
    } catch (_) { emit('idb','unavailable'); }
  }
  window.ComiketStartup = { authorizedLocal, get epoch(){return generation;}, begin, bind, revoke, announce, request, emit, stop, offerOffline, description, snapshot:()=>events.slice() };
})();
