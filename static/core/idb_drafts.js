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

  function store(indexedDB) {
    let pending;
    function open() {
      if (!pending) pending = new Promise((resolve, reject) => {
        const request = indexedDB.open("cmk-route-drafts", 1);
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

  function connect(ui, toast, build) {
    const access = store({open: (...args) => root.indexedDB.open(...args)});
    const scope = () => root.ComiketData?.isOffline && !ui.user ?
      key({config:ui.config,day:ui.day,user:{id:"native-local"}}) : key(ui);
    const core = root.ComiketRouteEditor;
    // The UI factory owns the editor. Capture only this synchronous construction, never a global session.
    let editor;
    const create = core.create;
    core.create = options => (editor = create(options));
    let view;
    try { view = build(); } finally { core.create = create; }
    const graph = () => {
      const nav = root.__COMIKET_NAV_GRAPH__;
      return nav?.event === ui.config?.event_code ? version(nav.graph_version) : null;
    };
    let sequence = 0;
    async function run(save) {
      const token = ++sequence, id = scope(), epoch = root.ComiketStartup?.epoch, owner = ui.user, base = ui.route;
      const current = () => token === sequence && owner === ui.user && epoch === root.ComiketStartup?.epoch && id === scope() && base === ui.route;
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
        document.getElementById("btnRouteEdit").click();
        const session = editor.state;
        if (!session || session.base !== base) return;
        await editor.preview({ order: draft.ordered_ids, locks: draft.locks || [], paths: draft.manual_paths,
          start: draft.start, end: draft.end });
        if (!current() || editor.state !== session || session.error || session.previewing) return;
        if ((draft.start || draft.end) && (!session.route.start && !session.route.end)) {
          view.reset();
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
    return view;
  }
  const api = { restore, store, key, connect };
  if (typeof module !== "undefined") module.exports = api;
  root.ComiketDrafts = api;
})(typeof window === "undefined" ? globalThis : window);
