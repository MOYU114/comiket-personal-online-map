/**
 * Isomorphic Tokyo Big Sight Comiket booth-code -> exact map coordinate resolver.
 * Exact numerical parity with `backend/coords.py` for offline Android & Web use.
 *
 * Exposes `window.ComiketCoords` in browsers and `module.exports` in Node.js.
 */
(function (root) {
  "use strict";

  const DEFAULT_SHUTTER_RANGES = {
    e123: [[4, 7], [12, 15], [20, 22], [24, 30], [38, 46], [50, 56], [60, 68], [76, 84]],
    e7: [[19, 48]],
    w12: [[16, 57]],
  };

  function pyRound(val, ndigits = 0) {
    const factor = ndigits === 0 ? 1 : Math.pow(10, ndigits);
    const scaled = val * factor;
    const floorVal = Math.floor(scaled);
    const diff = scaled - floorVal;
    let rounded;
    if (Math.abs(diff - 0.5) < 1e-12) {
      rounded = floorVal % 2 === 0 ? floorVal : floorVal + 1;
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

  function resolveBoothCoords(rawBooth, config) {
    const s = toHalfWidth(String(rawBooth || "")).trim();
    if (!s) return null;

    const cfg = config || (root && root.__COMIKET_CONFIG__) || null;
    if (!cfg || !cfg.corridor_grids) {
      throw new Error("resolveBoothCoords requires event config with corridor_grids");
    }
    const grids = cfg.corridor_grids;
    const shutterCfg = cfg.shutter_ranges || DEFAULT_SHUTTER_RANGES;

    // Corporate West 3/4
    if (/西[34]|企業|No\.\d+/i.test(s)) {
      return {
        hall: "西3",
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

    // East 7: 東7 A-22ab / 東7 G-10a
    let m = s.match(/東\s*7\s*[-]?\s*([A-W])\s*[-]?\s*(\d{1,2})\s*([ab]{0,2})/i);
    if (m) {
      const blk = m[1].toUpperCase();
      const num = Math.max(1, Math.min(48, parseInt(m[2], 10)));
      const ab = (m[3] || "").toLowerCase();
      const formatted = `東7 ${blk}-${pad2(num)}${ab}`;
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
      let x = 28.0;
      let y = 40.0;
      let ax = 28.3;
      let ay = 40.0;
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
        x: pyRound(x, 1),
        y: pyRound(y, 1),
        ax: pyRound(ax, 1),
        ay: pyRound(ay, 1),
        exact: true,
        note: "東7 官方图精确定位",
      };
    }

    // East 1-3: 東1/2/3 (or 東) + Katakana ア..ユ
    m = s.match(/東\s*([123])?\s*[-]?\s*([ア-ユ])\s*[-]?\s*(\d{1,2})\s*([ab]{0,2})/i);
    if (m) {
      let hallNum = m[1] || "";
      const blk = m[2];
      const num = Math.max(1, Math.min(88, parseInt(m[3], 10)));
      const ab = (m[4] || "").toLowerCase();
      const isWall = blk === "ア";
      const isDouble = ab === "ab";
      const g = grids.e123;

      const e1Blks = {
        イ: 92.8, ウ: 90.7, エ: 88.5, オ: 86.2, カ: 84.0, キ: 81.7,
        ク: 79.5, ケ: 75.9, コ: 73.7, サ: 71.5, シ: 69.2,
      };
      const e2Blks = {
        ス: 66.5, セ: 63.9, ソ: 61.7, タ: 59.5, チ: 57.2, ツ: 55.0,
        テ: 52.8, ト: 50.5, ナ: 47.0, ニ: 44.8, ヌ: 42.6, ネ: 40.3, ノ: 38.1, ハ: 35.5,
      };
      const e3Blks = {
        ヒ: 32.8, フ: 30.6, ヘ: 28.4, ホ: 26.1, マ: 23.9, ミ: 21.7,
        ム: 19.5, メ: 15.9, モ: 13.7, ヤ: 11.5, ユ: 9.2,
      };

      if (!hallNum) {
        if (isWall) {
          hallNum = num <= 32 ? "1" : (num <= 56 ? "2" : "3");
        } else if (Object.prototype.hasOwnProperty.call(e1Blks, blk)) {
          hallNum = "1";
        } else if (Object.prototype.hasOwnProperty.call(e2Blks, blk)) {
          hallNum = "2";
        } else {
          hallNum = "3";
        }
      }

      const hall = `東${hallNum}`;
      const formatted = `${hall} ${blk}-${pad2(num)}${ab}`;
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
        } else if (num <= 74) {
          x = 33.6 - ((num - 57) / 17.0) * 25.4;
          y = 22.4;
          ax = _nearest(x, g.xs);
          ay = 24.5;
        } else {
          x = 4.6;
          y = 27.5 + ((num - 75) / 13.0) * 37.0;
          ax = 5.5;
          ay = y;
        }
      } else {
        const cx =
          e1Blks[blk] !== undefined
            ? e1Blks[blk]
            : (e2Blks[blk] !== undefined ? e2Blks[blk] : (e3Blks[blk] !== undefined ? e3Blks[blk] : 75.9));
        const isShort = blk === "ス" || blk === "セ" || blk === "ハ";
        const half = isShort ? 24 : 30;
        const isRight = num <= half;
        x = isRight ? cx + 0.4 : cx - 0.4;
        if (isShort) {
          const idx = isRight ? num : 49 - num;
          if (idx <= 5) y = 61.5 - (idx - 1) * 1.15;
          else if (idx <= 12) y = 54.0 - (idx - 6) * 1.15;
          else if (idx <= 19) y = 42.5 - (idx - 13) * 1.15;
          else y = 33.4 - (idx - 20) * 1.15;
        } else {
          const idx = isRight ? num : 61 - num;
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
        const isShortBlk = blk === "ス" || blk === "セ" || blk === "ハ";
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
        x: pyRound(x, 1),
        y: pyRound(y, 1),
        ax: pyRound(ax, 1),
        ay: pyRound(ay, 1),
        exact: true,
        note: `${hall} 官方图精确定位`,
      };
    }

    // West 1-2: 西1/2 + Hiragana あ..む/め
    m = s.match(/西\s*([12])?\s*[-]?\s*([あ-もやゆよら-ろわをん])\s*[-]?\s*(\d{1,2})\s*([ab]{0,2})/i);
    if (m) {
      let hallNum = m[1] || "";
      const blk = m[2];
      const num = Math.max(1, Math.min(73, parseInt(m[3], 10)));
      const ab = (m[4] || "").toLowerCase();
      const isWall = blk === "あ" || blk === "め";
      const isDouble = ab === "ab";
      const g = grids.w12;

      const w2Upper = {
        き: 88.8, く: 85.7, け: 82.6, こ: 79.5, さ: 76.4, し: 73.2,
        す: 70.3, せ: 67.2, そ: 64.2, た: 59.0, ち: 55.6,
      };
      const w2Lower = { い: 88.8, う: 85.7, え: 82.6, お: 79.5, か: 76.4 };
      const w1Upper = {
        つ: 44.3, て: 41.0, と: 36.2, な: 33.2, に: 30.2, ぬ: 27.1,
        ね: 24.0, の: 21.0, は: 18.0, ひ: 14.8, ふ: 11.7,
      };
      const w1Lower = { へ: 24.0, ほ: 21.0, ま: 18.0, み: 14.8, む: 11.7 };

      if (!hallNum) {
        hallNum =
          blk === "あ" ||
          Object.prototype.hasOwnProperty.call(w2Upper, blk) ||
          Object.prototype.hasOwnProperty.call(w2Lower, blk)
            ? "2"
            : "1";
      }
      const hall = `西${hallNum}`;
      const formatted = `${hall} ${blk}-${pad2(num)}${ab}`;
      let x = 50.0;
      let y = 30.0;
      let ax = 53.6;
      let ay = 25.7;

      const shortW = new Set(["し", "す", "せ", "そ", "た", "ち", "つ", "て", "と", "な", "に", "ぬ"]);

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
        } else {
          x = 7.8;
          y = 84.0 - (Math.min(39, num) / 39.0) * 68.0;
          ax = 16.4;
          ay = _nearest(y, g.ys);
        }
      } else if (
        Object.prototype.hasOwnProperty.call(w2Upper, blk) ||
        Object.prototype.hasOwnProperty.call(w1Upper, blk)
      ) {
        const cx = w2Upper[blk] !== undefined ? w2Upper[blk] : (w1Upper[blk] !== undefined ? w1Upper[blk] : 50.0);
        const isShort = shortW.has(blk);
        const half = isShort ? 14 : 26;
        const isRight = num <= half;
        x = isRight ? cx + 0.4 : cx - 0.4;
        if (isShort) {
          const idx = isRight ? num : 29 - num;
          y = idx <= 6 ? 33.4 - (idx - 1) * 1.2 : 23.8 - (idx - 7) * 1.15;
        } else {
          const idx = isRight ? num : 53 - num;
          if (idx <= 11) y = 49.2 - (idx - 1) * 1.12;
          else if (idx <= 18) y = 34.8 - (idx - 12) * 1.15;
          else y = 24.0 - (idx - 19) * 1.15;
        }
        ax = _nearest(x + (isRight ? 1.2 : -1.2), g.xs);
        ay = y;
      } else if (
        Object.prototype.hasOwnProperty.call(w2Lower, blk) ||
        Object.prototype.hasOwnProperty.call(w1Lower, blk)
      ) {
        const cx = w2Lower[blk] !== undefined ? w2Lower[blk] : (w1Lower[blk] !== undefined ? w1Lower[blk] : 50.0);
        const isRight = num <= 26;
        x = isRight ? cx + 0.4 : cx - 0.4;
        const idx = isRight ? num : 53 - num;
        y = 89.0 - ((idx - 1) / 25.0) * 36.0;
        ax = _nearest(x, g.xs);
        ay = 50.5;
      }

      let boothTier;
      if (isWall) {
        boothTier = _inRanges(num, shutterCfg.w12 || DEFAULT_SHUTTER_RANGES.w12) ? "shutter" : "wall";
      } else if (shortW.has(blk)) {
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
        x: pyRound(x, 1),
        y: pyRound(y, 1),
        ax: pyRound(ax, 1),
        ay: pyRound(ay, 1),
        exact: true,
        note: `${hall} 官方图精确定位`,
      };
    }

    return null;
  }

  const api = {
    pyRound,
    toHalfWidth,
    resolveBoothCoords,
    DEFAULT_SHUTTER_RANGES,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.ComiketCoords = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
