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

  const BOOTH_RE = /西\s*[34]\s*No\.?\s*\d+|(?:(東\s*[1237]?|西\s*[12]?)\s*-?\s*)?([ア-ンあ-んA-Z])\s*-?\s*(\d+)(?:\s*(ab|a|b)(?![a-z]))?/gi;
  const URL_RE = /https?:\/\/[^\s<>"'。、，！？「」【】()]+/gi;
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
    clean = clean.replace(/([1-7])\s*(?:ホ-ル|館)/g, "$1 ");
    clean = clean.trim().replace(/\s+/g, " ");

    const cells = (config && config.booth_cells && typeof config.booth_cells === "object")
      ? config.booth_cells
      : coords.loadBoothCells((config && config.event_code) || "C109");

    const mapIds = config && config.maps
      ? (Array.isArray(config.maps) ? config.maps : Object.keys(config.maps))
      : ["e123", "e7", "w12"];

    let best = [-1, null, null, null];
    BOOTH_RE.lastIndex = 0;
    let match;
    while ((match = BOOTH_RE.exec(clean)) !== null) {
      let hall = match[1] || "";
      const block = match[2];
      const number = match[3];
      const half = match[4] || "";
      let raw = match[0].trim();

      if (!block) {
        if (!forSelector && !/No\.?\s*\d{3,4}$/i.test(raw)) continue;
        if (best[0] < 2) {
          best = [2, raw, raw.replace(/\s/g, "").slice(0, 2), "w3"];
        }
        continue;
      }

      hall = hall.trim();
      if (!hall) {
        if (match.index > 0 && /[A-Za-z0-9_@ァ-ンぁ-ん]/.test(clean[match.index - 1])) {
          continue;
        }
        const isAscii = /^[\x00-\x7F]+$/.test(block);
        if (isAscii && !half && (!raw.includes("-") || raw.toUpperCase() === "R-18")) {
          continue;
        }
      }

      const explicit = hall.length > 1;
      if (number.length > 2 && !(forSelector && explicit)) continue;
      const score = 2 * (explicit ? 1 : 0) + (half ? 1 : 0);
      if (score <= best[0]) {
        continue;
      }

      if (!explicit) {
        const key = `:${block.toUpperCase()}:${parseInt(number, 10)}`;
        const matches = [];
        for (const mapId of mapIds) {
          const cell = cells[mapId + key];
          if (cell && String(cell.hall || "").startsWith(hall)) {
            matches.push(cell);
          }
        }
        if (matches.length > 1) {
          best = [score, null, null, null];
          continue;
        }
        if (matches.length === 0) {
          continue;
        }
        raw = `${matches[0].hall} ${block}-${number}${half}`;
      }

      if (forSelector && explicit) {
        const writtenHall = hall.replace(/\s/g, "");
        const group = config.booth_halls?.find(entry => entry.halls.includes(writtenHall));
        best = [score, raw, writtenHall, group?.map_id || null];
        continue;
      }
      const resolved = coords.resolveBoothCoords(raw, config);
      if (resolved) {
        best = [score, resolved.booth, resolved.hall, resolved.map_id];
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

  function parseBoothText(text, config, { forSelector = false } = {}) {
    const cfg = config || (root && root.__COMIKET_CONFIG__) || null;
    if (!cfg) {
      throw new Error("parseBoothText requires event config");
    }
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
      let line = coords.toHalfWidth(original);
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

  const api = { parseBoothText };
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.ComiketBoothTextParser = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
