/**
 * Comiket Planner M19 — Read-only X Following List Extractor
 *
 * Runs in the user's already-logged-in Chrome browser (DevTools console or local
 * AI browser tool) on https://x.com/<self>/following, and also exports pure
 * helpers for Node.js verification tests.
 *
 * Account safety defaults (hard-coded):
 * - Read-only: never clicks buttons, likes, follows, posts, DMs, calls X APIs,
 *   or reads cookies/tokens. Only reads visible text on the page.
 * - Slow: 3-6s random scroll delay; profile visits 8-15s random with 60-120s
 *   pause every 20 profiles.
 * - Capped: max 2,000 following accounts per run; max 150 profile visits per run.
 * - Immediate stop on rate limit / verification / challenge text without retry.
 *
 * Zero regex lookbehinds (legacy Safari compatible).
 */
(function (root) {
  "use strict";

  const DEFAULT_CONFIG = Object.freeze({
    scrollDelayMs: Object.freeze([3000, 6000]),
    maxAccounts: 2000,
    profileDelayMs: Object.freeze([8000, 15000]),
    profilePauseEvery: 20,
    profilePauseMs: Object.freeze([60000, 120000]),
    maxProfiles: 150,
    maxIdleScrolls: 3,
    scrollStepRatio: 0.8,
    stopPatterns: Object.freeze([
      "Rate limit",
      "Something went wrong",
      "Try again",
      "認証",
      "制限",
      "captcha",
      "Verify your identity",
      "Suspicious activity",
      "アカウントが制限",
      "账号受限",
    ]),
  });

  const HANDLE_RE = /(?:^|[^A-Za-z0-9_@.])@([A-Za-z0-9_]{1,15})(?![A-Za-z0-9_])/;
  const UI_NOISE_RE = /^(?:Following|Follow|Follows you|フォロー中|フォロー|フォローされています|正在关注|关注|关注了你|Subscribe|サブスクライブ|Promoted|プロモーション)$/i;

  function randomInt(min, max, rng) {
    const lo = Math.min(Number(min) || 0, Number(max) || 0);
    const hi = Math.max(Number(min) || 0, Number(max) || 0);
    const r = typeof rng === "function" ? rng() : Math.random();
    return Math.floor(lo + r * (hi - lo + 1));
  }

  function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, Math.max(0, Number(ms) || 0)));
  }

  function decodeHtmlEntities(str) {
    return String(str || "")
      .replace(/&amp;/g, "&")
      .replace(/&lt;/g, "<")
      .replace(/&gt;/g, ">")
      .replace(/&quot;/g, '"')
      .replace(/&#39;/g, "'")
      .replace(/&nbsp;/g, " ");
  }

  function stripTags(html) {
    return decodeHtmlEntities(
      String(html || "")
        .replace(/<br\s*\/?>/gi, "\n")
        .replace(/<\/(?:p|div|li|span|a|h[1-6])>/gi, "\n")
        .replace(/<[^>]+>/g, " ")
    )
      .split(/\r?\n/)
      .map((line) => line.replace(/[ \t]+/g, " ").trim())
      .filter(Boolean)
      .join("\n");
  }

  function normalizeHandle(raw) {
    if (!raw) return null;
    const cleaned = String(raw).trim().replace(/^@+/, "");
    if (!/^[A-Za-z0-9_]{1,15}$/.test(cleaned)) return null;
    return "@" + cleaned;
  }

  /**
   * Page text used for rate-limit / challenge detection, EXCLUDING followed accounts' cells.
   * Bios often contain words such as "年齢制限" or "Try again", which must not stop the scan.
   */
  function readChromeText(doc) {
    if (!doc || !doc.body) return "";
    const clone = doc.body.cloneNode(true);
    const cells = clone.querySelectorAll
      ? clone.querySelectorAll('[data-testid="UserCell"], [data-testid="cellInnerDiv"], [role="listitem"], article')
      : [];
    for (const cell of Array.from(cells)) {
      if (cell.parentNode) cell.parentNode.removeChild(cell);
    }
    return clone.innerText || clone.textContent || "";
  }

  function detectStopPattern(pageText, stopPatterns) {
    const text = String(pageText || "");
    if (!text) return null;
    const lower = text.toLowerCase();
    const patterns = Array.isArray(stopPatterns) && stopPatterns.length
      ? stopPatterns
      : DEFAULT_CONFIG.stopPatterns;
    for (const pattern of patterns) {
      if (!pattern) continue;
      if (lower.includes(String(pattern).toLowerCase())) {
        return String(pattern);
      }
    }
    return null;
  }

  function parseCardLines(rawText) {
    const lines = String(rawText || "")
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter((s) => s && !UI_NOISE_RE.test(s));

    let handle = null;
    let handleIdx = -1;
    for (let i = 0; i < lines.length; i++) {
      const m = lines[i].match(HANDLE_RE);
      if (m) {
        handle = normalizeHandle(m[1]);
        handleIdx = i;
        break;
      }
    }
    if (!handle) return null;

    let displayName = "";
    if (handleIdx > 0) {
      displayName = lines.slice(0, handleIdx).join(" ").trim();
    } else {
      const beforeHandle = lines[0].replace(handle, "").trim();
      displayName = beforeHandle || handle.slice(1);
    }

    const bioLines = [];
    for (let i = handleIdx + 1; i < lines.length; i++) {
      if (lines[i] === handle) continue;
      bioLines.push(lines[i]);
    }

    return {
      displayName: displayName || handle.slice(1),
      handle,
      bio: bioLines.join("\n").trim(),
    };
  }

  /**
   * Extract account records from a browser DOM root (document or element).
   * Tries `[data-testid="UserCell"]` first, falling back to blocks containing `@handle`.
   */
  function extractAccountsFromDocument(doc) {
    if (!doc || typeof doc.querySelectorAll !== "function") return [];
    const results = [];
    const primaryNodes = Array.from(doc.querySelectorAll('[data-testid="UserCell"]'));

    if (primaryNodes.length > 0) {
      for (const cell of primaryNodes) {
        const text = cell.innerText !== undefined ? cell.innerText : (cell.textContent || "");
        const parsed = parseCardLines(text);
        if (parsed) results.push(parsed);
      }
      return deduplicateAccounts(results);
    }

    // Fallback when X changes data-testid: find leaf-ish blocks containing an @handle
    const candidates = Array.from(
      doc.querySelectorAll('article, [role="listitem"], [data-testid="cellInnerDiv"], section div')
    );
    for (const node of candidates) {
      if (node.querySelector && node.querySelector('[data-testid="UserCell"]')) continue;
      const text = node.innerText !== undefined ? node.innerText : (node.textContent || "");
      if (!HANDLE_RE.test(text) || text.length > 1200) continue;
      const parsed = parseCardLines(text);
      if (parsed) results.push(parsed);
    }
    return deduplicateAccounts(results);
  }

  /**
   * Extract balanced inner HTML for elements matching an opening tag regex.
   * Handles arbitrarily nested tags of the same type (e.g. <div> inside <div>).
   */
  function extractBalancedBlocks(html, openTagRe) {
    const src = String(html || "");
    const blocks = [];
    openTagRe.lastIndex = 0;
    let match;
    while ((match = openTagRe.exec(src)) !== null) {
      const tagName = match[1].toLowerCase();
      const contentStart = match.index + match[0].length;
      const tagScanRe = new RegExp(`<(\\/)?${tagName}\\b[^>]*>`, "gi");
      tagScanRe.lastIndex = contentStart;
      let depth = 1;
      let innerEnd = -1;
      let scan;
      while ((scan = tagScanRe.exec(src)) !== null) {
        if (scan[1]) {
          depth -= 1;
          if (depth === 0) {
            innerEnd = scan.index;
            break;
          }
        } else if (!scan[0].endsWith("/>")) {
          depth += 1;
        }
      }
      if (innerEnd >= contentStart) {
        blocks.push(src.slice(contentStart, innerEnd));
        openTagRe.lastIndex = tagScanRe.lastIndex;
      }
    }
    return blocks;
  }

  /**
   * Pure-JS HTML card extractor for Node.js tests & offline fixtures (zero npm deps).
   * Supports `[data-testid="UserCell"]` blocks and falls back to `@handle` blocks.
   */
  function extractAccountsFromHtml(html) {
    const results = [];

    // 1. Primary: elements with data-testid="UserCell"
    const primaryBlocks = extractBalancedBlocks(
      html,
      /<([a-z0-9]+)\b[^>]*data-testid=["']UserCell["'][^>]*>/gi
    );
    for (const inner of primaryBlocks) {
      const parsed = parseCardLines(stripTags(inner));
      if (parsed) results.push(parsed);
    }
    if (results.length > 0) {
      return deduplicateAccounts(results);
    }

    // 2. Fallback: article / li / div blocks with role="listitem" or class containing user/card/item
    const fallbackBlocks = extractBalancedBlocks(
      html,
      /<(article|li|div)\b[^>]*(?:role=["']listitem["']|class=["'][^"']*(?:user|card|account|cell)[^"']*["'])[^>]*>/gi
    );
    for (const inner of fallbackBlocks) {
      const text = stripTags(inner);
      if (!HANDLE_RE.test(text)) continue;
      const parsed = parseCardLines(text);
      if (parsed) results.push(parsed);
    }
    return deduplicateAccounts(results);
  }

  function deduplicateAccounts(accounts) {
    const map = new Map();
    for (const item of accounts || []) {
      if (!item || !item.handle) continue;
      const normalized = normalizeHandle(item.handle);
      if (!normalized) continue;
      const key = normalized.toLowerCase();
      const existing = map.get(key);
      if (!existing) {
        map.set(key, {
          displayName: String(item.displayName || "").trim() || normalized.slice(1),
          handle: normalized,
          bio: String(item.bio || "").trim(),
        });
      } else {
        // Keep richer text if a duplicate card had truncated bio or displayName
        if ((!existing.bio || existing.bio.length < String(item.bio || "").trim().length) && item.bio) {
          existing.bio = String(item.bio).trim();
        }
        if ((!existing.displayName || existing.displayName === normalized.slice(1)) && item.displayName) {
          existing.displayName = String(item.displayName).trim();
        }
      }
    }
    return Array.from(map.values());
  }

  function downloadJsonFile(filename, data) {
    if (typeof document === "undefined" || typeof Blob === "undefined" || typeof URL === "undefined") {
      return false;
    }
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    return true;
  }

  /**
   * Main slow-scroll following extractor.
   * Accepts injectable hooks (readPageText, readAccounts, scrollFn, delayFn, onProgress)
   * so it runs both live in Chrome and deterministically in Node tests.
   */
  async function runExtraction(options) {
    const opts = options || {};
    const config = {
      ...DEFAULT_CONFIG,
      ...(opts.config || {}),
    };
    const scrollDelayMs = Array.isArray(config.scrollDelayMs) && config.scrollDelayMs.length === 2
      ? config.scrollDelayMs
      : DEFAULT_CONFIG.scrollDelayMs;
    const maxAccounts = Number.isFinite(Number(config.maxAccounts)) && Number(config.maxAccounts) > 0
      ? Number(config.maxAccounts)
      : DEFAULT_CONFIG.maxAccounts;
    const maxIdleScrolls = Number.isFinite(Number(config.maxIdleScrolls)) && Number(config.maxIdleScrolls) > 0
      ? Number(config.maxIdleScrolls)
      : DEFAULT_CONFIG.maxIdleScrolls;
    const scrollStepRatio = Number(config.scrollStepRatio) > 0 ? Number(config.scrollStepRatio) : DEFAULT_CONFIG.scrollStepRatio;
    const stopPatterns = config.stopPatterns || DEFAULT_CONFIG.stopPatterns;

    const readPageText = typeof opts.readPageText === "function"
      ? opts.readPageText
      : () => readChromeText(typeof document !== "undefined" ? document : null);
    const readAccounts = typeof opts.readAccounts === "function"
      ? opts.readAccounts
      : () => (typeof document !== "undefined" ? extractAccountsFromDocument(document) : []);
    const scrollFn = typeof opts.scrollFn === "function"
      ? opts.scrollFn
      : () => {
          if (typeof window !== "undefined" && typeof window.scrollBy === "function") {
            window.scrollBy(0, Math.round((window.innerHeight || 800) * scrollStepRatio));
          }
        };
    const delayFn = typeof opts.delayFn === "function" ? opts.delayFn : sleep;
    const rng = typeof opts.rng === "function" ? opts.rng : Math.random;
    const autoDownload = opts.autoDownload !== undefined ? Boolean(opts.autoDownload) : (typeof document !== "undefined");

    const seen = new Map();
    const remaining = [];
    let idleScrolls = 0;
    let scrollCount = 0;
    let stoppedReason = "end_of_list";
    let matchedPattern = null;

    while (true) {
      const pageText = String(readPageText() || "");
      const hit = detectStopPattern(pageText, stopPatterns);
      if (hit) {
        stoppedReason = "rate_limit_or_challenge";
        matchedPattern = hit;
        break;
      }

      const batch = readAccounts() || [];
      let addedThisStep = 0;
      let hitCap = false;

      for (const acc of batch) {
        const normalized = normalizeHandle(acc && acc.handle);
        if (!normalized) continue;
        const key = normalized.toLowerCase();
        if (seen.has(key)) {
          const existing = seen.get(key);
          if ((!existing.bio || existing.bio.length < String(acc.bio || "").trim().length) && acc.bio) {
            existing.bio = String(acc.bio).trim();
          }
          continue;
        }
        const record = {
          displayName: String(acc.displayName || "").trim() || normalized.slice(1),
          handle: normalized,
          bio: String(acc.bio || "").trim(),
        };
        if (seen.size >= maxAccounts) {
          remaining.push(record);
          hitCap = true;
          continue;
        }
        seen.set(key, record);
        addedThisStep += 1;
      }

      if (hitCap) {
        stoppedReason = "max_accounts_reached";
        break;
      }

      if (addedThisStep === 0) {
        idleScrolls += 1;
        if (idleScrolls >= maxIdleScrolls) {
          stoppedReason = "end_of_list";
          break;
        }
      } else {
        idleScrolls = 0;
      }

      scrollFn(scrollCount);
      scrollCount += 1;
      const waitMs = randomInt(scrollDelayMs[0], scrollDelayMs[1], rng);
      await delayFn(waitMs);
    }

    const accounts = Array.from(seen.values());
    const progress = {
      status: stoppedReason === "end_of_list" ? "completed" : "stopped",
      stoppedReason,
      matchedPattern,
      collectedCount: accounts.length,
      remainingCount: remaining.length,
      scrollCount,
      maxAccounts,
      updatedAt: new Date().toISOString(),
    };

    const result = { accounts, remaining, progress };
    if (typeof opts.onComplete === "function") {
      opts.onComplete(result);
    }
    if (autoDownload) {
      downloadJsonFile("following.json", accounts);
      if (remaining.length > 0) {
        downloadJsonFile("remaining.json", remaining);
      }
      if (progress.status === "stopped") {
        downloadJsonFile("progress.json", progress);
      }
    }
    return result;
  }

  const api = {
    DEFAULT_CONFIG,
    randomInt,
    normalizeHandle,
    detectStopPattern,
    readChromeText,
    parseCardLines,
    deduplicateAccounts,
    extractAccountsFromDocument,
    extractAccountsFromHtml,
    runExtraction,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.ComiketExtractFollowing = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
