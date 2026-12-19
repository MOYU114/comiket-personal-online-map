/**
 * Comiket Planner — M17 iOS PWA offline storage (IndexedDB).
 *
 * Per-user namespace:
 *   - snapshots: `{ userId, booths, savedAt }` (last verified /api/booths response)
 *   - pending:   ordered PATCH ops `{ seq, userId, boothId, patch, createdAt }`
 *   - sync_failures: permanent 4xx replay failures `{ seq, userId, boothId, patch, status, error, reason, failedAt }`
 *   - meta:      `config` / `auth_user` / `auth_me` (never tokens or secrets)
 *
 * Never stores session cookies, auth tokens or cross-user data. The browser
 * only writes a snapshot after `/api/auth/me` (or the login response) proves
 * which user is signed in, and logout calls `clearUser(userId)` immediately.
 * Exposes `window.ComiketIDBStore` in browsers and `module.exports` in Node.js.
 */
(function (root) {
  "use strict";

  const DB_NAME = "comiket_offline_pwa";
  const DB_VERSION = 2;
  const STORE_META = "meta";
  const STORE_SNAPSHOTS = "snapshots";
  const STORE_PENDING = "pending";
  const STORE_FAILURES = "sync_failures";

  function clone(value) {
    if (value === undefined) return undefined;
    return JSON.parse(JSON.stringify(value));
  }

  function sanitizePatch(patch) {
    const out = {};
    if (!patch || typeof patch !== "object" || Array.isArray(patch)) return out;
    for (const key of Object.keys(patch)) {
      if (key === "__proto__" || key === "constructor" || key === "prototype") continue;
      if (key === "id" || key === "user_id") continue;
      if (patch[key] !== undefined) out[key] = clone(patch[key]);
    }
    return out;
  }

  function applyPatchToBooths(booths, boothId, patch) {
    const safePatch = sanitizePatch(patch);
    let updated = null;
    const next = (Array.isArray(booths) ? booths : []).map((booth) => {
      if (!booth || booth.id !== boothId) return booth;
      updated = { ...booth, ...safePatch };
      return updated;
    });
    return { booths: next, booth: updated };
  }

  function applyPendingOps(booths, ops) {
    let out = Array.isArray(booths) ? booths.slice() : [];
    const ordered = (Array.isArray(ops) ? ops : []).slice().sort((a, b) => (a.seq || 0) - (b.seq || 0));
    for (const op of ordered) {
      if (!op || !op.boothId) continue;
      out = applyPatchToBooths(out, String(op.boothId), op.patch).booths;
    }
    return out;
  }

  function requestPromise(request) {
    return new Promise((resolve, reject) => {
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error || new Error("IndexedDB request failed"));
    });
  }

  function transactionDone(tx) {
    return new Promise((resolve, reject) => {
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error || new Error("IndexedDB transaction failed"));
      tx.onabort = () => reject(tx.error || new Error("IndexedDB transaction aborted"));
    });
  }

  function createIDBStore(options) {
    const opts = options || {};
    const factory = opts.factory || (root && root.indexedDB);
    const dbName = opts.dbName || DB_NAME;
    let dbPromise = null;

    function openDb() {
      if (!factory) return Promise.reject(new Error("IndexedDB unavailable"));
      if (dbPromise) return dbPromise;
      dbPromise = new Promise((resolve, reject) => {
        const request = factory.open(dbName, DB_VERSION);
        let abandoned = false;
        const fail = () => {
          abandoned = true;
          clearTimeout(timer);
          root.ComiketStartup?.emit("idb", "blocked");
          reject(new Error("IndexedDB open blocked"));
        };
        const timer = setTimeout(fail,1200);
        request.onupgradeneeded = () => {
          const db = request.result;
          if (!db.objectStoreNames.contains(STORE_META)) {
            db.createObjectStore(STORE_META, { keyPath: "key" });
          }
          if (!db.objectStoreNames.contains(STORE_SNAPSHOTS)) {
            db.createObjectStore(STORE_SNAPSHOTS, { keyPath: "userId" });
          }
          if (!db.objectStoreNames.contains(STORE_PENDING)) {
            const pending = db.createObjectStore(STORE_PENDING, { keyPath: "seq", autoIncrement: true });
            pending.createIndex("userId", "userId", { unique: false });
          }
          if (!db.objectStoreNames.contains(STORE_FAILURES)) {
            const failures = db.createObjectStore(STORE_FAILURES, { keyPath: "seq", autoIncrement: true });
            failures.createIndex("userId", "userId", { unique: false });
          }
        };
        request.onsuccess = () => {
          clearTimeout(timer);
          const db = request.result;
          if (abandoned) return db.close();
          db.onversionchange = () => { db.close(); dbPromise = null; };
          resolve(db);
        };
        request.onerror = request.onblocked = fail;
      });
      dbPromise.catch(() => { dbPromise = null; });
      return dbPromise;
    }

    async function getMeta(key) {
      const db = await openDb();
      const tx = db.transaction(STORE_META, "readonly");
      const record = await requestPromise(tx.objectStore(STORE_META).get(String(key)));
      return record ? record.value : null;
    }

    async function setMeta(key, value) {
      const db = await openDb();
      const tx = db.transaction(STORE_META, "readwrite");
      tx.objectStore(STORE_META).put({
        key: String(key),
        value: clone(value),
        updatedAt: new Date().toISOString(),
      });
      await transactionDone(tx);
    }

    // The read and synchronous reducer run in one transaction shared across tabs.
    async function updateMeta(key, reduce) {
      const db = await openDb();
      const tx = db.transaction(STORE_META, "readwrite");
      const done = transactionDone(tx);
      const meta = tx.objectStore(STORE_META);
      const read = meta.get(String(key));
      let value, failure;
      read.onsuccess = () => {
        try {
          value = reduce(read.result?.value ?? null);
          meta.put({key:String(key), value, updatedAt:new Date().toISOString()});
        } catch (error) { failure = error; tx.abort(); }
      };
      try { await done; } catch (error) { throw failure || error; }
      return value;
    }

    async function deleteMeta(key) {
      const db = await openDb();
      const tx = db.transaction(STORE_META, "readwrite");
      tx.objectStore(STORE_META).delete(String(key));
      await transactionDone(tx);
    }

    async function getSnapshot(userId) {
      if (!userId) return null;
      const db = await openDb();
      const tx = db.transaction(STORE_SNAPSHOTS, "readonly");
      const record = await requestPromise(tx.objectStore(STORE_SNAPSHOTS).get(String(userId)));
      if (!record || String(record.userId) !== String(userId)) return null;
      return record;
    }

    async function saveSnapshot(userId, snapshot) {
      if (!userId) throw new Error("saveSnapshot requires userId");
      const db = await openDb();
      const tx = db.transaction(STORE_SNAPSHOTS, "readwrite");
      tx.objectStore(STORE_SNAPSHOTS).put({
        userId: String(userId),
        booths: clone(Array.isArray(snapshot && snapshot.booths) ? snapshot.booths : []),
        savedAt: (snapshot && snapshot.savedAt) || new Date().toISOString(),
        updatedAt: new Date().toISOString(),
      });
      await transactionDone(tx);
    }

    async function listPending(userId) {
      if (!userId) return [];
      const db = await openDb();
      const tx = db.transaction(STORE_PENDING, "readonly");
      const rows = await requestPromise(tx.objectStore(STORE_PENDING).getAll());
      return (rows || [])
        .filter((row) => row && String(row.userId) === String(userId))
        .sort((a, b) => Number(a.seq || 0) - Number(b.seq || 0));
    }

    async function appendPending(userId, op) {
      if (!userId) throw new Error("appendPending requires userId");
      if (!op || !op.boothId) throw new Error("appendPending requires boothId");
      const record = {
        userId: String(userId),
        boothId: String(op.boothId),
        patch: sanitizePatch(op.patch),
        createdAt: (op && op.createdAt) || new Date().toISOString(),
      };
      const db = await openDb();
      const tx = db.transaction(STORE_PENDING, "readwrite");
      const key = await requestPromise(tx.objectStore(STORE_PENDING).add(record));
      await transactionDone(tx);
      return { ...record, seq: key };
    }

    async function removePending(userId, seq) {
      if (!userId || seq === undefined || seq === null) return false;
      const db = await openDb();
      const tx = db.transaction(STORE_PENDING, "readwrite");
      const store = tx.objectStore(STORE_PENDING);
      let removed = false;
      const req = store.get(seq);
      req.onsuccess = () => {
        const record = req.result;
        if (record && String(record.userId) === String(userId)) {
          store.delete(seq);
          removed = true;
        }
      };
      await transactionDone(tx);
      return removed;
    }

    async function recordFailure(userId, failure) {
      if (!userId) throw new Error("recordFailure requires userId");
      if (!failure || !failure.boothId) throw new Error("recordFailure requires boothId");
      const record = {
        userId: String(userId),
        boothId: String(failure.boothId),
        patch: sanitizePatch(failure.patch),
        status: Number(failure.status) || 0,
        code: String(failure.code || ""),
        error: String(failure.error || ""),
        reason: String(failure.reason || "请求被拒绝"),
        failedAt: failure.failedAt || new Date().toISOString(),
      };
      const db = await openDb();
      const tx = db.transaction(STORE_FAILURES, "readwrite");
      const key = await requestPromise(tx.objectStore(STORE_FAILURES).add(record));
      await transactionDone(tx);
      return { ...record, seq: key };
    }

    async function listFailures(userId) {
      if (!userId) return [];
      const db = await openDb();
      const tx = db.transaction(STORE_FAILURES, "readonly");
      const rows = await requestPromise(tx.objectStore(STORE_FAILURES).getAll());
      return (rows || [])
        .filter((row) => row && String(row.userId) === String(userId))
        .sort((a, b) => Number(a.seq || 0) - Number(b.seq || 0));
    }

    async function clearFailures(userId) {
      if (!userId) return 0;
      const db = await openDb();
      const tx = db.transaction(STORE_FAILURES, "readwrite");
      const failureStore = tx.objectStore(STORE_FAILURES);
      let removed = 0;
      const allReq = failureStore.getAll();
      allReq.onsuccess = () => {
        for (const row of allReq.result || []) {
          if (row && String(row.userId) === String(userId)) {
            failureStore.delete(row.seq);
            removed += 1;
          }
        }
      };
      await transactionDone(tx);
      return removed;
    }

    async function clearUser(userId) {
      if (!userId) return 0;
      const db = await openDb();
      const tx = db.transaction([STORE_SNAPSHOTS, STORE_PENDING, STORE_FAILURES, STORE_META], "readwrite");
      let removed = 0;
      tx.objectStore(STORE_SNAPSHOTS).delete(String(userId));
      const pendingStore = tx.objectStore(STORE_PENDING);
      const allReq = pendingStore.getAll();
      allReq.onsuccess = () => {
        for (const row of allReq.result || []) {
          if (row && String(row.userId) === String(userId)) {
            pendingStore.delete(row.seq);
            removed += 1;
          }
        }
      };
      const failureStore = tx.objectStore(STORE_FAILURES);
      const failuresReq = failureStore.getAll();
      failuresReq.onsuccess = () => {
        for (const row of failuresReq.result || []) {
          if (row && String(row.userId) === String(userId)) {
            failureStore.delete(row.seq);
            removed += 1;
          }
        }
      };
      const metaStore = tx.objectStore(STORE_META);
      metaStore.delete("auth_user");
      metaStore.delete("auth_me");
      await transactionDone(tx);
      return removed;
    }

    async function close() {
      if (!dbPromise) return;
      try {
        const db = await dbPromise;
        db.close();
      } catch (_) {}
      dbPromise = null;
    }

    return {
      mode: "indexeddb",
      dbName,
      open: openDb,
      getMeta,
      setMeta,
      updateMeta,
      deleteMeta,
      getSnapshot,
      saveSnapshot,
      listPending,
      appendPending,
      removePending,
      recordFailure,
      listFailures,
      clearFailures,
      clearUser,
      close,
    };
  }

  function createMemoryStore() {
    const meta = new Map();
    const snapshots = new Map();
    let pending = [];
    let failures = [];
    let seq = 0;
    let failureSeq = 0;

    return {
      mode: "memory",
      async open() { return this; },
      async getMeta(key) { return meta.has(String(key)) ? clone(meta.get(String(key))) : null; },
      async setMeta(key, value) { meta.set(String(key), clone(value)); },
      async updateMeta(key, reduce) {
        const value = reduce(meta.has(String(key)) ? clone(meta.get(String(key))) : null);
        meta.set(String(key), clone(value));
        return value;
      },
      async deleteMeta(key) { meta.delete(String(key)); },
      async getSnapshot(userId) { return userId && snapshots.has(String(userId)) ? clone(snapshots.get(String(userId))) : null; },
      async saveSnapshot(userId, snapshot) {
        if (!userId) throw new Error("saveSnapshot requires userId");
        snapshots.set(String(userId), {
          userId: String(userId),
          booths: clone(Array.isArray(snapshot && snapshot.booths) ? snapshot.booths : []),
          savedAt: (snapshot && snapshot.savedAt) || new Date().toISOString(),
          updatedAt: new Date().toISOString(),
        });
      },
      async listPending(userId) {
        return pending
          .filter((row) => row && String(row.userId) === String(userId))
          .map(clone)
          .sort((a, b) => Number(a.seq || 0) - Number(b.seq || 0));
      },
      async appendPending(userId, op) {
        if (!userId) throw new Error("appendPending requires userId");
        if (!op || !op.boothId) throw new Error("appendPending requires boothId");
        const record = {
          seq: ++seq,
          userId: String(userId),
          boothId: String(op.boothId),
          patch: sanitizePatch(op.patch),
          createdAt: (op && op.createdAt) || new Date().toISOString(),
        };
        pending.push(record);
        return clone(record);
      },
      async removePending(userId, seqValue) {
        const before = pending.length;
        pending = pending.filter((row) => !(String(row.userId) === String(userId) && row.seq === seqValue));
        return pending.length !== before;
      },
      async recordFailure(userId, failure) {
        if (!userId) throw new Error("recordFailure requires userId");
        if (!failure || !failure.boothId) throw new Error("recordFailure requires boothId");
        const record = {
          seq: ++failureSeq,
          userId: String(userId),
          boothId: String(failure.boothId),
          patch: sanitizePatch(failure.patch),
          status: Number(failure.status) || 0,
          code: String(failure.code || ""),
          error: String(failure.error || ""),
          reason: String(failure.reason || "请求被拒绝"),
          failedAt: failure.failedAt || new Date().toISOString(),
        };
        failures.push(record);
        return clone(record);
      },
      async listFailures(userId) {
        return failures
          .filter((row) => row && String(row.userId) === String(userId))
          .map(clone)
          .sort((a, b) => Number(a.seq || 0) - Number(b.seq || 0));
      },
      async clearFailures(userId) {
        const before = failures.length;
        failures = failures.filter((row) => String(row.userId) !== String(userId));
        return before - failures.length;
      },
      async clearUser(userId) {
        snapshots.delete(String(userId));
        const before = pending.length + failures.length;
        pending = pending.filter((row) => String(row.userId) !== String(userId));
        failures = failures.filter((row) => String(row.userId) !== String(userId));
        meta.delete("auth_user");
        meta.delete("auth_me");
        return before - pending.length - failures.length;
      },
      async close() {},
    };
  }

  function getStore() {
    if (!root.__ComiketStoreSingleton) {
      root.__ComiketStoreSingleton = root && root.indexedDB
        ? createIDBStore({ factory: root.indexedDB })
        : createMemoryStore();
    }
    return root.__ComiketStoreSingleton;
  }

  const api = {
    DB_NAME,
    DB_VERSION,
    STORE_FAILURES,
    sanitizePatch,
    applyPatchToBooths,
    applyPendingOps,
    createIDBStore,
    createMemoryStore,
    getStore,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.ComiketIDBStore = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
