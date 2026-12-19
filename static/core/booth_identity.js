(function (root) {
  "use strict";

  const selector = root.ComiketBoothSelector || require("./booth_selector.js");

  function eventCode(value) {
    return String(value || "").trim().toUpperCase();
  }

  function validDay(value, config) {
    const day = String(value ?? "").trim();
    return /^[1-9]\d*$/.test(day) && config.days?.some(entry => String(entry.day) === day);
  }

  function address(value, catalog, hall = "") {
    const parts = selector.splitBooth(value, hall);
    const checked = selector.validate(parts, catalog);
    const corporate = catalog.halls.get(parts.hall)?.keyboard === "corporate";
    if (corporate && (parts.block || parts.seat)) {
      return { code: "", errors: { number: "企业摊请填写企业编号" } };
    }
    return { ...checked, ...parts, number: Number(parts.number), corporate };
  }

  function identity(row) {
    const clean = value => String(value || "").normalize("NFKC").trim().toLowerCase();
    const name = value => {
      const text = clean(value);
      return /^\(?未(?:填(?:写)?(?:画师|社团)?|命名)\)?$/.test(text) ? "" : text;
    };
    return [clean(row.handle).replace(/^'?@/, ""), name(row.artist), name(row.circle)];
  }

  function overlaps(target, candidate) {
    if (!candidate.code || target.hall !== candidate.hall || target.block !== candidate.block ||
        target.number !== candidate.number) return false;
    return !target.seat || !candidate.seat || target.seat === candidate.seat ||
      target.seat === "ab" || candidate.seat === "ab";
  }

  function match(booths, draft, config, editId = null, catalog = null) {
    const result = { exact: null, conflicts: [], related: [] };
    const event = eventCode(config?.event_code);
    if (!event || eventCode(draft.event_code) !== event) return result;
    catalog ||= selector.createCatalog(config);
    const target = address(draft.booth, catalog);
    const located = target.code && validDay(draft.day, config) && draft.map_id !== "pending";
    const fields = identity(draft);
    for (const row of booths) {
      if (eventCode(row.event_code) !== event || (editId && row.id === editId)) continue;
      const other = identity(row);
      if (located && validDay(row.day, config) && Number(row.day) === Number(draft.day) && row.map_id !== "pending") {
        const candidate = address(row.booth, catalog, row.hall);
        if (overlaps(target, candidate)) {
          const contradictory = fields.some((field, index) => field && other[index] && field !== other[index]);
          if (!editId && !contradictory && (target.corporate || (target.seat && target.seat === candidate.seat))) {
            result.exact = row;
          }
          result.conflicts.push(row);
          continue;
        }
      }
      if (fields.some((field, index) => field && field === other[index])) result.related.push(row);
    }
    if (result.conflicts.length !== 1) result.exact = null;
    if (result.exact) result.conflicts = [];
    return result;
  }

  const api = { match, eventCode, validDay, address };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.ComiketBoothIdentity = api;
})(typeof window !== "undefined" ? window : globalThis);
