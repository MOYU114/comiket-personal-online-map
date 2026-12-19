(function (root) {
  "use strict";
  const coords = (root && root.ComiketCoords) || (typeof require === "function" ? require("./coords.js") : null);
  const boothParser = (root && root.ComiketBoothTextParser) || (typeof require === "function" ? require("./booth_text_parser.js") : null);

  function parseComiketMetadata(text, authorName = "", bio = "", config) {
    const original = [text || "", authorName || "", bio || ""].join("\n");
    const parsed = boothParser.parseBoothText(original, config);
    const resolved = parsed.booth ? coords.resolveBoothCoords(parsed.booth, config) : null;
    return {
      day: parsed.day || 1,
      circle: parsed.circle || "",
      resolved,
      booth: parsed.booth || "",
      hall: resolved ? resolved.hall : "",
      map_id: resolved ? resolved.map_id : "",
    };
  }

  root.ComiketXParser = { parseComiketMetadata };
  if (typeof module !== "undefined" && module.exports) module.exports = root.ComiketXParser;
})(typeof window !== "undefined" ? window : globalThis);
