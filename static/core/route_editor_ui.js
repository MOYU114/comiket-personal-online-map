(function (root) {
  "use strict";
  const byId = id => document.getElementById(id);
  const all = selector => document.querySelectorAll(selector);
  const core = root.ComiketRouteEditor;

  function create({ ui, provider, render, toast, escapeHtml, prepare, saved, reload, focus }) {
    const controls = byId("routeEditControls");
    const strip = byId("routeDraftStrip");
    const getIdentity = () => JSON.stringify([ui.user?.id, ui.config?.event_code, ui.day]);
    const isBaseCurrent = (base, draft = base) => ui.route?.day === base.day && ui.route.edit?.version === base.edit.version &&
      (draft.preferred_side === base.preferred_side || ui.route.edit.side_version === base.edit.side_version) &&
      ui.route.entry?.id === base.entry.id && ui.route.ticket_type === base.ticket_type &&
      (ui.entryByDay?.[base.day] || base.entry.id) === base.entry.id &&
      (ui.ticketByDay?.[base.day] || base.ticket_type) === base.ticket_type;
    const editor = core.create({ provider, render, onError: toast, onSaved: saved, getIdentity, isBaseCurrent });
    const visible = () => editor.state?.route || ui.route;
    const includeDay = document.createElement("input");
    includeDay.type = "checkbox";
    includeDay.addEventListener("change", update);
    const dayChoice = document.createElement("label");
    dayChoice.className = "inline-chk";
    dayChoice.append(includeDay, "同时保存当天动线、入口和票种");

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
      return true;
    }

    function showPanel() {
      if (!open()) return;
      if (document.body.dataset.mobileTab && !controls.offsetWidth) {
        document.querySelector('[data-mobile-tab-target="route"]')?.click();
      }
      controls.scrollIntoView({ block: "nearest" });
    }

    function leave() {
      if (!editor.state) return true;
      if (editor.state.saving) { toast("动线正在保存，请稍候"); return false; }
      if (!root.confirm("放弃本次动线草稿？点「取消」继续编辑，或先点「确认生效」。")) return false;
      editor.cancel();
      return true;
    }

    function reset() {
      editor.reset();
      ui.editingRoute = false;
      ui.routeDraft = null;
      controls.hidden = strip.hidden = true;
      byId("routeDraftNotice").textContent = "";
      byId("routeDraftDiff").textContent = "";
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
      byId("btnRouteEdit").textContent = state ? "查看动线草稿" : "编辑动线";
      byId("btnResetOrder").hidden = !route?.steps.length || !!state?.selected || !ui.day;
      byId("btnResetOrder").disabled = !!state?.saving || !!state?.previewing || !!state?.conflict || !!route?.edit?.invalid_locks.length;
      byId("btnAnimate").disabled = !!state || !!ui.routeLoading || !route || !!route.edit?.invalid_locks.length;
      for (const button of all('[data-map-mode="add"], [data-map-mode="select"], #btnRerouteAccept, #btnRerouteRestore')) button.disabled = !!state;
      if (!state) return;
      const { base, selected, previewing, saving, groups, conflict } = state;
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
    for (const [action, name] of [["undo", "Undo"], ["cancel", "Cancel"]]) {
      for (const button of all(`#btnDraft${name}, [data-edit-action="${action}"]`)) button.addEventListener("click", editor[action]);
    }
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
    return { visible, move, update, leave, reset, stationControls, selection,
      get selected() { return editor.state?.selected; }, get saving() { return !!editor.state?.saving; } };
  }
  root.ComiketRouteEditorUI = { create };
})(window);
