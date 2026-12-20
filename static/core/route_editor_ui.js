(function (root) {
  "use strict";
  const byId = id => document.getElementById(id);
  const all = selector => document.querySelectorAll(selector);
  const core = root.ComiketRouteEditor;
  const OPACITY_KEY = "cmk_map_opacity";

  function create({ ui, provider, render, toast, escapeHtml, prepare, saved, reload, refresh, focus }) {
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
      ui.route.ticket_type === base.ticket_type &&
      (ui.ticketByDay?.[base.day] || base.ticket_type) === base.ticket_type;
    const editor = core.create({ provider, render, onError: toast, onSaved: (...args) => { closeModal(); saved(...args); }, getIdentity, isBaseCurrent,
      onProgress(message) {
        byId('draftStripStatus').textContent = message;
        byId('routeDraftDiff').textContent = message;
      }
    });
    const visible = () => editor.state?.route || ui.route;
    const includeDay = document.createElement("input");
    includeDay.type = "checkbox";
    includeDay.addEventListener("change", update);
    const dayChoice = document.createElement("label");
    dayChoice.className = "inline-chk";
    dayChoice.append(includeDay, "同时保存当天动线、起终点和票种");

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
      commitPath: path => commitManualPath(path),
      picking: () => !!editor.state?.pick,
      picked: point => showVisit({ ...editor.state.pick, ...point }),
      editVisit: (pair, index) => showVisit(editor.waypointsFor(visible(), pair)[index]),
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
      stopPick();
      byId("visitDialog")?.close?.();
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
      });
    }

    const sameMap = s => s.from.booth.map_id === s.to.booth.map_id;
    const available = s => sameMap(s) && s.points?.length >= 2 && !core.hasPair(visible().edit.locks, s.pair);
    const crossHint = "仅支持在同一张地图内添加途经点";
    const matches = (a, b) => core.hasPair([a], b);
    const legOf = pair => editor.paths.find(p => matches(p.pair, pair));
    const titleOf = p => p.name || `途经点 ${p.order}`;
    function pathLabel(segment) {
      const describe = (s, n) => `第${n}站 ${s.booth.booth} ${s.booth.artist || ""}`;
      return `${describe(segment.from, segment.index + 1)} → ${describe(segment.to, segment.index + 2)}`;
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
      const allowed = selected ? available(selected) : segments.some(available);
      const hint = selected && !sameMap(selected) ? crossHint : locked ? "请先解锁本段" : !allowed ?
        (segments.some(sameMap) ? "没有可编辑的路线段" : crossHint) : "拖动橙线调整走法。要在途中停留，请添加途经点。";
      const scroll = pathEditor.querySelector?.(".route-path-list")?.scrollTop || 0;
      pathEditor.innerHTML = `
        <strong>调整走法</strong>
        <div class="route-path-hint">${escapeHtml(hint)}</div>
        <div class="route-path-actions">
          <button type="button" class="btn btn-sm" data-path-action="add" ${allowed ? "" : "disabled"}>＋ 添加途经点</button>
          <button type="button" class="btn btn-sm" data-path-action="reset" ${!allowed || !manualPath?.controls?.length ? "disabled" : ""}>恢复本段最短</button>
          <button type="button" class="btn btn-sm" data-path-action="redo" ${state.future.length ? "" : "disabled"}>重做</button>
        </div>
        <div class="route-path-list">
          ${segments.map(segment => {
            const isLocked = core.hasPair(route.edit.locks, segment.pair);
            const path = legOf(segment.pair);
            const status = isLocked ? "已锁定" : !sameMap(segment) ? "跨地图" : path?.controls.length ? "手动调整" : "自动路线";
            const rows = (path?.visits || []).map((p, i) => `<div class="route-waypoint-row" data-visit-id="${escapeHtml(p.id)}">
              <div><b>◆ ${escapeHtml(titleOf(p))}</b> · ${Number(p.stay_mins)} 分钟${p.note ? `<p>${escapeHtml(p.note)}</p>` : ""}</div>
              <div role="group" aria-label="调整途经顺序">${[["edit","编辑"],["up","上移"],["down","下移"],["delete-waypoint","删除"]].map(([a,label]) =>
                `<button type="button" class="btn btn-sm" data-path-action="${a}" data-segment="${segment.index}" data-waypoint-index="${i}" ${isLocked || (a === "up" && !i) || (a === "down" && i === path.visits.length - 1) ? "disabled" : ""}>${label}</button>`).join("")}</div></div>`).join("");
            return `<button type="button" class="route-path-item ${selectedPair && matches(selectedPair, segment.pair) ? "is-selected" : ""} ${isLocked ? "is-locked" : ""}" data-path-pair="${escapeHtml(JSON.stringify(segment.pair))}">
              <span>${escapeHtml(pathLabel(segment))}</span><small>${status}</small></button>${rows}`;
          }).join("")}
        </div>`;
      const list = pathEditor.querySelector?.(".route-path-list");
      if (list) list.scrollTop = scroll;
    }

    function commitManualPath(...changes) {
      const state = editor.state;
      if (!state || state.previewing || state.saving || state.conflict) return;
      const paths = editor.paths.filter(p => !changes.some(c => matches(c.pair, p.pair)));
      for (const change of changes) {
        const s = routeSegments(visible()).find(s => matches(s.pair, change.pair));
        if (!s || !available(s)) return toast("请先选择同一地图内未锁定的路段");
        const { pair, controls, visits } = change;
        if (!controls.length && !visits.length) continue;
        const map_id = s.from.booth.map_id;
        if (visits.some(v => v.map_id !== map_id || v.day !== visible().day || v.event_code !== ui.config.event_code)) return toast(crossHint);
        paths.push({ pair, map_id, controls, pts: change.pts || s.points,
          visits: visits.map((p, i) => ({ ...p, order: i + 1, pair })) });
      }
      state.selectedLeg = changes.at(-1).pair;
      return editor.preview({ paths });
    }

    function withoutVisit(path, index) {
      return { ...path, visits: path.visits.filter((_, i) => i !== index),
        controls: path.controls.map(p => p.slot > index ? { ...p, slot: p.slot - 1 } : p) };
    }
    function deleteWaypointAt(pair, index) {
      const path = legOf(pair);
      if (path?.visits[index]) commitManualPath(withoutVisit(path, index));
    }

    function chooseEndpoint(side, point) {
      const route = visible();
      return editor.preview({ endpoints:{ start:route.start ?? null, end:route.end ?? null, [side]:point } });
    }
    function renderEndpoints(route,state) {
      for (const side of ['start','end']) {
        const name = side === 'start' ? 'Start' : 'End';
        const select = byId('route'+name), pick = byId('pick'+name);
        if (!select || !pick || !select.replaceChildren) continue;
        const p = route[side];
        const choices = route.steps.map(s => s.booth).filter(b => !b.bought);
        select.replaceChildren(new Option(side === 'start' ? '自动 · 首站' : '自动 · 末站',''));
        choices.forEach((b,i) => select.add(new Option(`${b.booth} ${b.artist || ''}`,String(i),false,p?.booth_id === b.id)));
        if (p?.kind === 'lane') select.add(new Option(`${p.map_id} 通道 ${p.x.toFixed(1)}, ${p.y.toFixed(1)}`,'lane',false,true));
        select.disabled = pick.disabled = !!(state.previewing || state.saving || state.conflict);
        select.onchange = () => {
          const b = choices[select.value];
          chooseEndpoint(side,b ? { kind:'booth', map_id:b.map_id, booth_id:b.id } : null);
        };
      }
    }
    function stopPick() {
      if (editor.state) editor.state.pick = null;
      byId("visitPick")?.remove?.();
      modal?.classList?.remove("is-picking");
    }
    function pickLocation(draft = {}) {
      const s = draft.pair ? routeSegments(visible()).find(s => matches(draft.pair, s.pair)) : selectedSegment();
      if (s && !available(s)) return toast(sameMap(s) ? "请先解锁路段" : crossHint);
      if (s && s.from.booth.map_id !== ui.mapId) return toast("请先切换到所选路段的地图");
      if (!routeSegments(visible()).some(t => available(t) && t.from.booth.map_id === ui.mapId)) return toast(crossHint);
      beginPick(draft);
    }
    function beginPick(draft) {
      editor.state.pick = draft;
      const bar = document.createElement("div");
      bar.id = "visitPick";
      bar.innerHTML = '请在地图通道上选择位置 <button type="button" class="btn btn-sm">取消选点</button>';
      bar.querySelector("button").addEventListener("click", stopPick);
      modalMap.append(bar);
      modal.classList.add("is-picking");
    }

    function showVisit(draft) {
      if (!draft || !editor.state) return;
      const { x, y, map_id } = draft;
      if (draft.endpoint) {
        stopPick();
        return chooseEndpoint(draft.endpoint,{ kind:'lane',map_id,x,y });
      }
      const origin = draft.id && editor.paths.find(p => p.visits.some(v => v.id === draft.id));
      if (origin && origin.map_id !== map_id) return toast(crossHint);
      const choices = routeSegments(visible()).filter(s => available(s) && s.from.booth.map_id === map_id);
      if (!choices.length) return toast(crossHint);
      const distance = s => Math.min(...s.points.slice(1).map((end, i) => {
        const q = manual.project(draft, s.points[i], end);
        return Math.hypot(q.x - x, q.y - y);
      }));
      const selected = choices.find(s => matches(s.pair, draft.pair || editor.state.selectedLeg)) ||
        choices.reduce((a, b) => distance(a) <= distance(b) ? a : b);
      stopPick();
      const cells = mapController.snapOptionsFor(map_id).cells || [];
      const dist = c => Math.hypot((+c.x0 + +c.x1) / 2 - x, (+c.y0 + +c.y1) / 2 - y);
      const near = cells.reduce((a, b) => !a || dist(b) < dist(a) ? b : a, null);
      const where = near ? `${near.hall} · ${near.block}区附近` : ({e123:"东1～3",e7:"东7",w12:"西1～2",s12:"南1～2"})[map_id];
      const dialog = document.createElement("dialog");
      dialog.id = "visitDialog";
      dialog.innerHTML = `<form><h3>${origin ? "编辑" : "添加"}途经点</h3>
        <label>途经点名称<input name="title" maxlength="60" placeholder="留空时自动编号"></label>
        <div>所在位置：${escapeHtml(where)} <button type="button" class="btn btn-sm" id="visitReposition">重新选择位置</button></div>
        <label>插入位置<select name="segment">${choices.map(s => `<option value="${s.index}" ${selected === s ? "selected" : ""}>${escapeHtml(pathLabel(s))}</option>`).join("")}</select></label>
        <label>途经点备注<textarea name="note" maxlength="500" rows="3" placeholder="例如：11:30 和朋友碰头"></textarea></label>
        <label>预计停留（分钟）<input name="stay" type="number" min="0" max="1440" step="1" inputmode="numeric"></label>
        <footer><button type="button" class="btn" id="visitCancel">取消</button><button type="submit" class="btn btn-primary">${origin ? "确认修改" : "确认添加"}</button></footer></form>`;
      modal.append(dialog);
      const form = dialog.querySelector("form"), fields = form.elements;
      fields.title.value = draft.name || "";
      fields.note.value = draft.note || "";
      fields.stay.value = draft.stay_mins ?? 0;
      const read = () => ({ ...draft, name: fields.title.value.trim(), note: fields.note.value,
        pair: choices.find(s => s.index === Number(fields.segment.value)).pair, stay_mins: Number(fields.stay.value || 0) });
      dialog.addEventListener("close", () => dialog.remove());
      byId("visitCancel").addEventListener("click", () => dialog.close());
      byId("visitReposition").addEventListener("click", () => { const next = read(); dialog.close(); pickLocation(next); });
      form.addEventListener("submit", event => {
        event.preventDefault();
        const v = read();
        if (!Number.isInteger(v.stay_mins) || v.stay_mins < 0 || v.stay_mins > 1440) return toast("请填写 0 到 1440 的整数");
        const target = legOf(v.pair) || { pair: v.pair, controls: [], visits: [] };
        if (!origin) Object.assign(v, { id: root.crypto.randomUUID(), day: visible().day, event_code: ui.config.event_code });
        const changes = [];
        if (origin && origin !== target) changes.push(withoutVisit(origin, origin.visits.findIndex(p => p.id === v.id)));
        const visits = origin === target ? target.visits.map(p => p.id === v.id ? v : p) : [...target.visits, v];
        dialog.close();
        commitManualPath(...changes, { ...target, visits });
      });
      dialog.showModal();
    }

    function mutatePath(action, index, segmentIndex) {
      if (action === "redo") return editor.redo();
      if (action === "add") return pickLocation();
      const s = routeSegments(visible())[segmentIndex] || selectedSegment();
      if (!s || !available(s)) return;
      const path = legOf(s.pair);
      if (!path) return;
      if (action === "reset") return commitManualPath({ ...path, controls: [] });
      if (action === "delete-waypoint") return deleteWaypointAt(s.pair, index);
      if (action === "edit") return showVisit(path.visits[index]);
      const other = index + (action === "up" ? -1 : 1);
      const visits = path.visits.slice();
      if (!visits[other] || !visits[index]) return;
      [visits[index], visits[other]] = [visits[other], visits[index]];
      commitManualPath({ ...path, visits });
    }

    function open() {
      if (editor.state) return true;
      if (!ui.day) { toast("请先选择具体日期"); return false; }
      const dynamic = ui.route?.is_dynamic_preview;
      const base = dynamic ? root.ComiketRerouteUi?.ctrl.state.originalRouteSnapshot : ui.route;
      if (!base?.edit || base.day !== ui.day || ui.routeLoading || !isBaseCurrent(base)) { toast("请等待当天动线加载完成"); return false; }
      if ((base.offline || base.edit.version === "offline") && !provider.isOffline &&
          (typeof navigator === "undefined" || navigator.onLine !== false)) {
        toast("正在同步服务端动线，请稍后再编辑");
        Promise.resolve(refresh?.()).catch(() => null);
        return false;
      }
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
      // Contiguous runs remain useful for locating selections, not as planning boundaries.
      const ranges = [];
      route.steps.forEach(({ booth_id }, index) => {
        if (!selected.has(booth_id)) return;
        if (ranges.at(-1)?.last === index) ranges.at(-1).last++;
        else ranges.push({ first:index + 1, last:index + 1, id:booth_id });
      });
      box.textContent = `已选 ${selected.size} 站 · 分 ${ranges.length} 段定位 · 只调换选中摊位之间的先后，未选站位置不变。`;
      for (const { first, last, id } of ranges) {
        if (first === last) continue;
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn btn-sm';
        button.dataset.focus = id;
        button.textContent = `${first}～${last}`;
        button.addEventListener('click', () => focus(id));
        box.append(button);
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
        route?.edit?.legacy ? "旧手排" : route?.edit?.fixed ? "已确认动线" : "清单顺序";
      const side = route?.preferred_side === "right" ? "右行优先" : "左行优先";
      byId("routePlanLabel").textContent = `${status} · ${side}`;
      const modalSummary = byId("routeModalSummary");
      if (modalSummary && route) {
        const exitLabel = route.exit?.booth || route.exit?.label || "";
        modalSummary.textContent = `${status} · ${route.day}日目 · ${route.steps.length} 站 · 起点：${route.entry?.booth || route.entry?.label || "未选择"}${exitLabel ? ` · 终点：${exitLabel}` : ""}`;
      }
      byId("btnRouteEdit").textContent = state ? "查看动线草稿" : "编辑动线";
      byId("btnResetOrder").hidden = !route?.steps.length || !!state?.selected || !ui.day;
      byId("btnResetOrder").disabled = !!state?.saving || !!state?.previewing || !!state?.conflict || !!route?.edit?.invalid_locks.length;
      byId("btnAnimate").disabled = !!state || !!ui.routeLoading || !route || !!route.edit?.invalid_locks.length;
      for (const button of all('[data-map-mode="add"], [data-map-mode="select"], #btnRerouteAccept, #btnRerouteRestore')) button.disabled = !!state;
      if (!state) return;
      const { base, selected, previewing, saving, groups, conflict } = state;
      renderEndpoints(route, state);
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
      const transient = saving ? "正在保存…" : previewing ? state.progress || "正在预览…" : "";
      byId("draftStripStatus").textContent = transient || state.error || (onlySide ? `仅保存全局偏好 · ${side}` : `${side} · ${summary}`);
      const scope = changes.order ? `第 ${base.day} 天动线 · ${route.entry?.booth || route.entry?.label || "未选择"} · ${base.ticket_label}` : "";
      const global = changes.side ? `全部日期和场馆改为${side}` : "";
      const diff = byId("routeDraftDiff");
      diff.textContent = transient || [state.summary, state.dynamic && "来自临时 GPS 建议", `与确认版相比：${summary}`, scope, global, onlySide && "不保存当天动线、起终点和票种",
        ...groups.map(group => `${group.first}～${group.last}：${group.reason || ["已重排", ...(group.boundaries || [])].join("、")}`)].filter(Boolean).join(" · ");
      if (optionalDay) diff.append(" ", dayChoice);
      const invalid = route.edit.invalid_locks;
      const names = new Map(route.steps.map(step => [step.booth_id, `#${step.order} ${step.booth.artist}`]));
      byId("routeDraftNotice").textContent = [state.error, ...invalid.map(pair => `失效：${pair.map(id => names.get(id) || "已移除站点").join(" → ")}`)].filter(Boolean).join("；");
      renderGroups(route, selected);
      for (const control of controls.querySelectorAll("button, select, input")) control.disabled = saving || previewing || conflict || (!!control.closest?.("#routePathEditor") && control.disabled);
      for (const button of all("[data-route-side]")) button.setAttribute("aria-pressed", String(route.preferred_side === button.dataset.routeSide));
      for (const button of all("[data-route-scope]")) {
        const scope = button.dataset.routeScope;
        if (scope === "clear") button.hidden = !selected;
        else button.setAttribute("aria-pressed", String(!!selected === (scope === "selected")));
      }
      for (const button of all("[data-strategy]")) button.disabled ||= !(selected ? selected.size : route.steps.length) || invalid.length > 0;
      const cancel = byId('btnCancelPreview');
      if (cancel) cancel.disabled = cancel.hidden = !previewing;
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
    function replan(strategy) {
      const route = visible();
      if ((route.edit.locks.length || route.manual_paths?.length) &&
          !window.confirm('重新规划保留锁定段，可能覆盖手绘路线。继续预览？确认动线后才会保存。')) return;
      editor.preview({ strategy });
    }
    for (const side of ['Start', 'End']) {
      byId('pick'+side)?.addEventListener('click', () => {
        stopPick();
        beginPick({ endpoint:side.toLowerCase() });
      });
    }
    byId('btnCancelPreview')?.addEventListener('click', () => editor.cancelPreview());
    byId('btnInsertAlong')?.addEventListener('click', () => {
      if (!visible()?.edit?.insert_id) return window.alert('请先添加一个新摊位');
      editor.preview({ insert:true });
    });
    byId("btnResetOrder").addEventListener("click", () => { if (open()) replan('smart'); });
    byId("btnDraftOriginal").addEventListener("click", () => {
      const base = editor.state.base;
      editor.preview({ order: base.steps.map(step => step.booth_id), locks: base.edit.locks,
        paths:base.manual_paths || [], endpoints:{ start:base.start ?? null, end:base.end ?? null } });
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
      if (strategy) replan(strategy);
    });
    pathEditor?.addEventListener("click", event => {
      const item = event.target.closest("[data-path-pair]");
      if (item) {
        try { editor.selectLeg(JSON.parse(item.dataset.pathPair)); } catch { toast("无法识别这段动线"); }
        return;
      }
      const actionButton = event.target.closest("[data-path-action]");
      if (actionButton) mutatePath(actionButton.dataset.pathAction, Number(actionButton.dataset.waypointIndex), Number(actionButton.dataset.segment));
    });
    byId("routeEditorClose")?.addEventListener("click", () => leave());
    modal?.addEventListener?.("click", event => { if (event.target === modal) leave(); });
    byId("routeEditorDrawerHandle")?.addEventListener?.("click", event => {
      if (!modal) return;
      const collapsed = modal.classList?.toggle?.("drawer-collapsed");
      event.currentTarget?.setAttribute?.("aria-expanded", String(!collapsed));
    });
    document.addEventListener?.("keydown", event => {
      if (event.key !== "Escape" || !modalOpen || byId("visitDialog")?.open) return;
      if (editor.state?.pick) stopPick();
      else leave();
    });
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
    root.ComiketDrafts?.connect(ui, toast, editor, reset, provider.isOffline);
    return { visible, move, update, leave, reset, stationControls, selection, selectLeg: editor.selectLeg,
      pathFor: editor.pathFor, waypointsFor: editor.waypointsFor, setPath: editor.setPath, removePath: editor.removePath,
      previewPaths: () => editor.preview({ paths: editor.paths }), commitManualPath, deleteWaypointAt,
      get selected() { return editor.state?.selected; }, get saving() { return !!editor.state?.saving; } };
  }
  root.ComiketRouteEditorUI = { create };
})(window);
