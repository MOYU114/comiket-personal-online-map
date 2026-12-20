/**
 * M22 · merged checklist + shared "move to position N" logic.
 * Pure helpers are CommonJS-friendly for Node tests; DOM parts live in create().
 */
(function (root) {
  "use strict";
  const groups = typeof module !== "undefined" ? require("./route_groups.js") : root.ComiketRouteGroups;
  const boothOf = step => step.booth || step;
  const idsOf = steps => steps.map(step => step.booth_id || step.id);

  // One source of truth for the map popover and the order input. Called on demand only
  // (popover open / order commit), never during table render.
  function destinations({ steps, locks = [], selected = null, index }) {
    const ordered = steps.map(boothOf);
    const ids = idsOf(steps);
    const current = index + 1;
    if (!Number.isInteger(index) || index < 0 || index >= steps.length) {
      return { current: 0, options: [], reason: "站点不在当天动线中" };
    }
    const group = groups.splitGroups(ordered, locks, selected).find(run => run.start <= index && index < run.end);
    if (!group || group.reason) return { current, options: [], reason: group?.reason || "请在选中范围内调序" };
    const seen = new Map();
    let offset = group.start;
    for (const block of group.blocks) {
      const start = offset;
      const end = offset + block.length - 1;
      offset = end + 1;
      for (const target of [start, end]) {
        if (target < group.start || target >= group.end) continue;
        let result;
        try { result = groups.move(ordered, locks, selected, index, target, false); }
        catch { continue; }
        const position = result.indexOf(ids[index]) + 1;
        if (!position || seen.has(position)) continue;
        seen.set(position, { value: target, position, label: `移到第 ${position} 位` });
      }
    }
    return { current, options: [...seen.values()].sort((a, b) => a.position - b.position), reason: "" };
  }

  function resolvePosition(details, position) {
    const { current, options, reason } = destinations(details);
    const target = Number(position);
    if (!Number.isInteger(target) || target < 1 || target > details.steps.length) {
      throw new Error(`请输入 1～${details.steps.length} 之间的站序`);
    }
    if (target === current) return null;
    const hit = options.find(option => option.position === target);
    if (!hit) throw new Error(reason || "该位置受已买站或锁定段保护，请先解锁");
    return { from: details.index, to: hit.value, position: target, arrow: false };
  }

  // Every order edit funnels through here -> routeEditor.move() -> M20 draft preview.
  function apply({ details, position, move, toast }) {
    try {
      const plan = resolvePosition(details, position);
      if (!plan || !move) return false;
      if (details.day != null && boothOf(details.steps[details.index]).day != null &&
          Number(boothOf(details.steps[details.index]).day) !== Number(details.day)) {
        throw new Error("跨天不混排，请先切换到该摊位所在的日期");
      }
      move(plan.from, plan.to, false);
      return true;
    } catch (error) {
      if (toast) toast(error.message);
      return false;
    }
  }

  function renderItinerary({ route, escapeHtml }) {
    const esc = escapeHtml;
    const stats = document.getElementById("itineraryStats");
    const warnBox = document.getElementById("itineraryWarnings");
    const list = document.getElementById("itineraryList");
    if (warnBox) warnBox.innerHTML = (route?.warnings || []).map(w => {
      const level = ["danger", "warn", "info"].includes(w.level) ? w.level : "warn";
      const icon = level === "danger" ? "🚨" : level === "info" ? "💡" : "⚠️";
      return `<div class="route-warn ${level}">${icon} ${esc(w.message)}</div>`;
    }).join("");
    if (!route || (!route.steps.length && !route.start && !route.end)) {
      if (stats) stats.innerHTML = "<span>当日暂无已选摊位</span>";
      if (list) list.innerHTML = `<div class="list-empty-state">请在下方清单勾选要去的画师或分配优先级。</div>`;
      return;
    }
    const transfers = Array.isArray(route.transfers) ? route.transfers.length : route.transfers;
    if (stats) stats.innerHTML = `
      <span>日程：<strong>${Number(route.day)}日目</strong></span>
      <span>站点数：<strong>${route.steps.length} 摊</strong></span>
      <span>步行：<strong>约 ${Number(route.total_meters)} m（${Number(route.total_walk_mins ?? route.total_mins)}分）</strong></span>
      <span>排队：<strong>约 ${Number(route.total_queue_mins ?? 0)} 分</strong></span>
      <span>预计买完：<strong>${esc(route.finish_clock || "")}</strong>${transfers > 0 ? `（跨馆 ${Number(transfers)} 次）` : "（同馆直达）"}</span>`;
    if (list) list.innerHTML = `
      <div class="route-start">${esc(route.start_clock || "10:30")} 起点：${esc(route.entry?.booth || route.entry?.label || "—")}（${esc(route.ticket_label || "")}）</div>`;
  }

  function estimatedHeat(b) {
    return (b.heat_override == null || b.heat_override === '') && !b.popularity_preset &&
      ![b.followers, b.post_likes, b.post_retweets, b.post_bookmarks].some(value => Number(value) > 0);
  }

  function create({ container, state, actions, helpers }) {
    const esc = helpers.escapeHtml;
    let dragFrom = null;

    const details = (route, index) => ({ steps: route?.steps || [], locks: route?.edit?.locks || [],
      selected: actions.selected(), index, day: route?.day });

    // Popover only: "移到第 N 位" dropdown shares destinations() with the order input.
    function fillMoveSelect(select, route, index) {
      if (!select) return false;
      select.replaceChildren();
      if (!route?.edit || route.edit.invalid_locks.length) return false;
      const info = destinations(details(route, index));
      if (!info.options.length) return false;
      select.add(new Option(`第 ${info.current} 位（当前）`, "", true, true));
      select.options[0].disabled = true;
      for (const option of info.options) select.add(new Option(option.label, String(option.position)));
      select.hidden = false;
      return true;
    }

    // Commits the order input; on failure the box snaps back to the current position.
    function applyFrom(route, index, input) {
      const ok = apply({ details: details(route, index), position: input?.value,
        move: (from, to, arrow) => actions.move(from, to, arrow), toast: actions.toast });
      if (!ok && input) input.value = String(index + 1);
      return ok;
    }

    function renderItineraryView() {
      const { route } = state();
      renderItinerary({ route, escapeHtml: esc });
    }

    function orderRows(rows, route) {
      if (!route || state().ui.sortBy !== "route") return rows;
      const rank = new Map((route.steps || []).map((step, index) => [step.booth_id, index]));
      return [...rows].sort((a, b) => (rank.get(a.id) ?? 999) - (rank.get(b.id) ?? 999) ||
        a.day - b.day || a.booth.localeCompare(b.booth, "ja"));
    }

    function orderCell({ b, safeId, ord, total, index, disabled }) {
      return `
        <span class="drag-handle" title="按住拖拽调整顺序" aria-hidden="true">⋮⋮</span>
        <input type="number" class="order-num-input" data-id="${safeId}" min="1" max="${total}" value="${ord}"
          inputmode="numeric" title="输入位次后回车或失焦生效" aria-label="第 ${ord} 位，输入目标位次" ${disabled} />
        <span class="move-btns">
          <button type="button" class="move-btn" data-move="up" data-idx="${index}" ${b.bought || index === 0 || disabled ? "disabled" : ""} title="前移一位" aria-label="前移一位">↑</button>
          <button type="button" class="move-btn" data-move="down" data-idx="${index}" ${b.bought || index === total - 1 || disabled ? "disabled" : ""} title="后移一位" aria-label="后移一位">↓</button>
        </span>`;
    }

    function row(ctx) {
      const { b, safeId, hit, ord, total, disabled, controls, ui, full, editing } = ctx;
      const index = hit ? hit.index : -1;
      const isSel = b.priority !== "NONE";
      const m = hit?.step;
      const cells = `
        <td class="col-order list-interactive">${hit ? orderCell({ b, safeId, ord, total, index, disabled }) : `<span class="order-na" title="不在当天动线">—</span>`}</td>
        <td class="col-who list-interactive">
          <div class="who-top">
            <span class="rs-name">${esc(b.artist)}</span>
            ${m && estimatedHeat(b) ? `<span class="tag tag-heat heat-estimate" title="可在摊位编辑中设置热度分或档位">热度 ${Number(m.heat_score)}（估算）</span>` : ""}
            ${b.is_custom ? '<span class="tag tag-custom">新增</span>' : ""}
            ${b.exact === false ? '<span class="tag tag-est">估算位置</span>' : ""}
            ${b.is_r18 ? '<span class="tag tag-r18">R18</span>' : ""}
            ${b.venue_only ? '<span class="tag tag-venue">限定</span>' : ""}
            <button type="button" class="mini-icon-btn" data-edit="${safeId}" title="编辑此摊位" aria-label="编辑此摊位">✎</button>
          </div>
          <div class="who-sub">
            <span class="booth-code" data-focus="${safeId}">${esc(b.booth)}</span>${helpers.renderTierTag(b, true)}
            <span class="who-day">${Number(b.day)}日目</span>
            <span class="circle-sub">${esc(b.circle)} · ${esc(b.handle)}</span>
          </div>
        </td>
        <td class="col-prio list-interactive">
          <div class="prio-seg" data-id="${safeId}">
            ${["S", "A", "B", "C", "NONE"].map(p => `<button type="button" class="prio-btn ${b.priority === p ? "active-" + p : ""}" data-prio="${p}" title="${esc(helpers.prioMeta(p).label)}">${p === "NONE" ? "不去" : p}</button>`).join("")}
          </div>
          <select class="prio-select" data-id="${safeId}" aria-label="优先级">
            ${["S", "A", "B", "C", "NONE"].map(p => `<option value="${p}" ${b.priority === p ? "selected" : ""}>${p === "NONE" ? "不去" : p}</option>`).join("")}
          </select>
        </td>
        <td class="col-bought list-interactive">
          <label class="inline-chk route-bought-lbl"><input type="checkbox" class="chk-bought" data-id="${safeId}" ${b.bought ? "checked" : ""} /> 已买</label>
        </td>
        <td class="col-memo list-interactive">
          ${b.notes ? `<div class="memo-notes" title="${esc(b.notes)}">${esc(b.notes)}</div>` : ""}
          <input type="text" class="memo-input" data-id="${safeId}" value="${esc(b.memo || "")}" placeholder="个人备忘…" aria-label="个人备忘" />
        </td>
        ${full ? `
        <td class="col-extra col-info">
          <div class="extra-genre">${esc(b.genre)} <span class="circle-sub">${esc(b.characters)}</span></div>
          ${m?.eta_str ? `<span class="tag tag-eta">${esc(m.eta_str)}</span>` : ""}
          ${m && !estimatedHeat(b) ? `<span class="tag tag-heat">🔥${Number(m.heat_score ?? 0)}</span>` : ""}
          ${m?.late_risk ? '<span class="tag tag-late">偏晚</span>' : ""}
        </td>
        <td class="col-extra col-budget list-interactive">
          <input type="number" step="500" min="0" class="budget-input" data-id="${safeId}" value="${Number(b.budget || 0)}" aria-label="预算" />
          <div class="circle-sub">${b.budget_confirmed ? "✅确认" : "预估"}</div>
        </td>
        <td class="col-extra col-links">${helpers.renderSafeLinks(b.links, "", " ↗", true)}</td>` : ""}
        ${editing ? `<td class="col-edit list-interactive">${controls.checkbox}${controls.lock}</td>` : ""}`;
      const classes = [hit ? "route-step" : "booth-row", b.bought ? "bought" : "", hit ? controls.classes : "",
        ui.selectedBoothId === b.id ? "selected-row" : "", isSel ? "" : "dimmed",
        !hit ? "data-other-day" : ""].filter(Boolean).join(" ");
      const colCount = (full ? 8 : 5) + (editing ? 1 : 0);
      let transfer = (hit && m?.visits || []).map(v => `<tr class="visit-summary"><td colspan="${colCount}">◆ ${esc(v.name || `途经点 ${v.order}`)} · ${Number(v.stay_mins)} 分钟${v.note ? `<br>${esc(v.note)}` : ""}</td></tr>`).join("");
      if (hit && m?.cross_hall) {
        transfer = `<tr class="route-transfer"><td colspan="${colCount}">🚶 跨馆移动：${esc(m.via)}（约 ${Number(m.leg_meters)}m / ${Number(m.leg_mins)}分钟）</td></tr>`;
      }
      return transfer + `<tr class="${classes}" data-id="${safeId}" data-idx="${index}" draggable="${!b.bought && !!hit}">${cells}</tr>`;
    }

    function render(rows, target = container) {
      const { ui, route } = state();
      const steps = route?.steps || [];
      const total = steps.length;
      const busy = actions.busy() || (route?.edit?.invalid_locks.length || 0) > 0;
      const hitById = new Map(steps.map((step, index) => [step.booth_id, { step, index }]));
      const ordered = orderRows(rows, route);
      const full = ui.viewMode === "table";
      const editing = Boolean(ui.editingRoute);
      const body = ordered.map(b => {
        const safeId = esc(b.id);
        const hit = b.day === route?.day ? hitById.get(b.id) : undefined;
        const controls = hit && actions.stationControls ? actions.stationControls(route, hit.index) : { checkbox: "", lock: "", classes: "" };
        return row({ b, safeId, route, hit, ord: hit ? hit.index + 1 : null, total,
          disabled: busy || !!b.bought ? "disabled" : "", controls, ui, full, editing });
      }).join("");
      const cols = (full ? 8 : 5) + (editing ? 1 : 0);
      target.classList.toggle("is-compact", !full);
      target.innerHTML = `<table class="booth-table merged-list-table">
        <thead><tr>
          <th class="col-order">顺序</th><th class="col-who">画师 / 展位</th>
          <th class="col-prio">优先级</th><th class="col-bought">已买</th><th class="col-memo">备注</th>
          ${full ? '<th class="col-extra">信息</th><th class="col-extra">预算</th><th class="col-extra">链接</th>' : ""}
          ${editing ? '<th class="col-edit">动线</th>' : ""}
        </tr></thead>
        <tbody>
          ${total ? `<tr class="route-start"><td colspan="${cols}">${esc(route.start_clock || "10:30")} 起点：${esc(route.entry?.booth || route.entry?.label || "—")} · 按访问顺序排列（即优先级顺序），顺序列可直接改数字，改完在草稿面板确认生效</td></tr>` : ""}
          ${body}
        </tbody></table>`;
    }

    const closest = (event, selector) => event.target instanceof Element ? event.target.closest(selector) : null;
    let committing = false;

    container.addEventListener("click", event => {
      const edit = closest(event, "[data-edit]");
      if (edit) { event.stopPropagation(); return actions.edit(edit.dataset.edit); }
      const focus = closest(event, "[data-focus]");
      if (focus) { event.stopPropagation(); return actions.focus(focus.dataset.focus); }
      const button = closest(event, ".move-btn");
      if (button) {
        event.stopPropagation();
        const idx = Number(button.dataset.idx);
        return actions.move(idx, idx + (button.dataset.move === "up" ? -1 : 1), true);
      }
      const rowEl = closest(event, ".route-step, .booth-row");
      if (rowEl && !closest(event, "button, input, select, textarea, a, .route-select, .route-lock, [data-lock-index], [data-edit], [data-focus]")) {
        actions.focus(rowEl.dataset.id);
      }
    });

    container.addEventListener("change", event => {
      const el = event.target;
      if (!(el instanceof Element)) return;
      const { route } = state();
      if (el.matches(".order-num-input")) {
        // Moving re-renders the list synchronously; the removed focused input fires a native
        // change while the DOM is being replaced, so ignore that re-entrant event.
        if (committing) return;
        const hit = (route?.steps || []).findIndex(step => step.booth_id === el.dataset.id);
        if (hit < 0) return actions.toast("跨天不混排，请先切换到该摊位所在的日期");
        // Same position (including a value restored after a failed edit) → no toast on blur.
        if (Number(el.value) === hit + 1) { el.value = String(hit + 1); return; }
        committing = true;
        try { return applyFrom(route, hit, el); }
        finally { committing = false; }
      }
      if (el.matches(".prio-select")) return actions.patch(el.dataset.id, { priority: el.value });
      if (el.matches(".chk-bought")) return actions.patch(el.dataset.id, { bought: el.checked });
      if (el.matches(".budget-input")) return actions.patch(el.dataset.id, { budget: Math.max(0, Number(el.value) || 0) });
      if (el.matches(".memo-input")) return actions.patch(el.dataset.id, { memo: el.value });
    });

    container.addEventListener("click", event => {
      const seg = closest(event, ".prio-btn");
      if (!seg) return;
      event.stopPropagation();
      actions.patch(seg.closest("[data-id]").dataset.id, { priority: seg.dataset.prio });
    });

    container.addEventListener("keydown", event => {
      if (event.key === "Enter" && event.target instanceof Element && event.target.matches(".order-num-input")) {
        event.preventDefault();
        event.target.dispatchEvent(new Event("change", { bubbles: true }));
      }
    });

    container.addEventListener("dragstart", event => {
      const el = closest(event, ".route-step");
      if (!el || dragFrom !== null) return;
      dragFrom = Number(el.dataset.idx);
      el.classList.add("dragging");
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", String(dragFrom));
    });
    container.addEventListener("dragover", event => {
      if (!closest(event, ".route-step")) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "move";
      closest(event, ".route-step").classList.add("drag-over");
    });
    container.addEventListener("dragleave", event => closest(event, ".route-step")?.classList.remove("drag-over"));
    container.addEventListener("drop", event => {
      const el = closest(event, ".route-step");
      if (!el) return;
      event.preventDefault();
      el.classList.remove("drag-over");
      const to = Number(el.dataset.idx);
      const from = dragFrom;
      dragFrom = null;
      if (from === null || from === to) return;
      actions.move(from, to, false);
    });
    container.addEventListener("dragend", () => {
      dragFrom = null;
      container.querySelectorAll(".route-step").forEach(node => node.classList.remove("dragging", "drag-over"));
    });

    return { render, renderItinerary: renderItineraryView, fillMoveSelect, apply: applyFrom,
      applyExternal: ({ details: given, position, move, toast }) => apply({ details: given, position, move, toast }) };
  }

  const api = { destinations, resolvePosition, apply, renderItinerary, create };
  if (typeof module !== "undefined") module.exports = api;
  root.ComiketRouteEditorList = api;
})(typeof window !== "undefined" ? window : globalThis);
