window.createHallEntrances = function ({ ui, api, provider, escapeHtml, showToast, renderMap, applyRoute, mapModeCtrl }) {
  const panel = document.getElementById("hallPanel");
  const origin = document.getElementById("dayOrigin");
  const svg = document.getElementById("mapSvg");
  const stage = document.getElementById("mapStageWrap");
  const router = window.ComiketRouter;
  provider ??= window.ComiketDataProvider.createWebApiProvider({ apiFetch: api });
  const starts = {};
  const ends = {};
  const orders = {};
  const visits = new Map();
  let context = null;
  let hallSettingsOpen = false;
  const gatePanel = document.getElementById("venueGatePanel");
  const gateToggle = document.getElementById("venueGateToggle");
  const gateSummary = document.getElementById("venueGateSummary");
  let gateOpen = false;

  function syncGateShell(summary = "未设置") {
    if (gateSummary) gateSummary.textContent = summary;
    if (gateToggle) {
      gateToggle.setAttribute("aria-expanded", String(gateOpen));
      gateToggle.querySelector(".venue-gate-chevron")?.replaceChildren(document.createTextNode(gateOpen ? "▴" : "▾"));
    }
    if (gatePanel) gatePanel.hidden = !gateOpen;
  }

  gateToggle?.addEventListener("click", event => {
    event.stopPropagation();
    gateOpen = !gateOpen;
    syncGateShell(gateSummary?.textContent || "未设置");
  });
  const phone = window.matchMedia?.("(max-width: 768px)");
  const bar = gatePanel?.closest?.(".route-bar");
  function placeHallControls() {
    if (!bar) return;
    // Move the original nodes, preserving their listeners and pending choices.
    if (phone.matches) bar.before(origin, panel);
    else gatePanel.append(origin, panel);
    gateOpen = !phone.matches && Boolean(draft || picking);
    syncGateShell(gateSummary.textContent);
  }

  // Capture before a click on a door or a list item can rebuild the panel.
  document.addEventListener("click", event => {
    if (!gateOpen || phone?.matches || draft || picking ||
        event.composedPath().includes(gateToggle.parentElement)) return;
    gateOpen = false;
    syncGateShell(gateSummary.textContent);
  }, true);

  function mountHallSettings() {
    // While placing a start or reviewing a door, keep confirm/cancel reachable.
    if (picking || draft) return;
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "hall-settings-toggle";
    toggle.setAttribute("aria-controls", "hallSettingsBody");
    const body = document.createElement("div");
    body.id = "hallSettingsBody";
    body.append(...panel.childNodes);
    function sync() {
      toggle.setAttribute("aria-expanded", String(hallSettingsOpen));
      toggle.textContent = "入馆 · 起点 · 出馆";
      const label = document.createElement("span");
      label.textContent = hallSettingsOpen ? "收起 ↑" : "展开 ↓";
      toggle.append(label);
    }
    toggle.addEventListener("click", event => {
      event.stopPropagation();
      hallSettingsOpen = !hallSettingsOpen;
      sync();
      panel.scrollTop = 0;
    });
    sync();
    panel.append(toggle, body);
  }

  let expanded = false;
  let expandedExit = false;
  let picking = false;
  let draft = null;
  if (phone) {
    if (phone.matches) placeHallControls();
    phone.addEventListener?.("change", placeHallControls);
  }
  let request = 0;
  let refreshId = 0;
  let originalView = null;
  let region = "";
  let ticketTime = "";
  let owner = ui.user?.id;
  let eventCode = ui.config?.event_code;
  let session = 0;
  let localRevision = 0;
  let saveChain = Promise.resolve();
  loadChoices();
  loadServerChoices();

  function enabled() {
    return Boolean(ui.config?.event_code && ui.config.hall_entrances?.event_code === ui.config.event_code);
  }

  function cancel(restore = false) {
    request++;
    picking = false;
    expanded = false;
    expandedExit = false;
    draft = null;
    stage.classList.remove("hall-picking");
    if (restore && originalView) window.MapViewport.restoreViewBox(originalView);
    originalView = null;
  }

  function reset() {
    session++;
    localRevision = 0;
    refreshId++;
    cancel();
    owner = ui.user?.id;
    eventCode = ui.config?.event_code;
    context = null;
    visits.clear();
    expandedExit = false;
    for (const day of Object.keys(starts)) delete starts[day];
    for (const day of Object.keys(ends)) delete ends[day];
    for (const day of Object.keys(orders)) delete orders[day];
    loadChoices();
    loadServerChoices();
    panel.replaceChildren();
    panel.hidden = true;
    origin.hidden = false;
    origin.querySelector("select").disabled = false;
    region = ticketTime = "";
    if ((Object.keys(starts).length || Object.keys(ends).length) && enabled()) scheduleRefresh();
  }

  function syncRoute(route) {
    if (!route?.day || !Array.isArray(route.steps)) return;
    orders[route.day] = route.steps.map(step => step.booth_id);
    persistChoices();
  }

  function storeKey() {
    return eventCode ? `comiket:hall-visits:v1:${eventCode}:${owner || "anonymous"}` : "";
  }

  function choicesPayload() {
    return { starts: { ...starts }, ends: { ...ends }, orders: { ...orders } };
  }

  function applyChoices(data) {
    for (const day of Object.keys(starts)) delete starts[day];
    for (const day of Object.keys(ends)) delete ends[day];
    for (const day of Object.keys(orders)) delete orders[day];
    for (const [day, choices] of Object.entries(data?.starts || {})) {
      if (choices && typeof choices === "object" && Object.keys(choices).length) starts[day] = choices;
    }
    for (const [day, choices] of Object.entries(data?.ends || {})) {
      if (choices && typeof choices === "object" && Object.keys(choices).length) ends[day] = choices;
    }
    for (const [day, ids] of Object.entries(data?.orders || {})) {
      if (Array.isArray(ids) && ids.length) orders[day] = ids;
    }
  }

  function loadChoices() {
    const key = storeKey();
    if (!key || typeof localStorage === "undefined") return;
    try {
      applyChoices(JSON.parse(localStorage.getItem(key) || "{}"));
    } catch (_) {}
  }

  function persistLocal() {
    const key = storeKey();
    if (!key || typeof localStorage === "undefined") return;
    try {
      localStorage.setItem(key, JSON.stringify(choicesPayload()));
    } catch (_) {}
  }

  function currentSession(epoch) {
    return session === epoch && owner === ui.user?.id && eventCode === ui.config?.event_code;
  }

  function persistChoices() {
    const epoch = session;
    if (!currentSession(epoch)) return saveChain;
    localRevision++;
    persistLocal();
    if (owner && typeof provider.saveVenueChoices === "function") {
      const payload = JSON.parse(JSON.stringify(choicesPayload()));
      saveChain = saveChain.then(() => {
        if (currentSession(epoch)) return provider.saveVenueChoices(payload);
      }).catch(() => {});
    }
    return saveChain;
  }

  function scheduleRefresh() {
    const epoch = session;
    const revision = localRevision;
    if (typeof window === "undefined" || typeof window.refreshRouteAndRender !== "function" || !ui.config || !ui.day) return;
    setTimeout(() => {
      if (currentSession(epoch) && revision === localRevision &&
          (Object.keys(starts).length || Object.keys(ends).length)) {
        window.refreshRouteAndRender().catch?.(() => {});
      }
    }, 0);
  }

  async function loadServerChoices() {
    if (!owner || eventCode !== (ui.config?.event_code || eventCode) || typeof provider.loadVenueChoices !== "function") return;
    const epoch = session;
    const revision = localRevision;
    let remote;
    try {
      remote = await provider.loadVenueChoices();
    } catch (_) {
      return;
    }
    if (!currentSession(epoch) || revision !== localRevision) return;
    const hasRemote = Boolean(remote && ((remote.starts && Object.keys(remote.starts).length) ||
      (remote.ends && Object.keys(remote.ends).length) || (remote.orders && Object.keys(remote.orders).length)));
    const hasLocal = Boolean(Object.keys(starts).length || Object.keys(ends).length || Object.keys(orders).length);
    if (hasRemote) {
      const before = JSON.stringify(choicesPayload());
      applyChoices(remote);
      const changed = before !== JSON.stringify(choicesPayload());
      persistLocal();
      if (changed) scheduleRefresh();
    } else if (hasLocal) {
      persistChoices();
    }
  }

  function checkSession() {
    if (owner !== ui.user?.id || eventCode !== ui.config?.event_code) reset();
  }

  function params(day) {
    return { day, entryId: ui.entryByDay[day], mode: ui.routeMode,
      ticketType: ui.ticketByDay ? ui.ticketByDay[day] : ui.ticketType };
  }

  function localPlan(options) {
    const booths = ui.booths.filter(booth => !("event_code" in booth) || booth.event_code === ui.config.event_code);
    return router.planRoute(booths, { ...options, config: ui.config, keepCompleted: true, plannerWeights: ui.plannerWeights });
  }

  function plan(options) {
    if (provider.isOffline || navigator.onLine !== false) return provider.planRoute(options);
    if (!ui.config.nav_graph && !router.loadNavGraph(ui.config.event_code)) throw new Error("离线路网尚未就绪");
    if (!ui.plannerWeights) throw new Error("离线规划设置尚未就绪");
    return localPlan(options);
  }

  function remember(day, choices, route, endChoices) {
    if (choices && Object.keys(choices).length) {
      starts[day] = choices;
      orders[day] = route.steps.map(step => step.booth_id);
    } else if (!endChoices || !Object.keys(endChoices).length) {
      delete starts[day];
      delete orders[day];
    } else {
      orders[day] = route.steps.map(step => step.booth_id);
    }
    if (endChoices !== undefined) {
      if (endChoices && Object.keys(endChoices).length) ends[day] = endChoices;
      else delete ends[day];
    }
    persistChoices();
  }

  async function recalculate(options, valid) {
    const choices = starts[options.day] || {};
    const endChoices = ends[options.day] || {};
    const hasStarts = Object.keys(choices).length > 0;
    const hasEnds = Object.keys(endChoices).length > 0;
    if (!hasStarts && !hasEnds) return { route: await plan(options), choices: {}, endChoices: {} };
    try {
      return { route: await plan({ ...options, visitStarts: choices, visitEnds: endChoices }), choices, endChoices };
    } catch (error) {
      if (!valid() || (!provider.isOffline && navigator.onLine !== false && error.status !== 400)) throw error;
    }
    let route = await plan(options);
    const retained = {};
    const orderedIds = route.steps.map(step => step.booth_id);
    for (const { visit_key: key } of route.steps) {
      if (!valid()) return null;
      if (!key || !choices[key]) continue;
      try {
        route = await plan({ ...options, orderedIds, visitStarts: { ...retained, [key]: choices[key] }, visitEnds: {} });
        retained[key] = choices[key];
      } catch (error) {
        if (!provider.isOffline && navigator.onLine !== false && error.status !== 400) throw error;
      }
    }
    const retainedEnds = {};
    for (const key of Object.keys(endChoices)) {
      if (!valid()) return null;
      if (!route.steps.some(step => step.departure?.visit_key === key)) continue;
      try {
        route = await plan({ ...options, orderedIds: route.steps.map(step => step.booth_id),
          visitStarts: retained, visitEnds: { ...retainedEnds, [key]: endChoices[key] } });
        retainedEnds[key] = endChoices[key];
      } catch (error) {
        if (!provider.isOffline && navigator.onLine !== false && error.status !== 400) throw error;
      }
    }
    return { route, choices: retained, endChoices: retainedEnds };
  }

  async function refresh(day, orderedIds) {
    checkSession();
    cancel();
    const token = ++refreshId;
    const options = params(day);
    const { user, config, booths, route, day: visibleDay } = ui;
    const previous = starts[day];
    const previousEnds = ends[day];
    const valid = () => token === refreshId && user === ui.user && config === ui.config && booths === ui.booths &&
      route === ui.route && previous === starts[day] && previousEnds === ends[day] &&
      visibleDay === ui.day && day === (ui.day || 1) &&
      options.ticketType === params(day).ticketType && options.entryId === ui.entryByDay[day] && options.mode === ui.routeMode;
    let result;
    try {
      result = await recalculate({ ...options, orderedIds }, valid);
    } catch (error) {
      if (!valid()) return null;
      throw error;
    }
    if (!valid() || !result || result.route.day !== day) return null;
    if ((previous && Object.keys(result.choices).length < Object.keys(previous).length) ||
        (previousEnds && Object.keys(result.endChoices || {}).length < Object.keys(previousEnds).length)) {
      showToast("部分到访、入馆或出馆条件已变化，请重新选择");
    }
    remember(day, result.choices, result.route, result.endChoices || {});
    return result.route;
  }

  function exportOptions(day) {
    checkSession();
    const hasChoices = Object.keys(starts).length || Object.keys(ends).length;
    if (!hasChoices || (day && !starts[day] && !ends[day])) return null;
    const startOptions = day ? (starts[day] ? { [day]: starts[day] } : {}) : starts;
    const endOptions = day ? (ends[day] ? { [day]: ends[day] } : {}) : ends;
    const orderOptions = day ? (orders[day] ? { [day]: orders[day] } : {}) : orders;
    return {
      visit_starts_by_day: startOptions,
      visit_ends_by_day: endOptions,
      ordered_ids_by_day: orderOptions,
    };
  }

  function visit() {
    const route = ui.routeDraft || ui.route;
    const all = ui.day && route?.day === ui.day ? route.steps.filter(step => step.booth.map_id === ui.mapId && !step.booth.bought) : [];
    const steps = all.filter(step => step.visit_key && step.arrival);
    const key = `${ui.day}|${ui.mapId}`;
    const current = steps.find(step => step.visit_key === visits.get(key)) || steps[0];
    const doors = current ? current.arrival.candidates || [] : router.availableEntrances(ui.config, ui.mapId, ui.day);
    const endStep = current ? all.find(step => step.departure?.visit_key === current.visit_key) : null;
    const departure = endStep?.departure || current?.departure || null;
    const exits = current ? departure?.candidates || [] : router.availableExits(ui.config, ui.mapId, ui.day);
    return { current, steps, key, doors, departure, endStep, exits };
  }

  function blocked() {
    if (ui.editingRoute || ui.routeDraft) return "请先确认或取消动线草稿";
    if (ui.routeLoading) return "正在更新动线";
    if (ui.route?.edit?.invalid_locks?.length) return "请先修复失效的锁定路段";
    if (ui.route?.is_dynamic_preview || window.ComiketRerouteUi?.ctrl?.state?.usingDynamicRoute) return "请先恢复原路线";
    if (mapModeCtrl.getMode?.() && mapModeCtrl.getMode() !== "pan") return "请先退出展位点选或框选模式";
    if (mapModeCtrl.hasExternalPick?.()) return "请先完成展位点选";
    return "";
  }

  function snapshot() {
    const route = ui.routeDraft || ui.route;
    return {
      day: ui.day, map: ui.mapId, user: ui.user, config: ui.config, event: ui.config?.event_code,
      graph: ui.config?.nav_graph || window.__COMIKET_NAV_GRAPH__, booths: ui.booths,
      route, version: route?.edit?.version, ticket: params(ui.day).ticketType, entry: ui.entryByDay[ui.day],
      mode: ui.mapMode, blocked: blocked(), visit: visits.get(`${ui.day}|${ui.mapId}`),
    };
  }

  function isCurrent(state) {
    return context && Object.keys(state).every(key => state[key] === context[key]);
  }

  function clock(minutes) {
    const total = 630 + Math.ceil(minutes);
    return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
  }

  function elapsed(time) {
    const [hours, minutes] = time.split(":").map(Number);
    return hours * 60 + minutes - 630;
  }

  function ticketInfo() {
    const earliest = { early: 0, am: 30, pm: 120 }[ui.ticketType];
    const time = ticketTime && elapsed(ticketTime) >= earliest ? ticketTime : clock(earliest);
    let hint = "请按早鸟票面地区验票";
    if (ui.ticketType === "pm") hint = "午后票仅从西侧验票，入场后可去东馆";
    else if (elapsed(time) >= 90) hint = "12:00 起按西南区指引入场";
    else if (ui.ticketType === "am") hint = "午前票按引导在东停车场或 Promenade 公园一侧候场";
    else if (region) hint = region === "east" ? "东区早鸟票在东停车场验票" : "西南区早鸟票在 2F 入口广场验票";
    return `<details><summary>验票指引 · ${escapeHtml(hint)}</summary>
      <label>预计验票（JST） <input type="time" data-time="ticket" min="${escapeHtml(clock(earliest))}" value="${escapeHtml(time)}"></label>
      ${ui.ticketType === "early" ? `<select data-region aria-label="票面地区"><option value="">票面地区未选</option><option value="east" ${region === "east" ? "selected" : ""}>东区</option><option value="west" ${region === "west" ? "selected" : ""}>西南区</option></select>` : ""}
      <p>验票与馆内绕行分开。离开验票范围后请按当日再入场指引排队，东区不能再入场。</p></details>`;
  }

  function passageInfo() {
    const raw = ui.config?.passage_rules;
    const rules = raw && raw.event_code === ui.config?.event_code && Array.isArray(raw.rules) ? raw.rules : [];
    const kinds = { one_way: "单向通行", closed: "通道封闭" };
    const labels = rules.map((rule) => {
      const kind = rule?.kind || rule?.type || "";
      const parts = [kinds[kind] || "未分类", escapeHtml(String(rule?.map_id || "")),
        escapeHtml(String(rule?.status || "verified"))];
      if (Array.isArray(rule?.days) && rule.days.length) parts.push(`第 ${escapeHtml(rule.days.join("/"))} 天`);
      if (Array.isArray(rule?.windows) && rule.windows.length) {
        parts.push(escapeHtml(rule.windows.map(([a, b]) => `${a}-${b}`).join("、")));
      }
      return `<li>${parts.join(" · ")}${rule?.evidence ? `<small>${escapeHtml(String(rule.evidence))}</small>` : ""}</li>`;
    }).join("");
    return `<details class="hall-rules"><summary>本届通行规则（只读，${escapeHtml(rules.length)} 条）</summary>` +
      (rules.length ? `<ul>${labels}</ul>` : "<p>本届尚未录入有据可查的单向/封路规则，寻路按原始通道网络计算。</p>") +
      "<p>规则数据由 event_config 提供，编辑入口归动线编辑器，此面板只做展示。</p></details>";
  }

  function render() {
    checkSession();
    const active = enabled();
    const overview = ui.mapId === "overview";
    origin.hidden = active && !overview;
    origin.querySelector("select").disabled = active && (!ui.day || !!ui.editingRoute);
    panel.hidden = !active;
    const state = snapshot();
    if (!active || !isCurrent(state)) {
      cancel();
      context = state;
    }
    if (!active) return "";
    if (overview) {
      const open = panel.querySelector("details")?.open;
      panel.innerHTML = ticketInfo() + passageInfo();
      if (open) panel.querySelector("details").open = true;
      syncGateShell("当天起点 · " + (ui.entryByDay[ui.day] || "未设置"));
      return "";
    }
    const { current, steps, doors, departure, exits } = visit();
    const arrival = current?.arrival;
    const locked = !current || state.blocked;
    const title = arrival ? `${{ auto: "自动", manual: "手选", inside: "馆内", day_start: "当天起点", pending: "首段待定" }[arrival.mode]} · ${arrival.label}${arrival.status === "unverified" ? "（未核实）" : ""}` : "本图暂无目标";
    const unavailable = "本馆暂无已核实入口，请按现场指引入馆";
    const summary = !ui.day ? "请先选择日期" : !doors.length && (!arrival || arrival.mode === "pending")
      ? `${current ? "首段待定 · " : ""}${unavailable}` : title;
    const selector = steps.length < 2 ? "" : `<select aria-label="选择本图到访" data-visit>${steps.map((step, index) => `<option value="${escapeHtml(step.visit_key)}" ${current === step ? "selected" : ""}>第 ${escapeHtml(index + 1)} 次 · #${escapeHtml(step.order)}</option>`).join("")}</select>`;
    const isExitDraft = draft?.kind === "exit";
    const actions = [];
    if ((draft && !isExitDraft) || picking) actions.push('<button type="button" class="btn btn-sm" data-action="cancel">取消</button>');
    if (!locked && draft && !isExitDraft && draft.step) actions.push(`<button type="button" class="btn btn-sm btn-success" data-action="confirm" ${draft.busy ? "disabled" : ""}>${draft.busy ? "校验中…" : "用于本次入馆"}</button>`);
    if (!locked && !picking && !draft) {
      actions.push('<button type="button" class="btn btn-sm" data-action="pick">我已在馆内，点选起点</button>');
      if (starts[ui.day]?.[current.visit_key]) actions.push('<button type="button" class="btn btn-sm" data-action="auto">恢复自动</button>');
    }
    let details = "";
    if (picking) {
      details = `<label>自选起点 · 出发时间（JST） <input type="time" data-time="inside" required min="${escapeHtml(draft.min)}" max="15:59" value="${escapeHtml(draft.time)}"></label> ${escapeHtml(draft.message || "请点选已进入的本馆通道，不提供室外导航")}`;
    } else if (draft && !isExitDraft) {
      details = `<strong>${escapeHtml(draft.label)}</strong> ${escapeHtml(draft.message)}`;
    } else if (current && locked) {
      details = escapeHtml(state.blocked);
    } else if (arrival && arrival.mode !== "pending") {
      details = escapeHtml(arrival.reason);
    }
    const exitTitle = departure ? `${{ auto: "自动", manual: "手选", none: "无出口" }[departure.mode]} · ${departure.label || (departure.mode === "none" ? "本馆暂无已核实出口" : departure.reason)}${departure.status === "unverified" ? "（未核实）" : ""}` : "本图暂无目标";
    const exitSummary = !ui.day ? "请先选择日期" : !current
      ? (exits.length ? "本图暂无目标" : "本馆暂无已核实出口")
      : departure?.mode === "none" ? "本馆暂无已核实出口" : exitTitle;
    const exitActions = [];
    if (isExitDraft) {
      exitActions.push('<button type="button" class="btn btn-sm" data-action="cancel">取消</button>');
      if (!locked && draft.step) exitActions.push(`<button type="button" class="btn btn-sm btn-success" data-action="confirm" ${draft.busy ? "disabled" : ""}>${draft.busy ? "校验中…" : "用于本次出馆"}</button>`);
    }
    if (!locked && !picking && !isExitDraft && current && ends[ui.day]?.[current.visit_key]) {
      exitActions.push('<button type="button" class="btn btn-sm" data-action="exit-auto">恢复自动出口</button>');
    }
    let exitDetails = "";
    if (isExitDraft) {
      exitDetails = `<strong>${escapeHtml(draft.label)}</strong> ${escapeHtml(draft.message)}`;
    } else if (current && locked) {
      exitDetails = escapeHtml(state.blocked);
    } else if (departure) {
      exitDetails = escapeHtml(departure.mode === "none" ? (departure.reason || "本馆暂无已核实出口") : departure.reason);
    }
    stage.classList.toggle("hall-picking", picking);
    const entryLegend = doors.length ? '<small>○ 可选入口　✓ 本次入口</small>' : "";
    const exitLegend = exits.length ? '<small>○ 可选出口　✓ 本次出口</small>' : "";
    panel.innerHTML = `<div class="hall-row"><button type="button" class="btn btn-sm" data-action="list" aria-expanded="${escapeHtml(expanded)}" ${!ui.day || !doors.length ? "disabled" : ""}>本次入馆 ${expanded ? "▴" : "▾"}</button>${selector}
      <span>${escapeHtml(summary)}</span>${entryLegend}</div>
      <div class="hall-row"><span role="status">${details}</span>${actions.join("")}</div>
      ${expanded ? `<div class="hall-list">${doors.map(door => `<button type="button" class="btn" data-door="${escapeHtml(door.id)}" aria-pressed="${escapeHtml(door.id === arrival?.entrance_id)}">${escapeHtml(door.label)}<small>${door.status === "unverified" ? "未核实 · " : ""}${escapeHtml(door.sign)} · ${escapeHtml(door.reason || door.landmark)}</small></button>`).join("")}</div>` : ""}
      <div class="hall-row"><button type="button" class="btn btn-sm" data-action="exit-list" aria-expanded="${escapeHtml(expandedExit)}" ${!ui.day || !exits.length ? "disabled" : ""}>本次出馆 ${expandedExit ? "▴" : "▾"}</button>
      <span>${escapeHtml(exitSummary)}</span>${exitLegend}</div>
      <div class="hall-row"><span role="status">${exitDetails}</span>${exitActions.join("")}</div>
      ${expandedExit ? `<div class="hall-list">${exits.map(exitDoor => `<button type="button" class="btn" data-exit="${escapeHtml(exitDoor.id)}" aria-pressed="${escapeHtml(exitDoor.id === departure?.exit_id)}">${escapeHtml(exitDoor.label)}<small>${exitDoor.status === "unverified" ? "未核实 · " : ""}${escapeHtml(exitDoor.sign)} · ${escapeHtml(exitDoor.reason || exitDoor.landmark)}</small></button>`).join("")}</div>` : ""}
      ${passageInfo()}`;
    mountHallSettings();
    const gateText = [summary, departure ? `出馆：${departure.label || departure.reason || "自动"}` : ""].filter(Boolean).join(" → ");
    syncGateShell(gateText || "未设置");
    if ((draft || picking) && gatePanel && !gateOpen) {
      gateOpen = true;
      syncGateShell(gateText || "选门中");
    }
    let layer = "";
    const previewPts = isExitDraft ? draft?.step?.exit_pts : draft?.step?.corridor_pts;
    if (ui.showRoute && previewPts?.length > 1) {
      const points = previewPts.map(point => `${point.x * 18},${point.y * 12.7}`).join(" ");
      layer += `<polyline class="hall-preview${isExitDraft ? " hall-exit-preview" : ""}" points="${escapeHtml(points)}" vector-effect="non-scaling-stroke" />`;
    }
    for (const [index, door] of doors.entries()) {
      const selected = door.id === arrival?.entrance_id;
      const unverified = door.status === "unverified";
      const description = `${door.label} · ${door.sign} · ${door.landmark}${unverified ? " · 未核实" : ""}`;
      const above = door.y > 83 || (index % 2 === 1 && door.y > 15);
      const position = `translate(${door.x * 18} ${door.y * 12.7})`;
      layer += `<g class="hall-door${selected ? " is-adopted" : ""}${unverified ? " is-unverified" : ""}" role="button" tabindex="0" aria-pressed="${escapeHtml(selected)}" aria-label="${escapeHtml(description)}" data-door="${escapeHtml(door.id)}" transform="${escapeHtml(position)}">
        <title>${escapeHtml(description)}</title><g class="hall-anchor"><circle r="18" fill="transparent" />${!isExitDraft && draft?.id === door.id ? '<circle r="14" fill="none" stroke="#d97706" stroke-width="2"/>' : ""}
          <circle class="hall-ring" r="10"/><text y="4" text-anchor="middle">${selected ? "✓" : unverified ? "?" : "门"}</text>
          <text class="hall-name" text-anchor="middle" y="${above ? "-17" : "25"}">${escapeHtml(door.landmark)}${unverified ? "（未核实）" : ""}</text></g></g>`;
    }
    for (const [index, exitDoor] of exits.entries()) {
      const selected = exitDoor.id === departure?.exit_id;
      const unverified = exitDoor.status === "unverified";
      const description = `出口 ${exitDoor.label} · ${exitDoor.sign} · ${exitDoor.landmark}${unverified ? " · 未核实" : ""}`;
      const above = exitDoor.y > 83 || (index % 2 === 1 && exitDoor.y > 15);
      const position = `translate(${exitDoor.x * 18} ${exitDoor.y * 12.7})`;
      layer += `<g class="hall-exit${selected ? " is-adopted" : ""}${unverified ? " is-unverified" : ""}" role="button" tabindex="0" aria-pressed="${escapeHtml(selected)}" aria-label="${escapeHtml(description)}" data-exit="${escapeHtml(exitDoor.id)}" transform="${escapeHtml(position)}">
        <title>${escapeHtml(description)}</title><g class="hall-anchor"><circle r="18" fill="transparent" />${isExitDraft && draft?.id === exitDoor.id ? '<circle r="14" fill="none" stroke="#d97706" stroke-width="2"/>' : ""}
          <rect class="hall-ring" x="-9" y="-9" width="18" height="18" rx="5"/><text y="4" text-anchor="middle">${selected ? "✓" : unverified ? "?" : "出"}</text>
          <text class="hall-name" text-anchor="middle" y="${above ? "-17" : "25"}">${escapeHtml(exitDoor.landmark)}${unverified ? "（未核实）" : ""}</text></g></g>`;
    }
    const marker = !isExitDraft && draft?.step?.arrival?.mode === "inside" ? draft.step.arrival : arrival;
    if (marker && ["inside", "day_start"].includes(marker.mode)) {
      const position = `translate(${marker.ax * 18} ${marker.ay * 12.7})`;
      layer += `<g transform="${escapeHtml(position)}" pointer-events="none"><g class="hall-anchor"><circle r="6" stroke="white" stroke-width="2" fill="#2563eb"/><text y="-11" text-anchor="middle" class="hall-name">${marker.mode === "inside" ? "自选起点" : "当天起点"}</text></g></g>`;
    }
    return `<g id="hallDoors">${layer}</g>`;
  }

  function preview(choice, door) {
    const { current } = visit();
    request++;
    originalView ??= window.MapViewport?.getViewBox();
    const previous = draft;
    picking = expanded = expandedExit = false;
    draft = { kind: "entrance", id: door?.id, label: door?.label || (choice ? "自选起点" : "恢复自动"), message: door ? `${door.sign} · ${door.landmark}` : "" };
    if (!current || blocked() || (door && door.id === current.arrival.entrance_id)) {
      if (blocked()) draft.message += ` · ${blocked()}`;
      renderMap();
      return;
    }
    const choices = { ...starts[ui.day] };
    if (choice) choices[current.visit_key] = choice;
    else delete choices[current.visit_key];
    const orderedIds = ui.route.steps.map(step => step.booth_id);
    try {
      const options = { ...params(ui.day), entryId: ui.route.entry.id, ticketType: ui.route.ticket_type,
        visitStarts: choices, visitEnds: ends[ui.day] || {}, orderedIds };
      const route = localPlan(options);
      const step = route.steps.find(item => item.visit_key === current.visit_key);
      if (!step || (choice && !step.corridor_pts?.length)) throw new Error("无法沿馆内通道抵达首摊");
      draft = { ...draft, options, step };
      if (choice?.inside_point) draft.message = `${previous.time} 出发`;
      draft.message += step.arrival.mode === "pending" ? " · 首段待定" : ` · 预览至 #${step.order}，馆内 ${step.approach_meters} 米`;
    } catch (error) {
      if (choice?.inside_point) {
        picking = true;
        draft = previous;
      }
      draft.message = error.message;
    }
    renderMap();
  }

  function previewExit(exitDoor) {
    const { current, departure } = visit();
    request++;
    originalView ??= window.MapViewport?.getViewBox();
    picking = expanded = expandedExit = false;
    draft = { kind: "exit", id: exitDoor?.id || null, label: exitDoor?.label || "恢复自动出口",
      message: exitDoor ? `${exitDoor.sign} · ${exitDoor.landmark}` : "自动推荐出口" };
    if (!current || blocked() || (!exitDoor && departure?.mode === "auto")) {
      draft = null;
      renderMap();
      return;
    }
    const choices = { ...(ends[ui.day] || {}) };
    if (exitDoor) choices[current.visit_key] = { exit_id: exitDoor.id };
    else delete choices[current.visit_key];
    const orderedIds = ui.route.steps.map(step => step.booth_id);
    try {
      const options = { ...params(ui.day), entryId: ui.route.entry.id, ticketType: ui.route.ticket_type,
        visitStarts: starts[ui.day] || {}, visitEnds: choices, orderedIds };
      const route = localPlan(options);
      const step = route.steps.find(item => item.departure?.visit_key === current.visit_key);
      if (!step || !step.departure) throw new Error("无法计算本次出馆");
      if (exitDoor && (step.departure.mode !== "manual" || step.departure.exit_id !== exitDoor.id)) {
        throw new Error("所选出口不适用、已关闭或不可达，请重新选择");
      }
      draft = { ...draft, options, step, visitKey: current.visit_key,
        message: step.departure.mode === "none" ? "本馆暂无已核实出口"
          : `预览至 ${step.departure.label} · 出馆 ${step.exit_meters ?? 0}m / ${step.exit_mins ?? 0}分` };
    } catch (error) {
      draft.message = error.message;
    }
    renderMap();
  }

  async function confirmVisit() {
    const isExit = draft?.kind === "exit";
    if (!draft?.step || draft.busy || blocked() || !isCurrent(snapshot())) return;
    const token = ++request;
    const { step, options } = draft;
    const base = ui.route;
    const visitKey = isExit ? step.departure.visit_key : step.visit_key;
    const valid = () => token === request && isCurrent(snapshot()) && !blocked() && visit().current?.visit_key === visitKey;
    draft.busy = true;
    renderMap();
    try {
      const route = await plan(options);
      if (!valid()) return;
      const next = isExit ? route.steps.find(item => item.departure?.visit_key === visitKey)?.departure
        : route.steps.find(item => item.visit_key === visitKey);
      const changed = route.day !== base.day || route.entry.id !== base.entry.id || route.ticket_type !== base.ticket_type ||
        route.steps.length !== options.orderedIds.length ||
        route.steps.some((item, index) => item.booth_id !== options.orderedIds[index] ||
          !!item.booth.bought !== !!base.steps[index].booth.bought) ||
        route.edit?.invalid_locks?.length || (base.edit && route.edit?.version !== base.edit.version) || !next ||
        (isExit
          ? next.mode !== step.departure.mode || next.exit_id !== step.departure.exit_id
          : next.arrival.mode !== step.arrival.mode || next.arrival.entrance_id !== step.arrival.entrance_id ||
            (step.arrival.mode === "inside" && (step.arrival.x !== next.arrival.x || step.arrival.y !== next.arrival.y)));
      if (changed) throw new Error(`动线或${isExit ? "出口" : "入口"}条件已变化，请刷新后重新选择`);
      if (isExit) remember(ui.day, starts[ui.day] || {}, route, options.visitEnds || {});
      else remember(ui.day, options.visitStarts, route, ends[ui.day]);
      cancel();
      applyRoute(route);
    } catch (error) {
      if (!valid()) return;
      draft.busy = false;
      draft.message = error.message;
      renderMap();
    }
  }

  function pick(point) {
    if (!picking || !isCurrent(snapshot()) || blocked()) return;
    if (!point || ![point.xPct, point.yPct].every(value => Number.isFinite(value) && value >= 0 && value <= 100)) {
      showToast("请在本馆地图内点选通道");
      return;
    }
    if (!draft.time || draft.time < draft.min || draft.time > "15:59" || !Number.isFinite(elapsed(draft.time))) {
      showToast(`请选择 ${draft.min} 至 15:59 的出发时间`);
      return;
    }
    preview({ inside_point: { x: point.xPct, y: point.yPct, map_id: ui.mapId }, start_min: elapsed(draft.time) });
  }

  function pickClient({ clientX, clientY }) {
    const rect = stage.getBoundingClientRect();
    const world = window.MapViewport.screenToWorld(clientX - rect.left, clientY - rect.top);
    pick({ xPct: world.x / 18, yPct: world.y / 12.7 });
  }

  stage.addEventListener("comiket:hall-pick", event => pickClient(event.detail));
  let pointer = null;
  svg.addEventListener("pointerdown", event => {
    if (event.pointerType === "touch" || event.button !== 0) return;
    const door = event.target.closest(".hall-door,.hall-exit");
    if (!door && !picking) return;
    event.stopPropagation();
    window.cancelPanInertia?.();
    pointer = { id: event.pointerId, x: event.clientX, y: event.clientY, moved: false,
      pick: picking && !door && !event.target.closest(".map-pin"), token: request };
    (door || svg).setPointerCapture(event.pointerId);
  });
  svg.addEventListener("pointermove", event => {
    if (event.pointerId !== pointer?.id) return;
    event.stopPropagation();
    const dx = event.clientX - pointer.x;
    const dy = event.clientY - pointer.y;
    if (!pointer.moved && Math.hypot(dx, dy) < 6) return;
    if (!pointer.moved) svg.setPointerCapture(event.pointerId);
    pointer.moved = true;
    pointer.x = event.clientX;
    pointer.y = event.clientY;
    window.MapViewport.panByPx(dx, dy);
  });
  svg.addEventListener("pointerup", event => {
    if (event.pointerId !== pointer?.id) return;
    const tap = pointer;
    pointer = null;
    if (tap.pick && !tap.moved && tap.token === request &&
        Math.hypot(event.clientX - tap.x, event.clientY - tap.y) < 6) pickClient(event);
  });
  svg.addEventListener("pointercancel", () => { pointer = null; });
  svg.addEventListener("click", event => {
    if (picking && event.target.closest(".map-pin")) {
      event.stopPropagation();
      showToast("请选择空闲的馆内通道，不能从摊位内部出发");
    }
  }, true);
  document.addEventListener("click", event => {
    if (enabled() && event.target.closest("[data-map-mode], #btnExitMapMode")) {
      cancel();
      renderMap();
    }
  });

  function activate(event) {
    const target = event.target.closest("[data-door],[data-exit],[data-action]");
    if (!target || !enabled() || !ui.day) return;
    if (!isCurrent(snapshot())) {
      renderMap();
      return;
    }
    if (target.dataset.door) {
      const door = visit().doors.find(item => item.id === target.dataset.door);
      if (door) preview({ entrance_id: door.id }, door);
      return;
    }
    if (target.dataset.exit) {
      const exitDoor = visit().exits.find(item => item.id === target.dataset.exit);
      if (exitDoor) previewExit(exitDoor);
      return;
    }
    switch (target.dataset.action) {
      case "cancel": cancel(true); break;
      case "list": expanded = !expanded; expandedExit = false; break;
      case "exit-list": expandedExit = !expandedExit; expanded = false; break;
      case "confirm": confirmVisit(); return;
      case "auto": preview(null); return;
      case "exit-auto": previewExit(null); return;
      case "pick": {
        const { current } = visit();
        if (!current || blocked()) return;
        const previous = ui.route.steps.slice(0, current.order - 1).reverse().find(step => !step.booth.bought);
        const time = previous?.leave_min ?? elapsed(ui.route.start_clock);
        const now = new Date(Date.now() + 9 * 3600000);
        const today = ui.config.days.find(day => day.day === ui.day)?.date === now.toISOString().slice(0, 10);
        const local = now.getUTCHours() * 60 + now.getUTCMinutes() - 630;
        const start = Math.max(time, today ? local : 0);
        if (Math.ceil(start) >= 330) return showToast("当天已无可用的馆内起步时间");
        mapModeCtrl.exitToPan();
        cancel();
        context = snapshot();
        originalView = window.MapViewport?.getViewBox();
        if (document.body.dataset.mobileTab === "route") window.MobileUI?.setMobileTab("map");
        picking = true;
        draft = { time: clock(start), min: clock(time) };
        break;
      }
      default: return;
    }
    renderMap();
  }

  panel.addEventListener("click", activate);
  panel.addEventListener("change", event => {
    const field = event.target;
    if (!isCurrent(snapshot())) return renderMap();
    if (field.hasAttribute("data-visit")) {
      visits.set(visit().key, field.value);
      cancel();
    } else if (field.dataset.time === "inside") {
      if (picking) draft.time = field.value;
      return;
    } else if (field.dataset.time === "ticket") ticketTime = field.value;
    else if (field.hasAttribute("data-region")) region = field.value;
    renderMap();
  });
  svg.addEventListener("click", activate);
  svg.addEventListener("keydown", event => {
    if (event.target.closest(".hall-door,.hall-exit") && ["Enter", " "].includes(event.key)) {
      event.preventDefault();
      activate(event);
    }
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && (expanded || expandedExit || draft)) {
      cancel(true);
      renderMap();
    }
  });
  return {
    render,
    reset,
    refresh,
    exportOptions,
    pick,
    isPicking: () => picking,
    cancel,
    enabled,
    starts,
    ends,
    syncRoute,
    flushChoices: () => saveChain,
    hasStarts: day => Boolean(starts[day] && Object.keys(starts[day]).length),
    hasEnds: day => Boolean(ends[day] && Object.keys(ends[day]).length),
  };
};

(function bootstrapHallEntrances() {
  function getProvider() {
    try {
      if (typeof boothData !== "undefined" && boothData) return boothData;
    } catch (_) {}
    if (window.ComiketData?.isOffline) return window.ComiketData;
    return window.ComiketDataProvider?.createWebApiProvider({ apiFetch: window.api });
  }

  function getModeController() {
    try {
      if (typeof mapModeCtrl !== "undefined" && mapModeCtrl) return mapModeCtrl;
    } catch (_) {}
    return {
      exitToPan() {
        const buttons = document.querySelector('[data-map-mode="pan"]');
        buttons?.click();
      },
      hasExternalPick() {
        return Boolean(window.__COMIKET_EXTERNAL_MAP_PICK__);
      },
    };
  }

  function setup() {
    if (window.__COMIKET_HALL_ENTRANCES__) return true;
    const ui = window.__COMIKET_UI__;
    const provider = getProvider();
    if (!ui || !provider || !window.ComiketRouter || typeof window.renderMap !== "function") return false;

    const nativeRenderMap = window.renderMap;
    let controller;
    let mounting = false;

    function mount() {
      if (mounting || !controller) return;
      const svg = document.getElementById("mapSvg");
      if (!svg) return;
      mounting = true;
      try {
        svg.querySelector("#hallDoors")?.remove();
        const layer = controller.render();
        if (layer && ui.mapId !== "overview") svg.insertAdjacentHTML("beforeend", layer);
        window.MapViewport?.apply();
      } finally {
        mounting = false;
      }
    }

    const renderMapWithHall = (...args) => {
      const result = nativeRenderMap.apply(window, args);
      mount();
      return result;
    };
    window.renderMap = renderMapWithHall;

    controller = window.createHallEntrances({
      ui,
      api: window.api,
      provider,
      escapeHtml: window.escapeHtml,
      showToast: window.showToast,
      renderMap: renderMapWithHall,
      applyRoute: route => window.displayConfirmedRoute?.(route),
      mapModeCtrl: getModeController(),
    });
    window.__COMIKET_HALL_ENTRANCES__ = controller;

    const nativePlanRoute = provider.planRoute?.bind(provider);
    if (nativePlanRoute) {
      provider.planRoute = async options => {
        const day = options?.day || ui.day || 1;
        const saved = controller.exportOptions(day);
        if (!saved || options?.visitStarts || options?.visitEnds || options?.orderedIds) return nativePlanRoute(options);
        const startsForDay = saved.visit_starts_by_day?.[day];
        const endsForDay = saved.visit_ends_by_day?.[day];
        if (!startsForDay && !endsForDay) return nativePlanRoute(options);
        try {
          return await nativePlanRoute({ ...options, visitStarts: startsForDay, visitEnds: endsForDay,
            orderedIds: saved.ordered_ids_by_day?.[day] });
        } catch (error) {
          if (error?.status !== undefined && error.status !== 400) throw error;
          return nativePlanRoute(options);
        }
      };
    }

    const nativeRefresh = window.refreshRouteAndRender;
    if (typeof nativeRefresh === "function") {
      window.refreshRouteAndRender = async (...args) => {
        const day = ui.day || 1;
        if (!controller.hasStarts(day) && !controller.hasEnds(day)) return nativeRefresh.apply(window, args);
        ui.routeLoading = true;
        try {
          const route = await controller.refresh(day);
          if (!route) return false;
          window.displayConfirmedRoute?.(route);
          return true;
        } finally {
          ui.routeLoading = false;
        }
      };
    }

    if (typeof MutationObserver !== "undefined") {
      const observer = new MutationObserver(() => {
        const svg = document.getElementById("mapSvg");
        if (svg && !svg.querySelector("#hallDoors") && controller.enabled()) mount();
      });
      observer.observe(document.getElementById("mapSvg"), { childList: true });
    }
    mount();
    return true;
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", setup, { once: true });
  } else {
    setup();
  }
})();
