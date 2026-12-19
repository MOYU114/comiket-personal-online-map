(function (root) {
  "use strict";
  const groups = typeof module !== "undefined" ? require("./route_groups.js") : root.ComiketRouteGroups;
  const ids = route => route.steps.map(step => step.booth_id);
  const same = (first, second) => JSON.stringify(first) === JSON.stringify(second);
  const hasPair = (pairs, pair) => pairs.some(item => same(item, pair));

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

  function create({ provider, render, onSaved, onError, getIdentity }) {
    let session = null;
    let sequence = 0;
    const updating = () => session && !session.saving && session.identity === getIdentity();
    const isCurrent = token => session && session.identity === getIdentity() && token === sequence;

    function begin(base, dynamic = false) {
      if (session || !base?.edit) return;
      session = { base, route: base, history: [], selected: null, dynamic, identity: getIdentity(),
        previewing: false, saving: false, groups: [], error: "" };
      render();
    }

    function reset() {
      if (!session) return;
      sequence++;
      session = null;
    }

    function cancel() {
      if (!session || session.saving) return;
      reset();
      render();
    }

    function change(route, reports = []) {
      const previous = session.route;
      if (!same(ids(previous), ids(route)) || !same(previous.edit.locks, route.edit.locks) || previous.preferred_side !== route.preferred_side) {
        session.history.push({ route: previous, groups: session.groups });
        if (session.history.length > 50) session.history.shift();
      }
      Object.assign(session, { route, groups: reports, error: "" });
      render();
    }

    function undo() {
      if (!updating()) return;
      sequence++;
      if (!session.previewing && session.history.length) Object.assign(session, session.history.pop());
      Object.assign(session, { previewing: false, error: "" });
      render();
    }

    function prefer(side) {
      if (!updating() || session.previewing || !["left", "right"].includes(side)) return;
      change({ ...session.route, preferred_side: side }, session.groups);
    }

    function select(selected) {
      if (!updating()) return;
      sequence++;
      Object.assign(session, { selected, previewing: false, groups: [], error: "" });
      render();
    }

    function payload(ordered, locks) {
      const { base } = session;
      const body = { request_id: ++sequence, day: base.day, entry: base.entry.id, ticket: base.ticket_type };
      if (ordered) {
        Object.assign(body, { version: base.edit.version, ordered_ids: ordered, locks,
          unlocked: base.edit.locks.filter(pair => !hasPair(locks, pair)) });
      }
      return body;
    }

    function fail(error) {
      session.error = error.message;
      session.conflict = error.code === "ROUTE_CONFLICT";
      render();
      onError(error.message);
    }

    async function preview({ order, locks, strategy, all = false } = {}) {
      if (!updating()) return;
      const { route, selected } = session;
      const body = payload(order || ids(route), locks || route.edit.locks);
      if (strategy) {
        body.strategy = strategy;
        if (selected && !all) body.selected_ids = [...selected];
      }
      session.previewing = true;
      session.error = "";
      render();
      try {
        const result = await provider.previewRoute(body);
        if (!isCurrent(body.request_id)) return;
        if (result.request_id !== body.request_id) throw new Error("预览响应已失效，请重试");
        session.previewing = false;
        change({ ...result.route, preferred_side: route.preferred_side }, result.groups);
      } catch (error) {
        if (!isCurrent(body.request_id)) return;
        session.previewing = false;
        fail(error);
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
      const pair = [steps[index].booth_id, steps[index + 1].booth_id];
      const locks = hasPair(edit.locks, pair) ? edit.locks.filter(item => !same(item, pair)) : [...edit.locks, pair];
      return preview({ locks });
    }

    function changes() {
      const { base, route } = session;
      const side = base.preferred_side !== route.preferred_side;
      const order = !same(ids(base), ids(route)) || !same(base.edit.locks, route.edit.locks) ||
        ((!base.edit.fixed || base.edit.context_changed) && !side && route.steps.length > 0);
      return { side, order };
    }

    async function save() {
      if (!updating() || session.previewing) return;
      const { side, order } = changes();
      if (!side && !order) return;
      const { route, base } = session;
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
      reset();
      onSaved(result, order);
    }

    return { get state() { return session; }, begin, cancel, reset, undo, prefer, select, preview, move, toggleLock, save, changes };
  }

  const api = { create, offsetPath, hasPair };
  if (typeof module !== "undefined") module.exports = api;
  root.ComiketRouteEditor = api;
})(typeof window !== "undefined" ? window : globalThis);
