/**
 * Isomorphic Tokyo Big Sight Comiket booth-code -> exact map coordinate resolver.
 * Exact numerical parity with `backend/coords.py` (including M8 official PDF booth-cell lookup
 * and `exact: false` fallback estimation) for offline Android & Web use.
 *
 * Exposes `window.ComiketCoords` in browsers and `module.exports` in Node.js.
 */
(function (root) {
  "use strict";

  const DEFAULT_SHUTTER_RANGES = {
    e123: [[4, 7], [16, 19], [30, 32], [47, 49], [64, 66], [77, 80]],
    e7: [[19, 48]],
    w12: [[19, 21], [34, 36], [43, 45], [52, 54]],
  };

  const _cellsCache = {};
  let _customCells = null;
  let _customCellsEvent = null;

  function setBoothCells(cellsObj, eventCode) {
    if (cellsObj && typeof cellsObj === "object") {
      const sourceEvent = cellsObj.event_code || cellsObj.event;
      if (eventCode && sourceEvent && String(sourceEvent).trim().toUpperCase() !== String(eventCode).trim().toUpperCase()) return;
      _customCells = cellsObj.cells && typeof cellsObj.cells === "object" ? cellsObj.cells : cellsObj;
      const inferred = eventCode || sourceEvent;
      _customCellsEvent = inferred ? String(inferred).trim().toUpperCase() : null;
    } else {
      _customCells = null;
      _customCellsEvent = null;
    }
  }

  function loadBoothCells(eventCode) {
    const code = String(eventCode || "C109").trim().toUpperCase();
    if (_customCells) {
      if (!_customCellsEvent || _customCellsEvent === code) return _customCells;
      return {};
    }
    if (root && root.__COMIKET_BOOTH_CELLS__) {
      const g = root.__COMIKET_BOOTH_CELLS__;
      const gEvent = g.event_code || g.event ? String(g.event_code || g.event).trim().toUpperCase() : null;
      if (!gEvent || gEvent === code) {
        return g.cells && typeof g.cells === "object" ? g.cells : g;
      }
      return {};
    }
    if (Object.prototype.hasOwnProperty.call(_cellsCache, code)) return _cellsCache[code];

    // In Node.js environment, load data/booth_cells_<EVENT>.json strictly matching `eventCode` (no C109 silent fallback)
    if (typeof require === "function" && typeof __dirname === "string") {
      try {
        const fs = require("fs");
        const path = require("path");
        const dataDir = path.resolve(__dirname, "..", "..", "data");
        const filePath = path.join(dataDir, `booth_cells_${code}.json`);
        if (fs.existsSync(filePath)) {
          const parsed = JSON.parse(fs.readFileSync(filePath, "utf8"));
          const cells = parsed && typeof parsed.cells === "object" ? parsed.cells : {};
          _cellsCache[code] = cells;
          return cells;
        }
        _cellsCache[code] = {};
      } catch (_) {}
    }
    return {};
  }

  function cellsForConfig(config) {
    const supplied = config.booth_cells;
    if (!supplied || typeof supplied !== "object") return loadBoothCells(config.event_code);
    const source = supplied.event_code || supplied.event;
    if (source && String(source).trim().toUpperCase() !== String(config.event_code || "C109").trim().toUpperCase()) return {};
    return supplied.cells || supplied;
  }

  function pyRound(val, ndigits = 0) {
    if (!Number.isFinite(val)) return val;
    const factor = ndigits === 0 ? 1 : Math.pow(10, ndigits);
    const scaled = val * factor;
    const floorVal = Math.floor(scaled);
    const diff = scaled - floorVal;
    let rounded;
    // ndigits=0 时 CPython 用精确的二进制值判断平局，不能放宽容差；
    // 仅 ndigits>0 的定点舍入需要贴近十进制平局（如 15.95）。
    const tie = ndigits === 0 ? diff === 0.5 : Math.abs(diff - 0.5) < 1e-12;
    if (tie) {
      // Match CPython's exact-decimal IEEE-754 rounding (e.g. 15.95 is 15.949999999999999289... -> 15.9)
      if (ndigits > 0) {
        const sign = val < 0 ? -1 : 1;
        const absStr = Math.abs(val).toFixed(ndigits + 18);
        const dot = absStr.indexOf(".");
        const frac = dot >= 0 ? absStr.slice(dot + 1) : "";
        const tail = frac.slice(ndigits); // exact digits after ndigits
        const half = "5" + "0".repeat(Math.max(0, tail.length - 1));
        const baseInt = Math.floor(Math.abs(val) * factor + 1e-9);
        if (tail < half) {
          rounded = sign * baseInt;
        } else if (tail > half) {
          rounded = sign * (baseInt + 1);
        } else {
          rounded = sign * (baseInt % 2 === 0 ? baseInt : baseInt + 1);
        }
      } else {
        rounded = floorVal % 2 === 0 ? floorVal : floorVal + 1;
      }
    } else {
      rounded = Math.round(scaled);
    }
    return ndigits === 0 ? rounded : rounded / factor;
  }

  function toHalfWidth(text) {
    if (!text) return "";
    let out = "";
    for (let i = 0; i < text.length; i++) {
      const ch = text[i];
      const code = ch.charCodeAt(0);
      if (code >= 0xff01 && code <= 0xff5e) {
        out += String.fromCharCode(code - 0xfee0);
      } else if (ch === "\u3000") {
        out += " ";
      } else if ("−ー―‐–—".includes(ch)) {
        out += "-";
      } else {
        out += ch;
      }
    }
    return out;
  }

  function normalizeBoothText(value) {
    return toHalfWidth(String(value ?? "").replace(/[ｦ-ﾟ]+/g, kana => kana.normalize("NFKC")));
  }

  function splitBooth(value, fallbackHall = "") {
    const text = normalizeBoothText(value).replace(/\s+/g, "")
      .replace(/^([東西南]\d+)(?:ホ-ル|館)/, "$1")
      .replace(/^([東西南]\d+)?[【「『\[(](.+)[】」』\])]$/, "$1$2");
    const fallback = toHalfWidth(String(fallbackHall || "")).replace(/\s+/g, "");
    const corporate = text.match(/^(西[34])?(?:企業(?:ブ-ス)?)?No\.?(\d+)$/i);
    if (corporate) return { hall: corporate[1] || fallback, block: "", number: corporate[2], seat: "" };
    const match = text.match(/^(?:([東西南]\d*)-?)?([ア-ンあ-んA-Z])-?(\d+)(ab|a|b)?$/i);
    if (!match || /^西[34]$/.test(match[1] || fallback)) return { hall: "", block: "", number: "", seat: "" };
    return { hall: match[1] || fallback, block: (match[1] || fallback).startsWith("南") ? match[2].toLowerCase() : match[2].toUpperCase(), number: match[3], seat: (match[4] || "").toLowerCase() };
  }

  function validBoothNumber(number, corporate = false) {
    return corporate ? /^(?!0+$)\d{3,4}$/.test(number) : /^0*[1-9]\d?$/.test(number);
  }

  function formatBooth({ hall, block, number, seat = "" }) {
    if (!block) return `${hall} No.${number}`;
    return `${hall} ${block}-${number.replace(/^0+/, "").padStart(2, "0")}${seat}`;
  }

  function _nearest(val, candidates) {
    let best = candidates[0];
    let bestDiff = Math.abs(best - val);
    for (let i = 1; i < candidates.length; i++) {
      const d = Math.abs(candidates[i] - val);
      if (d < bestDiff) {
        bestDiff = d;
        best = candidates[i];
      }
    }
    return best;
  }

  function _inRanges(num, ranges) {
    for (const pair of ranges || []) {
      if (Array.isArray(pair) && pair.length === 2 && pair[0] <= num && num <= pair[1]) {
        return true;
      }
    }
    return false;
  }

  function pad2(n) {
    return n < 10 ? `0${n}` : `${n}`;
  }

  function _resolveFromCell(cell, ab) {
    const pt = ab === "a" ? cell.a : (ab === "b" ? cell.b : cell.ab);
    const hall = String(cell.hall);
    const blk = String(cell.block);
    const num = Number(cell.number);
    const formatted = `${hall} ${blk}-${pad2(num)}${ab}`;
    const tier = String(cell.tier || "island");
    const facing = String(cell.facing_aisle || "");
    const aisleXy = cell.aisle_xy || pt;
    const ax = Number(aisleXy[0]);
    const ay = (facing === "left" || facing === "right") ? Number(pt[1]) : Number(aisleXy[1]);

    return {
      hall,
      map_id: String(cell.map_id),
      booth: formatted,
      is_wall: tier === "shutter" || tier === "wall",
      booth_tier: tier,
      is_double_space: ab === "ab",
      x: pyRound(Number(pt[0]), 2),
      y: pyRound(Number(pt[1]), 2),
      ax: pyRound(ax, 2),
      ay: pyRound(ay, 2),
      dir: String(cell.dir || ""),
      facing_aisle: facing,
      cell_bbox: [
        pyRound(Number(cell.x0), 3),
        pyRound(Number(cell.y0), 3),
        pyRound(Number(cell.x1), 3),
        pyRound(Number(cell.y1), 3),
      ],
      exact: true,
      note: `${hall} 官方PDF精确定位`,
    };
  }

  function legacyEstimateBoothCoords(rawBooth, cfg) {
    const { hall: written, block: blk, number, seat: ab } = splitBooth(rawBooth);
    if (!validBoothNumber(number, !blk)) return null;

    const grids = cfg.corridor_grids;
    const shutterCfg = cfg.shutter_ranges || DEFAULT_SHUTTER_RANGES;

    // Corporate West 3/4
    if (!blk && /^西[34]$/.test(written)) {
      return {
        hall: written,
        map_id: "w3",
        booth: String(rawBooth || "").trim(),
        is_wall: false,
        booth_tier: "corporate",
        is_double_space: false,
        x: 50.0,
        y: 50.0,
        ax: 50.0,
        ay: 50.0,
        exact: true,
        note: "西3・4 企业摊（全体总览定位）",
      };
    }

    // East 7
    const rawNum = Number(number);
    if (written === "東7" && /[A-Z]/.test(blk)) {
      const num = Math.max(1, Math.min(48, rawNum));
      const formatted = `東7 ${blk}-${pad2(rawNum)}${ab}`;
      const isWall = blk === "A";
      const isDouble = ab === "ab";
      let boothTier;
      if (isWall) {
        boothTier = _inRanges(num, shutterCfg.e7 || DEFAULT_SHUTTER_RANGES.e7) ? "shutter" : "wall";
      } else if (num === 1 || num === 24 || num === 25 || num === 48) {
        boothTier = "corner";
      } else {
        boothTier = "island";
      }
      let x = 28.0, y = 40.0, ax = 28.3, ay = 40.0;
      const g = grids.e7;

      if (blk === "A") {
        if (num >= 19 && num <= 34) {
          x = 38.6 - ((num - 19) / 15.0) * 28.8;
          y = 13.6;
          ax = _nearest(x, g.xs);
          ay = 15.8;
        } else if (num >= 35) {
          x = 9.2;
          y = 58.0 + ((num - 35) / 13.0) * 26.0;
          ax = 10.5;
          ay = y;
        } else {
          x = 37.5 + ((num - 1) / 17.0) * 12.5;
          y = 82.0 - ((num - 1) / 17.0) * 26.0;
          ax = 43.8;
          ay = _nearest(y, g.ys);
        }
      } else {
        const upperCols = {
          B: 48.2, C: 45.4, D: 42.6, E: 39.8, F: 37.0,
          G: 32.2, H: 29.4, I: 26.6, J: 22.4, K: 19.6, L: 16.8, M: 14.0,
        };
        const lowerCols = {
          N: 42.8, O: 39.5, P: 36.7, Q: 32.2, R: 29.4,
          S: 26.6, T: 22.4, U: 19.6, V: 16.8, W: 14.0,
        };
        if (Object.prototype.hasOwnProperty.call(upperCols, blk)) {
          const cx = upperCols[blk];
          const isRight = num <= 24;
          x = isRight ? cx + 0.5 : cx - 0.5;
          if (isRight) {
            y = num <= 12
              ? 48.8 - ((num - 1) / 11.0) * 13.0
              : 31.3 - ((num - 13) / 11.0) * 13.1;
          } else {
            y = num <= 36
              ? 18.2 + ((num - 25) / 11.0) * 13.1
              : 35.8 + ((num - 37) / 11.0) * 13.0;
          }
          ax = _nearest(x + (isRight ? 1.2 : -1.2), g.xs);
          ay = y;
        } else if (Object.prototype.hasOwnProperty.call(lowerCols, blk)) {
          const cx = lowerCols[blk];
          const isRight = num <= 24;
          x = isRight ? cx + 0.5 : cx - 0.5;
          y = isRight
            ? 84.0 - ((num - 1) / 23.0) * 30.5
            : 53.5 + ((num - 25) / 23.0) * 30.5;
          ax = _nearest(x + (isRight ? 1.2 : -1.2), g.xs);
          ay = y;
        }
      }

      return {
        hall: "東7",
        map_id: "e7",
        booth: formatted,
        is_wall: isWall,
        booth_tier: boothTier,
        is_double_space: isDouble,
        x: pyRound(x, 2),
        y: pyRound(y, 2),
        ax: pyRound(ax, 2),
        ay: pyRound(ay, 2),
        exact: false,
        note: "東7 估算位置（官方格表未命中）",
      };
    }

    // East 1-3
    if (/^東[123]?$/.test(written) && /[ア-ン]/.test(blk)) {
      let hallNum = written.slice(1);
      const num = Math.max(1, Math.min(95, rawNum));
      const isWall = blk === "ア";
      const isDouble = ab === "ab";
      const g = grids.e123;

      const e1Blks = { "イ": 92.8, "ウ": 90.7, "エ": 88.5, "オ": 86.2, "カ": 84.0, "キ": 81.7, "ク": 79.5, "ケ": 75.9, "コ": 73.7, "サ": 71.5, "シ": 69.2 };
      const e2Blks = { "ス": 66.5, "セ": 63.9, "ソ": 61.7, "タ": 59.5, "チ": 57.2, "ツ": 55.0, "テ": 52.8, "ト": 50.5, "ナ": 47.0, "ニ": 44.8, "ヌ": 42.6, "ネ": 40.3, "ノ": 38.1, "ハ": 35.5 };
      const e3Blks = { "ヒ": 32.8, "フ": 30.6, "ヘ": 28.4, "ホ": 26.1, "マ": 23.9, "ミ": 21.7, "ム": 19.5, "メ": 15.9, "モ": 13.7, "ヤ": 11.5, "ユ": 9.2 };

      if (!hallNum) {
        if (isWall) {
          hallNum = num <= 39 ? "1" : (num <= 56 ? "2" : "3");
        } else if (Object.prototype.hasOwnProperty.call(e1Blks, blk)) {
          hallNum = "1";
        } else if (Object.prototype.hasOwnProperty.call(e2Blks, blk)) {
          hallNum = "2";
        } else {
          hallNum = "3";
        }
      }

      const hall = `東${hallNum}`;
      const formatted = `${hall} ${blk}-${pad2(rawNum)}${ab}`;
      let x, y, ax, ay;

      if (isWall) {
        if (num <= 22) {
          x = 95.8;
          if (num <= 3) y = 65.2 - (num - 1) * 1.5;
          else if (num <= 7) y = 59.5 - (num - 4) * 1.25;
          else if (num <= 11) y = 53.8 - (num - 8) * 1.3;
          else if (num <= 15) y = 42.3 - (num - 12) * 1.3;
          else if (num <= 19) y = 36.4 - (num - 16) * 1.3;
          else y = 29.7 - (num - 20) * 1.35;
          ax = 94.6;
          ay = y;
        } else if (num <= 32) {
          x = 92.8 - ((num - 23) / 9.0) * 9.8;
          y = 22.0;
          ax = _nearest(x, g.xs);
          ay = 24.5;
        } else if (num <= 56) {
          x = 75.0 - ((num - 33) / 23.0) * 35.5;
          y = 22.8;
          ax = _nearest(x, g.xs);
          ay = 24.5;
        } else if (num <= 73) {
          x = 33.6 - ((num - 57) / 16.0) * 25.4;
          y = 22.4;
          ax = _nearest(x, g.xs);
          ay = 24.5;
        } else {
          x = 4.6;
          y = 27.5 + ((Math.min(95, num) - 74) / 21.0) * 37.5;
          ax = 5.5;
          ay = y;
        }
      } else {
        const cx = e1Blks[blk] ?? e2Blks[blk] ?? e3Blks[blk] ?? 75.9;
        const isShort = blk === "ス" || blk === "セ" || blk === "ノ" || blk === "ハ";
        const half = isShort ? 24 : 30;
        const clamped = Math.max(1, Math.min(2 * half, num));
        const isRight = clamped <= half;
        x = isRight ? cx + 0.4 : cx - 0.4;
        if (isShort) {
          const idx = isRight ? clamped : 49 - clamped;
          if (idx <= 5) y = 61.5 - (idx - 1) * 1.15;
          else if (idx <= 12) y = 54.0 - (idx - 6) * 1.15;
          else if (idx <= 19) y = 42.5 - (idx - 13) * 1.15;
          else y = 33.4 - (idx - 20) * 1.15;
        } else {
          const idx = isRight ? clamped : 61 - clamped;
          if (idx <= 7) y = 63.8 - (idx - 1) * 1.15;
          else if (idx <= 15) y = 54.8 - (idx - 8) * 1.15;
          else if (idx <= 23) y = 43.2 - (idx - 16) * 1.15;
          else y = 33.4 - (idx - 24) * 1.15;
        }
        ax = _nearest(x + (isRight ? 1.1 : -1.1), g.xs);
        ay = y;
      }

      let boothTier;
      if (isWall) {
        boothTier = _inRanges(num, shutterCfg.e123 || DEFAULT_SHUTTER_RANGES.e123) ? "shutter" : "wall";
      } else {
        const isShortBlk = blk === "ス" || blk === "セ" || blk === "ノ" || blk === "ハ";
        const cornerNums = isShortBlk ? [1, 24, 25, 48] : [1, 30, 31, 60];
        boothTier = cornerNums.includes(num) ? "corner" : "island";
      }

      return {
        hall,
        map_id: "e123",
        booth: formatted,
        is_wall: isWall,
        booth_tier: boothTier,
        is_double_space: isDouble,
        x: pyRound(x, 2),
        y: pyRound(y, 2),
        ax: pyRound(ax, 2),
        ay: pyRound(ay, 2),
        exact: false,
        note: `${hall} 估算位置（官方格表未命中）`,
      };
    }

    // West 1-2
    if (/^西[12]?$/.test(written) && /[あ-ん]/.test(blk)) {
      let hallNum = written.slice(1);
      const num = Math.max(1, Math.min(73, rawNum));
      const isWall = blk === "あ" || blk === "め";
      const isDouble = ab === "ab";
      const g = grids.w12;

      const w2Upper = { "き": 88.8, "く": 85.7, "け": 82.6, "こ": 79.5, "さ": 76.4, "し": 73.2, "す": 70.3, "せ": 67.2, "そ": 64.2, "た": 59.0, "ち": 55.6 };
      const w2Lower = { "い": 88.8, "う": 85.7, "え": 82.6, "お": 79.5, "か": 76.4 };
      const w1Upper = { "つ": 44.3, "て": 41.0, "と": 36.2, "な": 33.2, "に": 30.2, "ぬ": 27.1, "ね": 24.0, "の": 21.0, "は": 18.0, "ひ": 14.8, "ふ": 11.7 };
      const w1Lower = { "へ": 24.0, "ほ": 21.0, "ま": 18.0, "み": 14.8, "む": 11.7 };

      if (!hallNum) {
        hallNum = (blk === "あ" || Object.prototype.hasOwnProperty.call(w2Upper, blk) || Object.prototype.hasOwnProperty.call(w2Lower, blk)) ? "2" : "1";
      }
      const hall = `西${hallNum}`;
      const formatted = `${hall} ${blk}-${pad2(rawNum)}${ab}`;
      let x = 50.0, y = 30.0, ax = 53.6, ay = 25.7;

      if (blk === "あ") {
        if (num >= 58 && num <= 61) {
          x = 65.5 + (num - 58) * 1.4;
          y = 38.7;
          ax = 65.5;
          ay = 35.8;
        } else if (num >= 40 && num <= 57) {
          x = 89.5 - ((num - 40) / 17.0) * 35.0;
          y = 10.6;
          ax = _nearest(x, g.xs);
          ay = 13.0;
        } else if (num >= 16 && num <= 39) {
          x = 92.5;
          y = 84.0 - ((num - 16) / 23.0) * 68.0;
          ax = 72.0;
          ay = _nearest(y, g.ys);
        } else if (num >= 66) {
          x = 71.9;
          y = 69.0 + ((num - 66) / 7.0) * 19.0;
          ax = 72.0;
          ay = _nearest(y, g.ys);
        } else {
          x = 75.0 + (num / 15.0) * 15.0;
          y = 92.2;
          ax = 72.0;
          ay = 50.5;
        }
      } else if (blk === "め") {
        if (num >= 58 && num <= 61) {
          x = 36.2 - (num - 58) * 1.4;
          y = 38.7;
          ax = 39.8;
          ay = 35.8;
        } else if (num >= 40 && num <= 57) {
          x = 10.5 + ((num - 40) / 17.0) * 35.0;
          y = 10.6;
          ax = _nearest(x, g.xs);
          ay = 13.0;
        } else if (num >= 66) {
          x = 28.9;
          y = 69.0 + ((num - 66) / 7.0) * 19.0;
          ax = 28.0;
          ay = _nearest(y, g.ys);
        } else {
          x = 7.8;
          y = 84.0 - (Math.min(39, num) / 39.0) * 68.0;
          ax = 16.4;
          ay = _nearest(y, g.ys);
        }
      } else if (Object.prototype.hasOwnProperty.call(w2Upper, blk) || Object.prototype.hasOwnProperty.call(w1Upper, blk)) {
        const cx = w2Upper[blk] ?? w1Upper[blk] ?? 50.0;
        const isShort = ["し", "す", "せ", "そ", "た", "ち", "つ", "て", "と", "な", "に", "ぬ"].includes(blk);
        const half = isShort ? 14 : 26;
        const clamped = Math.max(1, Math.min(2 * half, num));
        const isRight = clamped <= half;
        x = isRight ? cx + 0.4 : cx - 0.4;
        if (isShort) {
          const idx = isRight ? clamped : 29 - clamped;
          y = idx <= 6 ? 33.4 - (idx - 1) * 1.2 : 23.8 - (idx - 7) * 1.15;
        } else {
          const idx = isRight ? clamped : 53 - clamped;
          if (idx <= 11) y = 49.2 - (idx - 1) * 1.12;
          else if (idx <= 18) y = 34.8 - (idx - 12) * 1.15;
          else y = 24.0 - (idx - 19) * 1.15;
        }
        ax = _nearest(x + (isRight ? 1.2 : -1.2), g.xs);
        ay = y;
      } else if (Object.prototype.hasOwnProperty.call(w2Lower, blk) || Object.prototype.hasOwnProperty.call(w1Lower, blk)) {
        const cx = w2Lower[blk] ?? w1Lower[blk] ?? 50.0;
        const clamped = Math.max(1, Math.min(52, num));
        const isRight = clamped <= 26;
        x = isRight ? cx + 0.4 : cx - 0.4;
        const idx = isRight ? clamped : 53 - clamped;
        y = 89.0 - ((idx - 1) / 25.0) * 36.0;
        ax = _nearest(x, g.xs);
        ay = 50.5;
      }

      let boothTier;
      if (isWall) {
        boothTier = _inRanges(num, shutterCfg.w12 || DEFAULT_SHUTTER_RANGES.w12) ? "shutter" : "wall";
      } else if (["し", "す", "せ", "そ", "た", "ち", "つ", "て", "と", "な", "に", "ぬ"].includes(blk)) {
        boothTier = [1, 14, 15, 28].includes(num) ? "corner" : "island";
      } else {
        boothTier = [1, 26, 27, 52].includes(num) ? "corner" : "island";
      }

      return {
        hall,
        map_id: "w12",
        booth: formatted,
        is_wall: isWall,
        booth_tier: boothTier,
        is_double_space: isDouble,
        x: pyRound(x, 2),
        y: pyRound(y, 2),
        ax: pyRound(ax, 2),
        ay: pyRound(ay, 2),
        exact: false,
        note: `${hall} 估算位置（官方格表未命中）`,
      };
    }

    return null;
  }

  function resolveBoothCoords(rawBooth, config) {
    const { hall, block, number, seat } = splitBooth(rawBooth);
    if (!validBoothNumber(number, !block)) return null;

    const cfg = config || (root && root.__COMIKET_CONFIG__) || null;
    if (!cfg || !cfg.corridor_grids) {
      throw new Error("resolveBoothCoords requires event config with corridor_grids");
    }

    const group = cfg.booth_halls?.find(entry => entry.halls.includes(hall));
    if (hall.length > 1 && cfg.booth_halls && !group) return null;
    if (!block) return legacyEstimateBoothCoords(rawBooth, cfg);
    const mapId = /[a-z]/.test(block) ? "s12" : /[A-Z]/.test(block) ? "e7" : /[ア-ン]/.test(block) ? "e123" : "w12";
    if (group && group.map_id !== mapId) return null;
    const cell = cellsForConfig(cfg)[`${mapId}:${block}:${Number(number)}`];
    if (cell?.ab && (!hall || cell.hall.startsWith(hall[0]))) {
      const resolved = _resolveFromCell(cell, seat);
      if (hall.length === 2 && hall !== cell.hall) resolved.note = `官方格表显示该格在${cell.hall}，请核对展馆或摊号`;
      return resolved;
    }
    if (mapId === "s12") return null;
    const allowed = group?.fallback_blocks?.[hall];
    if (!hall || (allowed && !allowed.includes(block))) return null;
    return legacyEstimateBoothCoords(rawBooth, cfg);
  }

  const api = {
    toHalfWidth,
    normalizeBoothText,
    splitBooth,
    validBoothNumber,
    formatBooth,
    cellsForConfig,
    pyRound,
    setBoothCells,
    loadBoothCells,
    legacyEstimateBoothCoords,
    resolveBoothCoords,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.ComiketCoords = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
