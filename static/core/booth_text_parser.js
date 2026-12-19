/**
 * Local booth text recognition, isomorphic with `backend/booth_text_parser.py`.
 * Zero DOM dependency, zero regex lookbehind assertions (legacy Safari compatible).
 *
 * Exposes `window.ComiketBoothTextParser` in browsers and `module.exports` in Node.js.
 */
(function (root) {
  "use strict";

  const coords = (root && root.ComiketCoords) || (typeof require === "function" ? require("./coords.js") : null);
  if (!coords) {
    throw new Error("ComiketBoothTextParser requires ComiketCoords");
  }

  const BOOTH_RE = /西\s*[34]\s*(?:企業(?:ブ-ス)?)?\s*No\.?\s*\d+(?![a-z0-9_]|\.\d)|(?:[東西南]\s*\d*\s*-?\s*)?[ア-ンあ-んA-Z]\s*-?\s*\d+(?:\s*(?:a\s*b|a|b))?(?![a-z0-9_]|\.\d)/gi;
  const URL_RE = /https?:\/\/[^\s<>"'。、，！？「」【】()]+/gi;
  const CATALOG_URL_RE = /https?:\/\/(?:classic-webcatalog\.)?circle\.ms\/[^\s<>"'。、，！？「」【】()]+/i;
  const CATALOG_LABELS = new Set(["登録状況", "お気に入り登録", "頒布物"]);
  function isCatalogPageItem(line) {
    return CATALOG_LABELS.has(line) || line.startsWith("NEW") || line.startsWith("頒布物") || line.startsWith("*");
  }
  const X_LINK_RE = /^https?:\/\/(?:www\.)?(?:x|twitter)\.com\/([a-z0-9_]{1,15})(\/status\/\d+)?\/?(?:[?#].*)?$/i;
  const HANDLE_RE = /(?:^|[^a-z0-9_@.])@([a-z0-9_]{1,15})(?![a-z0-9_])/i;
  const EVENT_RE = /C\d{3}|冬コミ|夏コミ|コミケ|[123一二三]日目|DAY\s*[123]|[東西]\s*[1-7]/i;
  const EVENT_FULL_RE = /^(?:C\d{3}|冬コミ|夏コミ|コミケ|[123一二三]日目|DAY\s*[123]|[東西]\s*[1-7])$/i;
  const RESERVED_X_PATHS = new Set(["home", "search", "explore", "i", "settings", "messages", "notifications"]);
  const WEEKDAYS = "日月火水木金土";

  function _day(line, days) {
    const dayList = Array.isArray(days) ? days : [];
    const explicit = line.match(/(?:^|[^0-9])([123一二三])日目|(?:^|[^a-z0-9])DAY\s*([1-3])(?!\d)/i);
    if (explicit) {
      const value = explicit[1] || explicit[2];
      const idx = "一二三".indexOf(value);
      const number = idx >= 0 ? idx + 1 : parseInt(value, 10);
      return dayList.some((item) => Number(item.day) === number) ? number : null;
    }
    for (const item of dayList) {
      if (!item || !item.date) continue;
      const parts = String(item.date).split("-").map(Number);
      if (parts.length !== 3 || parts.some((n) => !Number.isFinite(n))) continue;
      const dt = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
      const month = parts[1];
      const dayOfMonth = parts[2];
      const weekday = WEEKDAYS[dt.getUTCDay()];
      const re = new RegExp(`(?:^|\\D)0?${month}[/月]0?${dayOfMonth}(?!\\d)|${weekday}曜日|\\(${weekday}\\)`);
      if (re.test(line)) {
        return Number(item.day);
      }
    }
    return null;
  }

  function _booth(line, config, forSelector) {
    let clean = line.replace(/[【】「」『』\[\]()]/g, " ");
    clean = clean.replace(/[東西]\s*地区/g, " ");
    clean = clean.replace(/(\d)\s*(?:ホ-ル|館)/g, "$1 ");
    clean = clean.trim().replace(/\s+/g, " ");

    const cells = coords.cellsForConfig(config);

    const mapIds = config && config.maps
      ? (Array.isArray(config.maps) ? config.maps : Object.keys(config.maps))
      : ["e123", "e7", "w12"];

    let best = [-1, null, null, null];
    BOOTH_RE.lastIndex = 0;
    let match;
    while ((match = BOOTH_RE.exec(clean)) !== null) {
      const raw = match[0].trim();
      const draft = coords.splitBooth(raw);
      const { hall, block, number, seat } = draft;
      const explicit = hall.length > 1;
      if (!coords.validBoothNumber(number, !block) && !(forSelector && explicit)) continue;
      if (!hall) {
        if (match.index > 0 && /[A-Za-z0-9_@ァ-ンぁ-ん]/.test(clean[match.index - 1])) {
          continue;
        }
        const isAscii = /^[\x00-\x7F]+$/.test(block);
        if (isAscii && !seat && (!raw.includes("-") || raw.toUpperCase() === "R-18")) {
          continue;
        }
      }

      const score = 2 * (explicit ? 1 : 0) + (seat ? 1 : 0);
      if (score <= best[0]) {
        continue;
      }

      if (explicit) {
        const group = config.booth_halls?.find(entry => entry.halls.includes(hall));
        best = [score, coords.formatBooth(draft), hall, group?.map_id || null];
        continue;
      }
      const matches = mapIds.map(mapId => cells[`${mapId}:${block}:${Number(number)}`])
        .filter(cell => cell?.hall?.startsWith(hall));
      if (matches.length > 1) {
        best = [score, null, null, null];
      } else if (matches.length === 1) {
        const [cell] = matches;
        best = [score, coords.formatBooth({ ...draft, hall: cell.hall }), cell.hall, cell.map_id];
      }
    }
    return best;
  }

  function _names(line) {
    const circle = line.match(/サークル[名：:\s]*[「『【]([^」』】]{1,60})[」』】]/)
      || line.match(/サークル名\s*[:：]\s*([^\s、。@＠]{1,60})/)
      || line.match(/[「『]([^」』]{1,60})[」』]\s*(?:は|で|の)?(?:参加|当選|配置|スペース|お品書き)/);
    const artist = line.match(/^(?:画师|画師|作者|作家|ペンネーム)\s*[:：]\s*([^@＠]+)/);
    let name = artist ? artist[1].trim() : null;

    if (!name && !circle && !/[。、！!「」]|曜日|お品書き|配置|https?:\/\//i.test(line)) {
      const halfLine = coords.toHalfWidth(line);
      const marker = halfLine.match(EVENT_RE) || halfLine.match(HANDLE_RE);
      if (marker) {
        const head = line.slice(0, marker.index).replace(/[ 　@＠✦★☆｜|/／＿_（(【[#＃]+$/, "");
        if (head && !/[/月]\d|日目|参加|告知|コミケ|地区|ホール|^[^\w\u3040-\u30ff\u3400-\u9fff]+$/.test(head)) {
          name = head;
        }
      }
    }
    return [circle ? circle[1].trim() : null, name];
  }

  function catalogBlocks(text) {
    const lines = String(text || "").split(/\r\n?|\n/).map(line => line.trim());
    const blocks = [], current = [];
    let sawConfig = false;
    const flush = () => {
      if (current.some(line => line.includes("配置情報"))) blocks.push(current.splice(0));
    };
    for (const line of lines) {
      if (!line) { if (current.length && sawConfig) { flush(); sawConfig = false; } continue; }
      if (CATALOG_LABELS.has(line) || line.startsWith("*")) continue;
      if (current.length && line.includes("サークルの詳細へ") && current.some(item => item.includes("配置情報"))) {
        const previousName = current.pop();
        flush();
        current.push(previousName);
        sawConfig = false;
      }
      current.push(line);
      if (line.includes("配置情報")) sawConfig = true;
      if (sawConfig && CATALOG_URL_RE.test(line)) { flush(); sawConfig = false; }
    }
    flush();
    return blocks;
  }

  function parseCatalogBlock(lines, cfg, forSelector) {
    const result = { day: null, hall: null, map_id: null, booth: null, circle: null, artist: null, handle: null, links: [], sources: {}, warnings: [] };
    const nonempty = lines.filter(Boolean);
    if (!nonempty.length) return result;
    result.circle = nonempty[0]; result.sources.circle = 1;
    const detail = nonempty.findIndex(line => line.includes("サークルの詳細へ"));
    if (detail >= 0) {
      for (let i = detail + 1; i < nonempty.length; i++) {
        const match = nonempty[i].match(CATALOG_URL_RE);
        if (match) { result.links = [match[0]]; result.sources.links = i + 1; break; }
      }
    }
    for (let i = 0; i < nonempty.length; i++) {
      if (nonempty[i].includes("配置情報")) {
        for (let j = i + 1; j < nonempty.length; j++) {
          const candidate = coords.normalizeBoothText(nonempty[j]);
          if (isCatalogPageItem(candidate)) continue;
          const parsedDay = _day(candidate, cfg.days || []);
          const [score, booth, hall, mapId] = _booth(candidate, cfg, forSelector);
          result.day = parsedDay; result.booth = booth; result.hall = hall; result.map_id = mapId;
          if (parsedDay) result.sources.day = j + 1;
          if (booth) { result.sources.booth = j + 1; result.sources.hall = j + 1; result.sources.map_id = j + 1; }
          else result.warnings = ["请确认展馆或展位"];
          break;
        }
      }
      if (nonempty[i].includes("執筆者名")) {
        for (let j = i + 1; j < nonempty.length; j++) {
          if (isCatalogPageItem(nonempty[j])) break;
          result.artist = nonempty[j]; result.sources.artist = j + 1; break;
        }
      }
    }
    if (!result.day && !result.booth) result.warnings = ["请确认日期和展位"];
    return result;
  }

  function parseBoothTextMany(text, config, { forSelector = false } = {}) {
    const cfg = config || (root && root.__COMIKET_CONFIG__) || null;
    if (!cfg) throw new Error("parseBoothText requires event config");
    const blocks = catalogBlocks(text);
    return blocks.length ? blocks.map(block => parseCatalogBlock(block, cfg, forSelector)) : [parseBoothText(text, cfg, { forSelector })];
  }

  function parseBoothText(text, config, { forSelector = false } = {}) {
    const cfg = config || (root && root.__COMIKET_CONFIG__) || null;
    if (!cfg) {
      throw new Error("parseBoothText requires event config");
    }
    const catalog = catalogBlocks(text);
    if (catalog.length) return parseCatalogBlock(catalog[0], cfg, forSelector);
    const result = {
      day: null,
      hall: null,
      map_id: null,
      booth: null,
      circle: null,
      artist: null,
      handle: null,
      links: [],
      sources: {},
      warnings: [],
    };
    const scores = {};
    const lines = String(text || "").split(/\r\n?|\n/);

    for (let i = 0; i < lines.length; i++) {
      const lineNo = i + 1;
      const original = lines[i].trim();
      let line = coords.normalizeBoothText(original);
      if (!line) continue;

      URL_RE.lastIndex = 0;
      let urlMatch;
      while ((urlMatch = URL_RE.exec(line)) !== null) {
        const link = urlMatch[0].match(X_LINK_RE);
        if (!link || RESERVED_X_PATHS.has(link[1].toLowerCase())) continue;
        const canonical = `https://x.com/${link[1]}${link[2] || ""}`;
        if (!result.links.includes(canonical)) {
          result.links.push(canonical);
          if (result.sources.links === undefined) {
            result.sources.links = lineNo;
          }
        }
      }

      line = line.replace(URL_RE, " ");
      const handleMatch = line.match(HANDLE_RE);
      const [score, booth, hall, mapId] = _booth(line, cfg, forSelector);
      const [circle, artist] = _names(original);

      const fields = {
        day: _day(line, cfg.days || []),
        circle,
        artist,
        handle: (handleMatch && !EVENT_FULL_RE.test(handleMatch[1])) ? `@${handleMatch[1]}` : null,
      };

      for (const [field, value] of Object.entries(fields)) {
        const prevScore = scores[field] !== undefined ? scores[field] : -2;
        if (value !== null && value !== undefined && value !== "" && score > prevScore) {
          result[field] = value;
          result.sources[field] = lineNo;
          scores[field] = score;
        }
      }

      const prevBoothScore = scores.booth !== undefined ? scores.booth : -1;
      if (score > prevBoothScore) {
        scores.booth = score;
        result.booth = booth;
        result.hall = hall;
        result.map_id = mapId;
        result.warnings = booth ? [] : ["请确认展馆"];
        if (booth) {
          result.sources.booth = lineNo;
          result.sources.hall = lineNo;
          result.sources.map_id = lineNo;
        } else {
          delete result.sources.booth;
          delete result.sources.hall;
          delete result.sources.map_id;
        }
      }
    }

    if (result.links.length > 0 && !result.handle) {
      result.handle = "@" + result.links[0].split("/")[3];
      result.sources.handle = result.sources.links;
    }

    return result;
  }

  const api = { parseBoothText, parseBoothTextMany };
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.ComiketBoothTextParser = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
