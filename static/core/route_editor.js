(function (root) {
  "use strict";
  const groups = typeof module !== "undefined" ? require("./route_groups.js") : root.ComiketRouteGroups;
  const ids = route => route.steps.map(step => step.booth_id);
  const same = (first, second) => JSON.stringify(first) === JSON.stringify(second);
  const hasPair = (pairs, pair) => pairs.some(item => same(item, pair));
  const sameEntry = (route, base) => route.entry?.id === base.entry.id && route.ticket_type === base.ticket_type;
  const pathsOf = route => route?.manual_paths || route?.edit?.manual_paths || [];
  const pathKey = pair => pair.join("\u0000");

  function offsetPath(points, side) {
    if (points.length < 2) return points;
    const result = [points[0]];
    for (let index = 1; index < points.length; index++) {
      const start = points[index - 1];
      const end = points[index];
      const dx = end.x - start.x;
      const dy = end.y - start.y;
      const length = Math.hypot(dx, dy);
      if (length > 1) {
        const offset = Math.min(3.8, length / 8) * (side === "right" ? -1 : 1);
        const inset = Math.min(0.24, 7 / length);
        for (const part of [inset, 1 - inset]) {
          result.push({ x: start.x + dx * part + dy * offset / length, y: start.y + dy * part - dx * offset / length });
        }
      }
      result.push(end);
    }
    return result;
  }

  function create({ provider, render, onSaved, onError, getIdentity, isBaseCurrent = () => true, onProgress = () => {} }) {
    let session = null;
    let pending = null;
    const timeoutMs = 15000;

    function stopPreview() {
      if (!pending) return;
      const active = pending;
      pending = null;
      active.clear();
      active.controller.abort();
      Object.assign(session, { previewing:false, progress:'' });
    }

    function cancelPreview(reason = '已取消预览，保留原草稿') {
      if (!pending) return;
      sequence++;
      stopPreview();
      session.error = reason;
      render();
    }

    function previewSummary(body, result) {
      if (!body.strategy && !body.insert_id) return '';
      const moved = result.route.steps.filter((step,i) => step.booth_id !== body.ordered_ids[i]).length;
      const prefix = `本次变动 ${moved} 个摊位`;
      if (moved) return prefix;
      const reason = result.groups?.find(group => group.reason)?.reason;
      if (body.insert_id) return `${prefix}：没有更顺路的可用位置`;
      if (body.selected_ids?.length < 2) return `${prefix}：请至少选择两个可调换的摊位`;
      return `${prefix}：${reason || '在当前选区、锁定段和固定站限制下，未找到更合适的顺序'}`;
    }
    let sequence = 0;
    const updating = () => session && !session.saving && !session.conflict && session.identity === getIdentity();
    const isCurrent = token => session && session.identity === getIdentity() && token === sequence;

    function checkBase() {
      if (!session || session.conflict) return false;
      if (isBaseCurrent(session.base, session.route)) return true;
      sequence++;
      stopPreview();
      Object.assign(session, { conflict: true, previewing: false, saving: false,
        error: "清单、动线或入场信息已更新。草稿已保留，请载入最新计划后重新编辑。" });
      return false;
    }

    function matches(result, body) {
      return result?.request_id === body.request_id && result.route?.day === body.day &&
        (!body.ordered_ids || ('start' in body ? result.route.entry?.id === '__route__' && result.route.ticket_type === body.ticket : sameEntry(result.route, session.base)));
    }

    function begin(base, dynamic = false) {
      if (session || !base?.edit) return;
      session = { base, route: base, history: [], future: [], selected: null, selectedLeg: null, dynamic, identity: getIdentity(),
        previewing: false, saving: false, conflict: false, groups: [], error: "" };
      render();
    }

    function reset() {
      if (!session) return;
      sequence++;
      stopPreview();
      session = null;
    }

    function cancel() {
      if (!session || session.saving) return;
      reset();
      render();
    }

    function change(route, reports = [], recordHistory = true) {
      const previous = session.route;
      if (!same(ids(previous), ids(route)) || !same(previous.edit.locks, route.edit.locks) ||
          !same(pathsOf(previous), pathsOf(route)) || previous.preferred_side !== route.preferred_side) {
        if (!recordHistory) {
          Object.assign(session, { route, groups: reports, error: "" });
          render();
          return;
        }
        session.future.length = 0;
        session.history.push({ route: previous, groups: session.groups });
        if (session.history.length > 50) session.history.shift();
      }
      Object.assign(session, { route, groups: reports, error: "" });
      render();
    }

    function undo() {
      if (!updating()) return;
      const wasPreviewing = session.previewing;
      sequence++;
      stopPreview();
      if (!wasPreviewing && session.history.length) {
        session.future.push({ route: session.route, groups: session.groups });
        Object.assign(session, session.history.pop());
      }
      Object.assign(session, { previewing: false, summary:'', error: "" });
      render();
    }

    function redo() {
      if (!updating() || session.previewing || !session.future.length || !checkBase()) return;
      sequence++;
      session.summary = '';
      session.history.push({ route: session.route, groups: session.groups });
      Object.assign(session, session.future.pop(), { error: "" });
      render();
    }

    function prefer(side) {
      if (!updating() || session.previewing || !["left", "right"].includes(side)) return;
      change({ ...session.route, preferred_side: side }, session.groups);
    }

    function select(selected) {
      if (!updating()) return;
      sequence++;
      stopPreview();
      Object.assign(session, { selected, previewing: false, summary:'', groups: [], error: "" });
      render();
    }

    function selectRange(first, last) {
      if (!updating() || !session.selected || session.previewing) return;
      const keys = ids(session.route);
      const start = keys.indexOf(first);
      const end = keys.indexOf(last);
      if (start < 0 || end < 0) return;
      const selected = new Set(session.selected);
      for (const step of session.route.steps.slice(Math.min(start, end), Math.max(start, end) + 1)) {
        if (!step.booth.bought) selected.add(step.booth_id);
      }
      select(selected);
    }

    function selectLeg(pair) {
      if (!updating() || !Array.isArray(pair) || pair.length !== 2) return;
      session.selectedLeg = pair.slice();
      render();
    }

    function pathFor(route, pair) {
      const saved = pathsOf(route).find(path => same(path.pair, pair));
      if (saved) return saved.pts;
      const index = ids(route).findIndex((id, i) => id === pair[0] && ids(route)[i + 1] === pair[1]);
      return index >= 0 ? route.steps[index + 1]?.corridor_pts || null : null;
    }

    function waypointsFor(route, pair) {
      const saved = pathsOf(route).find(path => same(path.pair, pair));
      return saved?.visits || [];
    }

    function setPath(pair, points, { recordHistory = true, waypoints } = {}) {
      if (!updating() || !Array.isArray(points) || points.length < 2) return;
      const route = session.route;
      const paths = pathsOf(route).filter(path => !same(path.pair, pair));
      const step = route.steps[ids(route).indexOf(pair[1])];
      if (!step?.booth?.map_id) return;
      const entry = { pair: pair.slice(), map_id: step.booth.map_id, pts: points.map(point => ({ x: Number(point.x), y: Number(point.y) })) };
      if (Array.isArray(waypoints)) entry.waypoints = waypoints.map(point => ({ x: Number(point.x), y: Number(point.y), ...(point.axis ? { axis: point.axis } : {}) }));
      paths.push(entry);
      const next = { ...route, manual_paths: paths,
        edit: { ...route.edit, manual_paths: paths },
        steps: route.steps.map(item => item.booth_id === pair[1] ? { ...item, corridor_pts: entry.pts, manual_path: true } : item) };
      session.selectedLeg = pair.slice();
      change(next, session.groups, recordHistory);
    }

    function removePath(pair) {
      if (!updating()) return;
      const route = session.route;
      const paths = pathsOf(route).filter(path => !same(path.pair, pair));
      const index = ids(route).findIndex((id, i) => id === pair[0] && ids(route)[i + 1] === pair[1]);
      if (index < 0) return;
      const next = { ...route, manual_paths: paths, edit: { ...route.edit, manual_paths: paths },
        steps: route.steps.map((item, i) => i === index + 1 ? { ...item, corridor_pts: session.base.steps[index + 1]?.corridor_pts, manual_path: false } : item) };
      session.selectedLeg = pair.slice();
      change(next, session.groups);
    }

    function payload(ordered, locks, paths) {
      const { base } = session;
      const body = { request_id: ++sequence, day: base.day };
      if (ordered) {
        Object.assign(body, { entry: base.entry.id, ticket: base.ticket_type, version: base.edit.version, ordered_ids: ordered, locks,
          unlocked: base.edit.locks.filter(pair => !hasPair(locks, pair)) });
        if ('start' in session.route) Object.assign(body,{ start:session.route.start, end:session.route.end });
        const hasManual = paths !== undefined || pathsOf(base).length || pathsOf(session.route).length ||
          "manual_paths" in (base.edit || {}) || "manual_paths" in (session.route.edit || {});
        if (hasManual) body.manual_paths = paths === undefined ? pathsOf(session.route) : paths;
      }
      return body;
    }

    function fail(error) {
      session.error = error.message;
      session.conflict = error.code === "ROUTE_CONFLICT";
      render();
      onError(error.message);
    }

    async function preview({ order, locks, paths, strategy, insert = false, all = false, endpoints } = {}) {
      if (!updating()) return;
      if (!checkBase()) return render();
      const { route, selected } = session;
      const invalid = route.edit.invalid_locks;
      if (invalid.length && (strategy || order || !same(locks, route.edit.locks.filter(pair => !hasPair(invalid, pair))))) {
        return fail(new Error("请先解锁失效段并重新预览"));
      }
      const body = payload(order || ids(route), locks || route.edit.locks, paths);
      if (endpoints) Object.assign(body, endpoints);
      if (insert) body.insert_id = route.edit.insert_id;
      if (strategy) {
        body.strategy = strategy;
        if (selected && !all) body.selected_ids = [...selected];
      }
      stopPreview();
      Object.assign(session, { previewing:true, progress:'', summary:'', error:'' });
      const controller = new AbortController();
      const { signal } = controller;
      const started = Date.now();
      const expire = () => cancelPreview('预览超时（15 秒），未更改草稿。请缩小选区或稍后重试');
      const deadline = setTimeout(expire, timeoutMs);
      const ticker = setInterval(() => {
        if (!isCurrent(body.request_id)) return;
        const elapsed = Math.floor((Date.now() - started) / 1000);
        if (elapsed >= 3) {
          session.progress = `正在重排（已用 ${elapsed} 秒）`;
          onProgress(session.progress);
        }
      }, 1000);
      const active = pending = { controller, clear() { clearInterval(ticker); clearTimeout(deadline); } };
      render();
      try {
        const aborted = new Promise(resolve => signal.addEventListener('abort', () => resolve(null), { once:true }));
        const result = await Promise.race([provider.previewRoute(body, { signal }), aborted]);
        if (signal.aborted) return;
        if (Date.now() - started >= timeoutMs && pending === active) return expire();
        if (!isCurrent(body.request_id)) return;
        if (!checkBase()) return render();
        if (!matches(result, body) || result.route.edit?.version !== body.version) throw new Error("预览响应已失效，请重试");
        session.previewing = false;
        session.summary = previewSummary(body, result);
        change({ ...result.route, preferred_side: route.preferred_side }, result.groups);
      } catch (error) {
        if (!isCurrent(body.request_id)) return;
        session.previewing = false;
        if (error.name === 'TimeoutError' || error.name === 'AbortError') return expire();
        if (error instanceof TypeError && /fetch|network|offline/i.test(error.message)) {
          return fail(new Error(`网络连接失败，请检查连接后重试：${error.message}`));
        }
        fail(error);
      } finally {
        active.clear();
        if (pending === active) pending = null;
      }
    }

    function move(from, to, arrow) {
      if (!updating()) return;
      const { route, selected } = session;
      try {
        const order = groups.move(route.steps.map(step => step.booth), route.edit.locks, selected, from, to, arrow);
        return preview({ order });
      } catch (error) {
        fail(error);
      }
    }

    function toggleLock(index) {
      if (!updating()) return;
      const { steps, edit } = session.route;
      if (!steps[index] || !steps[index + 1]) return;
      const pair = [steps[index].booth_id, steps[index + 1].booth_id];
      const locks = hasPair(edit.locks, pair) ? edit.locks.filter(item => !same(item, pair)) : [...edit.locks, pair];
      return preview({ locks });
    }

    function changes(includeDay = false) {
      const { base, route } = session;
      const side = base.preferred_side !== route.preferred_side;
      const paths = !same(pathsOf(base), pathsOf(route));
      const confirmDay = !base.edit.fixed || base.edit.legacy || base.edit.context_changed;
      const order = !same(ids(base), ids(route)) || !same(base.edit.locks, route.edit.locks) ||
        paths || !same(base.start, route.start) || !same(base.end, route.end) ||
        Boolean(confirmDay && (!side || includeDay === true) && route.steps.length && !route.edit.invalid_locks.length);
      return { side, order };
    }

    async function save(includeDay = false) {
      if (!updating() || session.previewing) return;
      if (!checkBase()) return render();
      const { side, order } = changes(includeDay);
      if (!side && !order) return;
      const { route, base } = session;
      if (order && route.edit.invalid_locks.length) return fail(new Error("请先解锁失效段并重新预览"));
      const body = payload(order ? ids(route) : null, route.edit.locks);
      if (side) Object.assign(body, { preferred_side: route.preferred_side, side_version: base.edit.side_version });
      session.saving = true;
      render();
      let result;
      try {
        result = await provider.confirmRoute(body);
      } catch (error) {
        if (isCurrent(body.request_id)) {
          session.saving = false;
          fail(error);
        }
        return;
      }
      if (!isCurrent(body.request_id)) return;
      if (!checkBase()) return render();
      if (!matches(result, body) || (order && !same(ids(result.route), body.ordered_ids)) || (side && result.route.preferred_side !== body.preferred_side)) {
        session.saving = false;
        return fail(Object.assign(new Error("确认响应与草稿不符，请载入最新计划核对"), { code: "ROUTE_CONFLICT" }));
      }
      let restoreFailed = false;
      if (!order && !sameEntry(result.route, base)) {
        try {
          const view = await provider.planRoute({ day: base.day, entryId: base.entry.id, ticketType: base.ticket_type });
          if (view?.day === base.day && sameEntry(view, base) && view.edit?.side_version === result.route.edit.side_version) {
            result = { ...result, route: view };
          } else restoreFailed = true;
        } catch {
          restoreFailed = true;
        }
        if (!isCurrent(body.request_id)) return;
        if (!checkBase()) return render();
      }
      reset();
      onSaved(result, order);
      if (restoreFailed) onError("通行偏好已保存，未能恢复本次入口和票种预览");
    }

    return { get state() { return session; }, begin, cancel, cancelPreview, reset, undo, redo, prefer, select, selectRange, selectLeg,
      pathFor, waypointsFor, setPath, removePath, preview, move, toggleLock, save, changes, checkBase,
      get paths() { return pathsOf(session?.route); } };
  }

  const api = { create, offsetPath, hasPair };
  if (typeof module !== "undefined") module.exports = api;
  root.ComiketRouteEditor = api;
})(typeof window !== "undefined" ? window : globalThis);
