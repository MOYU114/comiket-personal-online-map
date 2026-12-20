/* Region snapshots and durable per-id outbox. Network waits never block edits. */
(function (root) {
  'use strict';
  const sorted = rows => [...rows].sort((a,b) => b.z-a.z || a.id.localeCompare(b.id));
  function merge(rows, changes) {
    const items = new Map(rows.map(r => [r.id,r]));
    for (const r of changes) r.deleted ? items.delete(r.id) : items.set(r.id,r);
    return sorted(items.values());
  }
  // Web Locks serialize uploads across windows, independently of IDB writes.
  // The in-process queue covers shared memory stores (including Node tests).
  const flights = new Map();
  function exclusive(key, run) {
    if (root.navigator?.locks) return root.navigator.locks.request(key, run);
    const next = (flights.get(key) || Promise.resolve()).then(run, run);
    flights.set(key, next);
    return next.finally(() => { if (flights.get(key) === next) flights.delete(key); });
  }
  const blank = () => ({rows:[], pending:[], revision:0, generation:0});
  function create({store, request, onChange, onError, online = () => root.navigator?.onLine !== false}) {
    const states = new Map();
    let active, owner, maps = [];
    function reset() { active = owner = null; maps = []; states.clear(); }
    function state(scope) {
      const key = 'regions:v1:' + JSON.stringify([scope.user_id, scope.event_code, scope.map_id]);
      if (!states.has(key)) states.set(key,{key, scope, pending:0, revision:-1});
      return states.get(key);
    }
    const live = s => states.get(s.key) === s;
    function publish(s,data) {
      if (!live(s) || (data.revision || 0) < s.revision) return;
      s.revision = data.revision || 0;
      s.pending = data.pending.length;
      if (active === s) onChange(data.rows,s.pending);
    }
    function fail(s,e) { if (live(s) && (active === s || s.pending)) onError(e,s.pending); }
    function open(scope) {
      const s = active = state(scope);
      return load(s,true);
    }
    async function load(s, pull) {
      try {
        const data = await store.getMeta(s.key) || blank();
        publish(s,data);
        if (pull || data.pending.length) await sync(s,pull);
      } catch (e) { fail(s,e); }
    }
    function restore(user_id,event_code,mapIds) {
      if (!user_id || !event_code) return reset();
      if (owner && owner.user_id === user_id && owner.event_code === event_code) return;
      reset();
      owner = {user_id,event_code};
      maps = mapIds.filter(id => id && id !== 'overview');
      return refresh();
    }
    function refresh() {
      if (owner) for (const map_id of maps) state({...owner,map_id});
      return Promise.all([...states.values()].map(s => load(s,active === s)));
    }
    async function save(changes) {
      const s = active;
      if (!s) throw Error('请先登录');
      const ids = new Set(changes.map(c => c.id));
      const data = await store.updateMeta(s.key, old => {
        if (!live(s)) throw Error('账号已切换');
        const prev = old || blank();
        const revision = (prev.revision || 0)+1;
        const items = changes.map(c => ({...c, version:(c.version || 0)+1, updated_at:new Date().toISOString()}));
        const pending = prev.pending.filter(c => !ids.has(c.id));
        for (const item of items) pending.push({...item, localRevision:revision});
        return {...prev, revision, rows:merge(prev.rows,items), pending};
      });
      publish(s,data);
      sync(s,false);
    }
    async function sync(s,pull) {
      if (!live(s) || !online()) return;
      try {
        await exclusive(s.key,async () => {
          while (live(s) && online()) {
            const before = await store.getMeta(s.key) || blank();
            if (!live(s) || !online()) return;
            publish(s,before);
            const batch = before.pending.slice(0,8);
            if (!batch.length && !pull) return;
            pull = false;
            const sent = new Map(batch.map(c => [c.id,c.localRevision]));
            const changes = batch.map(({localRevision,...item}) => item);
            const result = await request({...s.scope,changes});
            if (!live(s) || !Array.isArray(result.regions)) return;
            const data = await store.updateMeta(s.key, old => {
              const latest = old || blank();
              if (!live(s) || (latest.generation || 0) !== (before.generation || 0)) return latest;
              // A newer local revision (including a deletion) always wins over this reply.
              const pending = latest.pending.filter(c => !sent.has(c.id) || sent.get(c.id) !== c.localRevision);
              const local = pending.map(({localRevision,...item}) => item);
              return {revision:(latest.revision || 0)+1, generation:(latest.generation || 0)+1,
                pending, rows:merge(result.regions,local)};
            });
            publish(s,data);
            if (!data.pending.length) return;
          }
        });
      } catch (e) { fail(s,e); }
    }
    return {open,save,restore,refresh,reset};
  }
  const api = {create,sorted,merge};
  root.ComiketRegionStore = api;
  if (typeof module !== 'undefined') module.exports = api;
})(globalThis);
