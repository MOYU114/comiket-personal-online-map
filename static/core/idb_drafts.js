(function (root) {
  "use strict";
  const supported = row => row && typeof row === "object" && !Array.isArray(row) &&
    (row.draft_version === undefined || [1, 2].includes(row.draft_version));
  const version = value => typeof value === "string" && value.trim() ? value : null;
  const key = ({ user, config, day }) => user?.id != null && String(user.id) && config?.event_code &&
    Number.isInteger(day) && day > 0 ? JSON.stringify([String(user.id), config.event_code, day]) : null;

  // Only intent crosses the preview boundary. Even matching builds recompute all display paths.
  function restore(row, graphVersion) {
    if (!supported(row)) return { readOnly: true };
    const stale = !version(graphVersion) || graphVersion !== row.graph_version;
    const draft = { ...row, draft_version: 2, start: row.start ?? null, end: row.end ?? null };
    for (const field of ["route", "steps", "pts", "corridor_pts", "edit", "legs"]) delete draft[field];
    draft.manual_paths = (row.manual_paths || []).map(({ pts, corridor_pts, ...intent }) => intent);
    if (stale) {
      delete draft.segments;
      delete draft.transfers;
    }
    return { draft, stale };
  }

  function store(indexedDB, name = "cmk-route-drafts") {
    let pending;
    function open() {
      if (!pending) pending = new Promise((resolve, reject) => {
        const request = indexedDB.open(name, 1);
        request.onupgradeneeded = () => request.result.createObjectStore("drafts");
        request.onerror = () => reject(request.error);
        request.onsuccess = () => {
          const db = request.result;
          db.onversionchange = () => { db.close(); pending = null; };
          resolve(db);
        };
      }).catch(error => { pending = null; throw error; });
      return pending;
    }
    return async function access(id, patch, current) {
      if (!id || !current()) return;
      const db = await open();
      if (!current()) return;
      return new Promise((resolve, reject) => {
        const tx = db.transaction("drafts", patch ? "readwrite" : "readonly");
        const table = tx.objectStore("drafts");
        const request = table.get(id);
        let result;
        tx.onabort = () => reject(tx.error || new Error("草稿操作中止"));
        tx.oncomplete = () => resolve(current() ? result : undefined);
        request.onsuccess = () => {
          if (!current()) return;
          const previous = request.result;
          const [user_id, event_code, day] = JSON.parse(id);
          const valid = row => supported(row) && (row.user_id == null || String(row.user_id) === user_id) &&
            (row.event_code == null || row.event_code === event_code) && (row.day == null || row.day === day);
          if ((previous !== undefined && !valid(previous)) || (patch && !valid(patch))) {
            result = { readOnly: true };
            return;
          }
          result = previous ?? null;
          if (patch) {
            result = { ...previous, ...patch, user_id, event_code, day, draft_version: 2 };
            table.put(result, id);
          }
        };
      });
    };
  }

  function connect(ui, toast, editor, reset, native) {
    const access = store({open: (...args) => root.indexedDB.open(...args)});
    const scope = () => native && !ui.user ?
      key({config:ui.config,day:ui.day,user:{id:"native-local"}}) : key(ui);
    const graph = () => graphId(ui.config);
    let sequence = 0;
    async function run(save) {
      const token = ++sequence, id = scope(), epoch = root.ComiketStartup?.epoch, owner = ui.user, base = ui.route;
      const config = ui.config, booths = ui.booths;
      const current = () => token === sequence && owner === ui.user && epoch === root.ComiketStartup?.epoch &&
        config === ui.config && booths === ui.booths && id === scope() && base === ui.route;
      if (!id || !base?.edit || base.day !== ui.day || ui.routeLoading || base.is_dynamic_preview) return toast("请先加载当天动线");
      try {
        const state = editor.state;
        if (state?.saving || state?.previewing || state?.conflict) return toast("请先完成当前操作");
        if (save && (!state || !editor.checkBase())) return toast("请先编辑动线");
        const route = state?.route;
        const patch = save ? {
          version: state.base.edit.version, graph_version: version(route.graph_version) || graph(),
          start: route.start ?? null, end: route.end ?? null, preferred_side: route.preferred_side,
          ordered_ids: route.steps.map(step => step.booth_id), locks: route.edit.locks,
          manual_paths: editor.paths, segments: route.segments || [], transfers: route.transfers || [],
        } : null;
        const row = await access(id, patch, current);
        if (!current()) return;
        if (!row) return toast("当天没有本机草稿");
        if (row.readOnly) return toast("草稿版本或身份不兼容，已只读保留");
        if (save) return toast("草稿已保存到本机");
        if (editor.state) return toast("请先退出当前编辑再恢复");
        const { draft, stale } = restore(row, graph());
        if (!Array.isArray(draft.ordered_ids)) throw new Error();
        if (stale || draft.version !== base.edit.version) {
          if (!root.confirm("路网或计划版本变化或未知。保留草稿意图并重新规划？")) return;
        }
        const ids = order(ui.booths, ui.day, draft.ordered_ids);
        const replay = root.ComiketRoutePlan.replayPaths(draft.manual_paths, ui.booths, ids, ui.config);
        if (replay.invalid.length) return toast("部分手绘路径无法恢复，已保留原稿");
        document.getElementById("btnRouteEdit").click();
        const session = editor.state;
        if (!session || session.base !== base) return;
        await editor.preview({ order: ids, locks: draft.locks || [], paths: replay.paths,
          endpoints: { start: draft.start, end: draft.end } });
        if (!current() || editor.state !== session || session.error || session.previewing) return;
        if ((draft.start && !session.route.start) || (draft.end && !session.route.end)) {
          reset();
          return toast("当前版本尚不支持草稿端点，已保留原稿");
        }
        if (draft.preferred_side && draft.preferred_side !== session.route.preferred_side) editor.prefer(draft.preferred_side);
        toast("已重新预览，尚未确认生效");
      } catch (_) { if (current()) toast("本机草稿操作失败，请重试"); }
    }
    for (const [anchor, label, save] of [["btnDraftSave", "存到本机", true], ["btnRouteEdit", "恢复本机草稿", false]]) {
      const button = document.createElement("button");
      button.id = save ? "localDraftSave" : "localDraftRestore";
      button.type = "button";
      button.className = "btn btn-sm";
      button.textContent = label;
      button.addEventListener("click", () => run(save));
      document.getElementById(anchor).after(button);
    }
  }
  const plans = store({open:(...args)=>root.indexedDB.open(...args)}, 'cmk-confirmed-plans');
  function graphId(config) {
    const nav = root.__COMIKET_NAV_GRAPH__;
    if (!nav || nav.event !== config.event_code ||
        (config.graph_version != null && config.graph_version !== nav.graph_version)) return null;
    return version(nav.graph_version);
  }
  function order(booths, day, ids = []) {
    const selected = booths.filter(b=>b.day===day && b.priority!=='NONE');
    const left = new Set(selected.map(b=>b.id));
    const prior = ids.length ? ids : selected.filter(b => b.route_order > 0)
      .sort((a, b) => a.route_order - b.route_order).map(b => b.id);
    return [...prior.filter(id=>left.delete(id)),...left];
  }
  async function remember(ui, route, current) {
    if (!route || route.offline || route.is_dynamic_preview || route.day!==ui.day || !route.edit || !current()) return;
    const id=key(ui);
    if (!id) return;
    const ids=route.steps.map(s=>s.booth_id);
    if (!route.edit.fixed && JSON.stringify(ids)!==JSON.stringify(order(ui.booths,ui.day))) return;
    const manual_paths = route.manual_paths?.length ? route.manual_paths : route.edit.manual_paths || [];
    if (route.edit.invalid_manual_paths?.length || route.steps.some(s=>s.manual_path) && !manual_paths.length) return;
    const row = { ordered_ids: ids, graph_version: version(route.graph_version) || graphId(ui.config),
      start: route.start ?? null, end: route.end ?? null, manual_paths,
      locks: route.edit.locks || [], route, booths: JSON.stringify(ui.booths) };
    await plans(id, row, () => current() && id === key(ui)).catch(() => root.ComiketStartup?.emit('idb', 'plan-write-failed'));
  }
  async function readPlan(user,config,day,current) {
    // A blocked IndexedDB upgrade must not delay M31's server request indefinitely.
    let timer;
    try {
      const row = await Promise.race([
        plans(key({user, config, day}), null, current).catch(() => null),
        new Promise(resolve => { timer = setTimeout(() => resolve(null), 500); }),
      ]);
      return current() && Array.isArray(row?.ordered_ids) && row.route?.day === day ? row : null;
    } finally { clearTimeout(timer); }
  }
  function rebuild(row,booths,day,config,ticketType) {
    // Old account snapshots can still contain rows from an earlier event.
    booths = booths.filter(b => !b.event_code || b.event_code === config.event_code);
    const graph = graphId(config);
    const maps = root.__COMIKET_NAV_GRAPH__?.maps;
    if (graph && graph===row?.graph_version && row.booths===JSON.stringify(booths) &&
        (!ticketType || ticketType===row.route.ticket_type) &&
        Array.isArray(row.route.steps) && row.route.steps.every(step => maps?.[step.booth?.map_id]) &&
        [row.start, row.end].every(point => !point || maps?.[point.map_id]) &&
        JSON.stringify(row.route.steps.map(s => s.booth_id)) === JSON.stringify(order(booths, day, row.ordered_ids))) {
      return { ...row.route, offline: true };
    }
    const options={day,config,mode:'custom',keepCompleted:true,orderedIds:order(booths,day,row?.ordered_ids),
      start:row?.start ?? null,end:row?.end ?? null,ticketType:ticketType || row?.route.ticket_type || 'early'};
    const intent = row ? restore(row, graph).draft.manual_paths : [];
    const replay = root.ComiketRoutePlan.replayPaths(intent, booths, options.orderedIds, config);
    const args = {...options, editorLegs: replay.editorLegs};
    let route;
    if (root.ComiketRoutePlan.planEndpoints) {
      const ranks = new Map(options.orderedIds.map((id,i)=>[id,i+1]));
      const ranked = booths.map(b=>({...b,route_order:ranks.get(b.id)}));
      try {
        route = root.ComiketRoutePlan.planEndpoints(ranked, {...args, allowEmpty:true,
          endpoints:{start:options.start,end:options.end}});
      } catch (_) { /* Missing maps must not hide the checklist or other halls. */ }
    }
    route ||= root.ComiketRouter.planRoute(booths,args);
    route.offline = true;
    if ((options.start && !route.start) || (options.end && !route.end)) {
      route.warnings.push({level: 'warn', message: '部分自选起终点暂时不可用，已保留原计划。'});
    }
    if (replay.invalid.length) route.warnings.push({level: 'warn', message: '部分手绘路径暂时无法恢复，已保留原计划。'});
    route.manual_paths = replay.paths;
    route.preferred_side = row?.route.preferred_side ?? route.preferred_side;
    route.edit = {fixed:!!row?.route.edit?.fixed, version:'offline', side_version:'offline',
      locks:row?.locks || [], invalid_locks:row?.locks || [], manual_paths:replay.paths, invalid_manual_paths:replay.invalid};
    return route;
  }
  function checklistRoute(booths, day, config, server) {
    const route = rebuild(null, booths, day, config, server.ticket_type);
    delete route.offline;
    route.edit = server.edit;
    route.preferred_side = server.preferred_side;
    return route;
  }
  const api = { restore, store, key, connect, order, remember, readPlan, rebuild, checklistRoute };
  if (typeof module !== "undefined") module.exports = api;
  root.ComiketDrafts = api;
})(typeof window === "undefined" ? globalThis : window);
