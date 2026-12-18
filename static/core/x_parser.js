(function (root) {
  "use strict";
  const coords = root.ComiketCoords || require("./coords.js");

  function extractBooth(source, config) {
    const clean = coords.toHalfWidth(source).replace(/[【】「」『』\[\]()]/g, " ")
      .replace(/([東西]\s*\d?)\s*(?:ホ-ル|地区|館)/g, "$1 ").replace(/\s+/g, " ");
    const pattern = /西\s*[34]\s*No\.?\s*\d{3,4}|(?:(東\s*[1237]?|西\s*[12]?)\s*-?\s*|(?<![A-Za-z0-9ァ-ンぁ-ん]))([ア-ンあ-んA-Z])\s*-?\s*(\d{1,2})(?!\d)(?:\s*(ab|a|b)(?![a-z]))?/gi;
    let best = "", score = -1;
    for (const [raw, hall, block, , half] of clean.matchAll(pattern)) {
      if (!hall && block && !half && /[a-z]/i.test(block) && !raw.includes("-")) continue;
      if (!hall && block && !coords.resolveBoothCoords(raw, config)) continue;
      const rank = block ? 2 * Number(/\d$/.test(hall || "")) + Number(Boolean(half)) : 2;
      if (rank > score) { best = raw.trim(); score = rank; }
    }
    return best;
  }

  function parseComiketMetadata(text, authorName = "", bio = "", config) {
    const original = [text, authorName, bio].join("\n");
    const full = coords.toHalfWidth(original);
    const day = /3日目|三日目|12\/31|12月31日|木曜日|\(木\)/.test(full) ? 3
      : /2日目|二日目|12\/30|12月30日|水曜日|\(水\)/.test(full) ? 2 : 1;
    const circle = original.match(/サークル[名：:\s]*[「『【]([^」』】\n]{1,30})[」』】]/)
      || original.match(/サークル名[ \t]*[:：][ \t]*([^\r\n]{1,30})/)
      || original.match(/[「『]([^」』\n]{1,30})[」』]\s*(?:は|で|の)?(?:参加|当選|配置|スペース|お品書き)/);
    const raw = extractBooth(text, config) || extractBooth(authorName, config) || extractBooth(bio, config);
    const resolved = raw ? coords.resolveBoothCoords(raw, config) : null;
    return { day, circle: circle ? circle[1].trim() : "", resolved, booth: resolved?.booth || raw,
      hall: resolved?.hall || "", map_id: resolved?.map_id || "" };
  }

  root.ComiketXParser = { parseComiketMetadata };
  if (typeof module !== "undefined") module.exports = root.ComiketXParser;
})(typeof window !== "undefined" ? window : globalThis);
