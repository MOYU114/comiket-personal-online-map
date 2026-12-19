/* Region snapshots and durable per-id outbox. Network waits never block edits. */
(function (root) {
  'use strict';
  const sorted = rows => [...rows].sort((a,b) => b.z-a.z || a.id.localeCompare(b.id));
  function merge(rows, changes) {
    const items = new Map(rows.map(r => [r.id,r]));
    for (const r of changes) r.deleted ? items.delete(r.id) : items.set(r.id,r);
    return sorted(items.values());
  }
  function create({store, request, onChange, onError, online = () => root.navigator?.onLine !== false}) {
    const states = new Map();
    let active;
    function open(scope) {
      const key = 'regions:v1:' + JSON.stringify([scope.user_id, scope.event_code, scope.map_id]);
      if (!states.has(key)) {
        const s = {key, scope, rows:[], pending:[], chain:Promise.resolve()};
        states.set(key,s);
        s.chain = store.getMeta(key).then(data => {
          if (data) { s.rows = data.rows; s.pending = data.pending; }
          notify(s);
        });
      }
      active = states.get(key);
      notify(active);
      sync(active);
    }
    function notify(s) { if (active === s) onChange(s.rows, s.pending.length); }
    function transaction(s, fn) {
      const work = s.chain.then(async () => {
        const next = fn();
        await store.setMeta(s.key,next);
        Object.assign(s,next);
        notify(s);
      });
      s.chain = work.catch(() => {});
      return work;
    }
    async function save(changes) {
      const s = active;
      if (!s) throw Error('请先登录');
      const items = changes.map(c => ({...c, version:(c.version || 0)+1, updated_at:new Date().toISOString()}));
      const ids = new Set(items.map(c => c.id));
      await transaction(s, () => ({rows:merge(s.rows,items), pending:[...s.pending.filter(c => !ids.has(c.id)), ...items]}));
      sync(s);
    }
    async function sync(s) {
      if (!online() || s.busy || !states.has(s.key)) return;
      s.busy = true;
      try {
        await s.chain;
        do {
          if (!states.has(s.key) || !online()) return;
          const changes = s.pending.slice(0, 8);
          const result = await request({...s.scope,changes});
          if (!states.has(s.key) || !Array.isArray(result.regions)) return;
          await transaction(s, () => {
            // Retain replacements written while an older revision was travelling.
            const pending = s.pending.filter(item => !changes.includes(item));
            return {pending,rows:merge(result.regions,pending)};
          });
        } while (s.pending.length);
      } catch (e) { if (active === s) onError(e,s.pending.length); }
      finally { s.busy = false; }
    }
    return {open, save, reset() { active = null; states.clear(); },
      refresh() { return Promise.all([...states.values()].map(sync)); }};
  }
  const api = {create,sorted,merge};
  root.ComiketRegionStore = api;
  if (typeof module !== 'undefined') module.exports = api;
})(globalThis);
