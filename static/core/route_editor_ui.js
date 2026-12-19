(function (root) {
  "use strict";
  const byId = id => document.getElementById(id);
  const all = selector => document.querySelectorAll(selector);
  const core = root.ComiketRouteEditor;
  const OPACITY_KEY = "cmk_map_opacity";

  function create({ ui, provider, render, toast, escapeHtml, prepare, saved, reload, focus }) {
    const controls = byId("routeEditControls");
    const strip = byId("routeDraftStrip");
    const modal = byId("routeEditorModal");
    const modalMap = byId("routeEditorMapSlot");
    const modalSidebar = byId("routeEditorSidebarSlot");
    const mapStage = byId("mapStageWrap");
    const mapStageHome = byId("mapStageHome");
    const controlsHome = byId("routeEditControlsHome");
    const pathEditor = byId("routePathEditor");
    const itinerarySection = typeof document.querySelector === "function" ? document.querySelector(".itinerary-section") : null;
    const manual = root.ComiketManualRouteEditor;
    let modalOpen = false;
    const getIdentity = () => JSON.stringify([ui.user?.id, ui.config?.event_code, ui.day]);
    const isBaseCurrent = (base, draft = base) => ui.route?.day === base.day && ui.route.edit?.version === base.edit.version &&
      (draft.preferred_side === base.preferred_side || ui.route.edit.side_version === base.edit.side_version) &&
      ui.route.entry?.id === base.entry.id && ui.route.ticket_type === base.ticket_type &&
      (ui.entryByDay?.[base.day] || base.entry.id) === base.entry.id &&
      (ui.ticketByDay?.[base.day] || base.ticket_type) === base.ticket_type;
    const editor = core.create({ provider, render, onError: toast, onSaved: (...args) => { closeModal(); saved(...args); }, getIdentity, isBaseCurrent });
    const visible = () => editor.state?.route || ui.route;
    const includeDay = document.createElement("input");
    includeDay.type = "checkbox";
    includeDay.addEventListener("change", update);
    const dayChoice = document.createElement("label");
    dayChoice.className = "inline-chk";
    dayChoice.append(includeDay, "同时保存当天动线、入口和票种");

    const homeAnchor = element => {
      if (!element || !element.parentNode || typeof document.createComment !== "function") return null;
      const anchor = document.createComment("route-editor-home");
      element.parentNode.insertBefore(anchor, element);
      return anchor;
    };
    const stripAnchor = homeAnchor(strip);
    const itineraryAnchor = homeAnchor(itinerarySection);
    const mapAnchor = mapStageHome ? null : homeAnchor(mapStage);
    const controlsAnchor = controlsHome ? null : homeAnchor(controls);

    const raf = fn => (typeof root.requestAnimationFrame === "function" ? root.requestAnimationFrame(fn) : setTimeout(fn, 0));
    const mapController = root.ComiketRouteEditorMap ? root.ComiketRouteEditorMap.create({
      ui, provider, render, toast,
      getRoute: () => visible(),
      getState: () => editor.state,
      getSelectedPair: () => editor.state?.selectedLeg || null,
      getWaypointsFor: (route, pair) => editor.waypointsFor(route, pair),
      selectLeg: pair => editor.selectLeg(pair),
      commitPath: (pair, pts, waypoints) => commitManualPath(pair, pts, waypoints),
      deleteWaypoint: (pair, index) => deleteWaypointAt(pair, index),
      mapStageWrap: mapStage,
    }) : null;

    // Base map opacity preference (persisted locally, adjustable in 规划设置)
    function readOpacity() {
      try {
        const value = Number(root.localStorage?.getItem?.(OPACITY_KEY));
        if (Number.isFinite(value) && value >= 0.15 && value <= 1) return value;
      } catch (_) {}
      return 0.55;
    }
    ui.mapOpacity = readOpacity();
    const opacityInput = byId("plannerMapOpacity");
    const opacityLabel = byId("plannerMapOpacityValue");
    function syncOpacityControl() {
      if (!opacityInput) return;
      const percent = Math.round((ui.mapOpacity || 0.55) * 100);
      opacityInput.value = String(percent);
      if (opacityLabel) opacityLabel.textContent = `${percent}%`;
    }
    syncOpacityControl();
    opacityInput?.addEventListener?.("input", () => {
      const percent = Math.max(15, Math.min(100, Number(opacityInput.value) || 55));
      ui.mapOpacity = percent / 100;
      if (opacityLabel) opacityLabel.textContent = `${percent}%`;
      try { root.localStorage?.setItem?.(OPACITY_KEY, String(ui.mapOpacity)); } catch (_) {}
      render();
    });
    let opacityBeforeDialog = null;
    byId("btnPlannerSettings")?.addEventListener?.("click", () => {
      syncOpacityControl();
      opacityBeforeDialog = ui.mapOpacity;
    });
    function restoreOpacity() {
      if (opacityBeforeDialog === null) return;
      const value = opacityBeforeDialog;
      opacityBeforeDialog = null;
      if (Math.abs((ui.mapOpacity || 0) - value) < 0.001) return;
      ui.mapOpacity = value;
      try { root.localStorage?.setItem?.(OPACITY_KEY, String(value)); } catch (_) {}
      syncOpacityControl();
      render();
    }
    // 规划设置「取消」/关闭时还原打开前的底图透明度（与其它设置行为一致）
    byId("plannerCancel")?.addEventListener?.("click", restoreOpacity);
    byId("plannerSave")?.addEventListener?.("click", () => { opacityBeforeDialog = null; });

    const listPanel = byId("listContainer")?.closest?.('[data-panel="list"]');
    const listHome = listPanel?.parentNode;
    const listNext = listPanel?.nextSibling;
    function openModal() {
      if (modalOpen || !modal) return;
      modalOpen = true;
      modal.hidden = false;
      modal.classList?.add("is-open");
      modal.classList?.remove("drawer-collapsed");
      if (modalMap && mapStage) modalMap.append(mapStage);
      if (modalSidebar) {
        if (strip) modalSidebar.append(strip);
        if (controls) modalSidebar.append(controls);
        if (itinerarySection) modalSidebar.append(itinerarySection);
        if (listPanel) modalSidebar.append(listPanel);
      }
      document.body?.classList?.add("route-editor-open");
      byId("routeEditorDrawerHandle")?.setAttribute?.("aria-expanded", "true");
      raf(() => {
        render();
        if (typeof root.dispatchEvent === "function" && typeof Event === "function") root.dispatchEvent(new Event("resize"));
      });
    }

    function closeModal() {
      if (!modalOpen) return;
      modalOpen = false;
      if (listHome) listHome.insertBefore(listPanel, listNext);
      if (itinerarySection) {
        if (itineraryAnchor?.parentNode) itineraryAnchor.parentNode.insertBefore(itinerarySection, itineraryAnchor.nextSibling);
      }
      if (controls) {
        if (controlsHome?.after) controlsHome.after(controls);
        else if (controlsAnchor?.parentNode) controlsAnchor.parentNode.insertBefore(controls, controlsAnchor.nextSibling);
      }
      if (mapStage) {
        if (mapStageHome?.after) mapStageHome.after(mapStage);
        else if (mapAnchor?.parentNode) mapAnchor.parentNode.insertBefore(mapStage, mapAnchor.nextSibling);
      }
      if (strip && stripAnchor?.parentNode) stripAnchor.parentNode.insertBefore(strip, stripAnchor.nextSibling);
      if (modal) {
        modal.hidden = true;
        modal.classList?.remove("is-open", "drawer-collapsed");
      }
      document.body?.classList?.remove("route-editor-open");
      byId("routeEditorDrawerHandle")?.setAttribute?.("aria-expanded", "false");
      raf(() => {
        render();
        if (typeof root.dispatchEvent === "function" && typeof Event === "function") root.dispatchEvent(new Event("resize"));
      });
    }

    function routeSegments(route) {
      return (route?.steps || []).slice(0, -1).map((step, index) => {
        const next = route.steps[index + 1];
        return { index, pair: [step.booth_id, next.booth_id], from: step, to: next,
          points: editor.pathFor(route, [step.booth_id, next.booth_id]) };
      }).filter(segment => segment.points?.length >= 2);
    }

    function pathLabel(segment) {
      return `${segment.index + 1} → ${segment.index + 2} · ${segment.to.booth.booth}`;
    }

    function selectedSegment() {
      const state = editor.state;
      const route = visible();
      return state?.selectedLeg && routeSegments(route).find(segment => core.hasPair([state.selectedLeg], segment.pair));
    }

    function renderPathEditor(route, state) {
      if (!pathEditor) return;
      const segments = routeSegments(route);
      if (!state || !segments.length) {
        pathEditor.hidden = true;
        pathEditor.replaceChildren();
        return;
      }
      pathEditor.hidden = false;
      const selected = state.selectedLeg && segments.find(segment => core.hasPair([state.selectedLeg], segment.pair));
      const selectedPair = selected?.pair || null;
      const locked = selected ? core.hasPair(route.edit.locks, selected.pair) : false;
      const manualPath = selected ? (route.manual_paths || []).find(path => core.hasPair([path.pair], selected.pair)) : null;
      const waypoints = selected ? editor.waypointsFor(route, selected.pair) : [];
      const waypointRows = waypoints.map((point, index) => `
        <div class="route-waypoint-row">
          <span>途经点 ${index + 1}</span>
          <small>${Number(point.x).toFixed(1)}, ${Number(point.y).toFixed(1)}</small>
          <button type="button" class="btn btn-sm" data-path-action="delete-waypoint" data-waypoint-index="${index}" ${locked ? "disabled" : ""}>删除</button>
        </div>`).join("");
      pathEditor.innerHTML = `
        <strong>改走法</strong>
        <div class="route-path-hint">先选一段 A → B，再从地图上的选中线段拖出途经点；拖动圆点移动，双击圆点或点「删除」移除。线路会吸附到泳道并自动补齐拐弯。</div>
        <div class="route-path-list">
          ${segments.map(segment => {
            const isLocked = core.hasPair(route.edit.locks, segment.pair);
            const isManual = (route.manual_paths || []).some(path => core.hasPair([path.pair], segment.pair));
            return `<button type="button" class="route-path-item ${selectedPair && core.hasPair([selectedPair], segment.pair) ? "is-selected" : ""} ${isLocked ? "is-locked" : ""}" data-path-pair="${escapeHtml(JSON.stringify(segment.pair))}">
              <span>${escapeHtml(pathLabel(segment))}</span><small>${isLocked ? "已锁定" : isManual ? `手动 ${(editor.waypointsFor(route, segment.pair) || []).length} 点` : "自动"}</small>
            </button>`;
          }).join("")}
        </div>
        ${selected ? `<div class="route-waypoint-list">${waypointRows || '<span class="route-path-hint">本段暂无手绘途经点，从选中线段拖出即可添加。</span>'}</div>
        <div class="route-path-actions">
          <button type="button" class="btn btn-sm" data-path-action="add" ${locked ? "disabled" : ""}>添加途经点</button>
          <button type="button" class="btn btn-sm" data-path-action="reset" ${locked || !manualPath ? "disabled" : ""}>恢复本段最短</button>
          <span class="route-path-hint">${locked ? "已锁定，解锁后可改线。" : manualPath ? `手动 ${waypoints.length} 个途经点` : "当前为自动最短"}</span>
        </div>` : '<div class="route-path-hint">在上方列表或地图点选一条动线段。</div>'}`;
    }

    function commitManualPath(pair, pts, waypoints) {
      if (!editor.state || !Array.isArray(pts) || pts.length < 2) return;
      const route = visible();
      const step = route.steps.find(item => item.booth_id === pair[1]);
      if (!step?.booth?.map_id) return;
      const paths = editor.paths.filter(path => !core.hasPair([path.pair], pair));
      const entry = {
        pair: pair.slice(), map_id: step.booth.map_id,
        pts: pts.map(point => ({ x: Number(point.x), y: Number(point.y) })),
        waypoints: (waypoints || []).map(point => ({ x: Number(point.x), y: Number(point.y), ...(point.axis ? { axis: point.axis } : {}) })),
      };
      paths.push(entry);
      editor.preview({ paths });
    }

    function resetSegmentPath(pair) {
      const paths = editor.paths.filter(path => !core.hasPair([path.pair], pair));
      editor.preview({ paths });
    }

    function deleteWaypointAt(pair, index) {
      const segment = selectedSegment();
      if (!segment || !manual || core.hasPair(visible().edit.locks, pair)) return;
      const waypoints = editor.waypointsFor(visible(), pair);
      if (!waypoints.length) return;
      const opts = mapController?.snapOptionsFor?.(segment.from.booth.map_id) || {};
      const result = manual.removeWaypoint(segment.points[0], waypoints, segment.points[segment.points.length - 1], index, ui.config, segment.from.booth.map_id, opts);
      if (!result || (result.waypoints.length && !result.pts)) return;
      if (!result.waypoints.length) resetSegmentPath(pair);
      else commitManualPath(pair, result.pts, result.waypoints);
    }

    function mutatePath(action, index) {
      const segment = selectedSegment();
      if (!segment || !manual || core.hasPair(visible().edit.locks, segment.pair)) return;
      if (action === "add") {
        const waypoints = editor.waypointsFor(visible(), segment.pair);
        const point = manual.midpoint(segment.points);
        if (!point) return;
        const opts = mapController?.snapOptionsFor?.(segment.from.booth.map_id) || {};
        const result = manual.addWaypoint(segment.points[0], waypoints, segment.points[segment.points.length - 1], point, ui.config, segment.from.booth.map_id, opts);
        if (result?.pts) commitManualPath(segment.pair, result.pts, result.waypoints);
      } else if (action === "reset") {
        resetSegmentPath(segment.pair);
      } else if (action === "delete-waypoint") {
        deleteWaypointAt(segment.pair, Number(index));
      }
    }

    function open() {
      if (editor.state) return true;
      if (!ui.day) { toast("请先选择具体日期"); return false; }
      const dynamic = ui.route?.is_dynamic_preview;
      const base = dynamic ? root.ComiketRerouteUi?.ctrl.state.originalRouteSnapshot : ui.route;
      if (!base?.edit || base.day !== ui.day || ui.routeLoading || !isBaseCurrent(base)) { toast("请等待当天动线加载完成"); return false; }
      if (prepare() === false) return false;
      includeDay.checked = false;
      editor.begin(base, dynamic);
      if (dynamic) {
        const pending = ui.route.steps.filter(step => !step.booth.bought).map(step => step.booth_id);
        let next = 0;
        const order = base.steps.map(step => step.booth.bought ? step.booth_id : pending[next++]);
        editor.preview({ order });
      }
      openModal();
      return true;
    }

    function showPanel() {
      if (!open()) return;
      openModal();
      controls?.scrollIntoView?.({ block: "nearest" });
    }

    function leave() {
      if (!editor.state) return true;
      if (editor.state.saving) { toast("动线正在保存，请稍候"); return false; }
      if (!root.confirm("放弃本次动线草稿？点「取消」继续编辑，或先点「确认生效」。")) return false;
      editor.cancel();
      closeModal();
      return true;
    }

    function reset() {
      editor.reset();
      ui.editingRoute = false;
      ui.routeDraft = null;
      controls.hidden = strip.hidden = true;
      byId("routeDraftNotice").textContent = "";
      byId("routeDraftDiff").textContent = "";
      closeModal();
    }

    function move(from, to, arrow = false) {
      if (!open()) return;
      if (editor.state.previewing) { toast("正在预览，请稍候"); return; }
      return editor.move(from, to, arrow);
    }

    function selection(id) {
      if (!editor.state?.selected) return;
      const selected = new Set(editor.state.selected);
      if (selected.has(id)) selected.delete(id);
      else selected.add(id);
      editor.select(selected);
    }

    function stationControls(route, index) {
      const { steps, edit } = route;
      const step = steps[index];
      const next = steps[index + 1];
      const picked = editor.state?.selected?.has(step.booth_id);
      const locked = next && edit && core.hasPair(edit.locks, [step.booth_id, next.booth_id]);
      const disabled = editor.state?.saving || editor.state?.conflict || editor.state?.previewing ? "disabled" : "";
      const checkbox = editor.state?.selected && !step.booth.bought
        ? `<label class="route-select"><input type="checkbox" data-route-select="${escapeHtml(step.booth_id)}" aria-label="选择第 ${index + 1} 站" ${picked ? "checked" : ""} ${disabled}></label>` : "";
      let lock = "";
      if (next && (locked || (editor.state && !step.booth.bought && !next.booth.bought && step.booth.map_id === next.booth.map_id && next.corridor_pts))) {
        const title = `${index + 1} → ${index + 2} ${next.booth.artist} · ${next.booth.booth}`;
        const label = locked ? (editor.state ? "解锁" : "已锁定") : "锁定";
        const blocked = editor.state && edit.invalid_locks.length ? "disabled" : disabled;
        lock = `<button type="button" class="btn btn-sm route-lock" data-lock-index="${index}" ${blocked}>${label} ${escapeHtml(title)}</button>`;
      }
      return { checkbox, lock, classes: `${picked ? "is-picked" : ""} ${locked ? "is-locked" : ""}` };
    }

    function renderGroups(route, selected) {
      const box = byId("routeGroups");
      box.replaceChildren();
      if (!selected) return;
      const runs = root.ComiketRouteGroups.splitGroups(route.steps.map(step => step.booth), route.edit.locks, selected);
      const active = runs.filter(run => !run.reason && run.blocks.length > 1);
      box.textContent = `已选 ${selected.size} 站 · 分 ${active.length} 段规划 `;
      for (const run of runs) {
        const label = run.start + 1 === run.end ? `${run.end}` : `${run.start + 1}～${run.end}`;
        if (run.reason || run.blocks.length === 1) {
          box.append(` ${label}：${run.reason || (run.end === run.start + 1 ? "没有相邻选中站" : "整段已锁定")} `);
        } else {
          const button = document.createElement("button");
          button.type = "button";
          button.className = "btn btn-sm";
          button.dataset.focus = route.steps[run.start].booth_id;
          button.textContent = label;
          button.addEventListener("click", () => focus(button.dataset.focus));
          box.append(button);
        }
      }
      const available = route.steps.filter(step => !step.booth.bought);
      if (available.length < 2) return;
      const [first, last] = ["起站", "止站"].map(label => {
        const select = document.createElement("select");
        select.setAttribute("aria-label", `连选${label}`);
        select.add(new Option(label, ""));
        for (const step of available) select.add(new Option(`第 ${step.order} 站`, step.booth_id));
        return select;
      });
      const add = document.createElement("button");
      add.type = "button";
      add.className = "btn btn-sm";
      add.textContent = "加入选区";
      add.addEventListener("click", () => {
        if (!first.value || !last.value) return toast("请选择起站和止站");
        editor.selectRange(first.value, last.value);
      });
      box.append(document.createElement("br"), first, " 至 ", last, " ", add);
    }

    function update() {
      if (editor.state && editor.state.identity !== getIdentity()) reset();
      if (editor.state) editor.checkBase();
      const state = editor.state;
      if (ui.editingRoute && !state) byId("mapPopover").classList.remove("open");
      ui.editingRoute = Boolean(state);
      ui.routeDraft = state?.route || null;
      controls.hidden = strip.hidden = !state;
      const route = visible();
      const status = state ? "草稿 · 未生效" : route?.is_dynamic_preview ? "临时 GPS 建议" :
        route?.edit?.legacy ? "旧手排" : route?.edit?.fixed ? "已确认动线" : "建议路线";
      const side = route?.preferred_side === "right" ? "右行优先" : "左行优先";
      byId("routePlanLabel").textContent = `${status} · ${side}`;
      const modalSummary = byId("routeModalSummary");
      if (modalSummary && route) {
        const exitLabel = route.steps?.[route.steps.length - 1]?.departure?.label || route.exit?.label || "";
        modalSummary.textContent = `${status} · ${route.day}日目 · ${route.steps.length} 站 · 入口：${route.entry?.label || "未选择"}${exitLabel ? ` · 出口：${exitLabel}` : ""}`;
      }
      byId("btnRouteEdit").textContent = state ? "查看动线草稿" : "编辑动线";
      byId("btnResetOrder").hidden = !route?.steps.length || !!state?.selected || !ui.day;
      byId("btnResetOrder").disabled = !!state?.saving || !!state?.previewing || !!state?.conflict || !!route?.edit?.invalid_locks.length;
      byId("btnAnimate").disabled = !!state || !!ui.routeLoading || !route || !!route.edit?.invalid_locks.length;
      for (const button of all('[data-map-mode="add"], [data-map-mode="select"], #btnRerouteAccept, #btnRerouteRestore')) button.disabled = !!state;
      if (!state) return;
      const { base, selected, previewing, saving, groups, conflict } = state;
      renderPathEditor(route, state);
      const changes = editor.changes();
      const optionalDay = changes.side && !changes.order && editor.changes(true).order;
      if (!optionalDay) includeDay.checked = false;
      changes.order ||= includeDay.checked;
      const onlySide = changes.side && !changes.order;
      const meters = route.total_meters - base.total_meters;
      const moved = route.steps.filter((step, index) => step.booth_id !== base.steps[index].booth_id).length;
      const late = route.steps.filter(step => step.late_risk).length;
      const summary = `${moved} 站换位 · 锁定 ${route.edit.locks.length} 段 · ${meters >= 0 ? "+" : ""}${meters} m · ${base.finish_clock} → ${route.finish_clock} · ${late} 站偏晚`;
      const transient = saving ? "正在保存…" : previewing ? "正在预览…" : "";
      byId("draftStripStatus").textContent = transient || state.error || (onlySide ? `仅保存全局偏好 · ${side}` : `${side} · ${summary}`);
      const scope = changes.order ? `第 ${base.day} 天动线 · ${base.entry.label} · ${base.ticket_label}` : "";
      const global = changes.side ? `全部日期和场馆改为${side}` : "";
      const diff = byId("routeDraftDiff");
      diff.textContent = [transient, state.dynamic && "来自临时 GPS 建议", summary, scope, global, onlySide && "不保存当天动线、入口和票种",
        ...groups.map(group => `${group.first}～${group.last}：${group.reason || ["已重排", ...group.boundaries].join("、")}`)].filter(Boolean).join(" · ");
      if (optionalDay) diff.append(" ", dayChoice);
      const invalid = route.edit.invalid_locks;
      const names = new Map(route.steps.map(step => [step.booth_id, `#${step.order} ${step.booth.artist}`]));
      byId("routeDraftNotice").textContent = [state.error, ...invalid.map(pair => `失效：${pair.map(id => names.get(id) || "已移除站点").join(" → ")}`)].filter(Boolean).join("；");
      renderGroups(route, selected);
      for (const control of controls.querySelectorAll("button, select, input")) control.disabled = saving || previewing || conflict;
      for (const button of all("[data-route-side]")) button.setAttribute("aria-pressed", String(route.preferred_side === button.dataset.routeSide));
      for (const button of all("[data-route-scope]")) {
        const scope = button.dataset.routeScope;
        if (scope === "clear") button.hidden = !selected;
        else button.setAttribute("aria-pressed", String(!!selected === (scope === "selected")));
      }
      for (const button of all("[data-strategy]")) button.disabled ||= !(selected ? selected.size : route.steps.length) || invalid.length > 0;
      byId("btnDraftOriginal").hidden = !state.dynamic;
      byId("btnDraftRelease").hidden = !invalid.length;
      byId("btnDraftReload").hidden = !state.conflict;
      byId("btnDraftReload").disabled = saving;
      for (const button of all('#btnDraftUndo, [data-edit-action="undo"]')) button.disabled = saving || conflict || (!previewing && !state.history.length);
      for (const button of all('#btnDraftCancel, [data-edit-action="cancel"]')) button.disabled = saving;
      for (const button of all('#btnDraftSave, [data-edit-action="save"]')) {
        button.textContent = onlySide ? "仅保存偏好" : "确认生效";
        button.disabled = saving || previewing || conflict || (!changes.side && !changes.order) || (changes.order && !!invalid.length);
      }
    }

    byId("btnRouteEdit").addEventListener("click", showPanel);
    byId("btnDraftPanel").addEventListener("click", showPanel);
    byId("btnResetOrder").addEventListener("click", () => { if (open()) editor.preview({ strategy: "smart" }); });
    byId("btnDraftOriginal").addEventListener("click", () => {
      const base = editor.state.base;
      editor.preview({ order: base.steps.map(step => step.booth_id), locks: base.edit.locks });
    });
    byId("btnDraftReload").addEventListener("click", () => { if (leave()) reload().catch(error => toast(error.message)); });
    byId("btnDraftRelease").addEventListener("click", () => {
      const edit = visible().edit;
      editor.preview({ locks: edit.locks.filter(pair => !core.hasPair(edit.invalid_locks, pair)) });
    });
    for (const button of all('#btnDraftUndo, [data-edit-action="undo"]')) button.addEventListener("click", editor.undo);
    for (const button of all('#btnDraftCancel, [data-edit-action="cancel"]')) button.addEventListener("click", () => {
      editor.cancel();
      closeModal();
    });
    for (const button of all('#btnDraftSave, [data-edit-action="save"]')) button.addEventListener("click", () => {
      if (ui.routeLoading) return toast("请等待当天动线加载完成");
      editor.save(includeDay.checked);
    });
    controls.addEventListener("click", event => {
      const button = event.target.closest("button");
      if (!button || !editor.state) return;
      const { routeSide, routeScope, strategy } = button.dataset;
      if (routeSide) editor.prefer(routeSide);
      if (routeScope) editor.select(routeScope === "all" ? null : routeScope === "clear" ? new Set() : editor.state.selected || new Set());
      if (strategy) editor.preview({ strategy });
    });
    pathEditor?.addEventListener("click", event => {
      const item = event.target.closest("[data-path-pair]");
      if (item) {
        try { editor.selectLeg(JSON.parse(item.dataset.pathPair)); } catch { toast("无法识别这段动线"); }
        return;
      }
      const actionButton = event.target.closest("[data-path-action]");
      if (actionButton) mutatePath(actionButton.dataset.pathAction, actionButton.dataset.waypointIndex);
    });
    byId("routeEditorClose")?.addEventListener("click", () => leave());
    modal?.addEventListener?.("click", event => { if (event.target === modal) leave(); });
    byId("routeEditorDrawerHandle")?.addEventListener?.("click", event => {
      if (!modal) return;
      const collapsed = modal.classList?.toggle?.("drawer-collapsed");
      event.currentTarget?.setAttribute?.("aria-expanded", String(!collapsed));
    });
    document.addEventListener?.("keydown", event => { if (event.key === "Escape" && modalOpen) leave(); });
    // M22: the merged checklist now owns the station rows; keep both containers wired.
    for (const host of [byId("itineraryList"), byId("listContainer")].filter(Boolean)) {
      host.addEventListener("change", event => {
        if (event.target.dataset?.routeSelect) selection(event.target.dataset.routeSelect);
      });
      host.addEventListener("click", event => {
        const button = event.target.closest("[data-lock-index]");
        if (!button) return;
        if (!editor.state) { showPanel(); return; }
        if (!editor.state.previewing) editor.toggleLock(Number(button.dataset.lockIndex));
      });
    }
    root.addEventListener("beforeunload", event => {
      if (!editor.state) return;
      event.preventDefault();
      event.returnValue = "";
    });
    document.addEventListener("click", event => {
      if (event.target.closest("#btnLogout, #btnAddFromX, #btnImportCsv, #btnPlannerSettings, #btnCloudSync, #popEditBtn, #popDeleteBtn, #btnBatchClear, #btnBatchWallS, [data-edit]") && !leave()) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    }, true);
    return { visible, move, update, leave, reset, stationControls, selection, selectLeg: editor.selectLeg,
      pathFor: editor.pathFor, waypointsFor: editor.waypointsFor, setPath: editor.setPath, removePath: editor.removePath,
      previewPaths: () => editor.preview({ paths: editor.paths }), commitManualPath, deleteWaypointAt,
      get selected() { return editor.state?.selected; }, get saving() { return !!editor.state?.saving; } };
  }
  root.ComiketRouteEditorUI = { create };
})(window);
