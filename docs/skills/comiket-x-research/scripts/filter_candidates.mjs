#!/usr/bin/env node
/**
 * Comiket Planner M19 — Local Rule-Based Following Candidate Filter & CSV Builder
 *
 * Reuses M18's `static/core/booth_text_parser.js` (or bundled `./lib/booth_text_parser.js`
 * when run from a downloaded Skill zip) with zero AI token usage and zero network calls.
 *
 * Usage:
 *   node filter_candidates.mjs following.json \
 *     --out candidates.json \
 *     --csv comiket-import/booths.csv \
 *     --remaining remaining.json \
 *     --progress progress.json \
 *     --event C109
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const require = createRequire(import.meta.url);

export const DEFAULT_SAFETY_CONFIG = Object.freeze({
  scrollDelayMs: Object.freeze([3000, 6000]),
  maxAccounts: 2000,
  profileDelayMs: Object.freeze([8000, 15000]),
  profilePauseEvery: 20,
  profilePauseMs: Object.freeze([60000, 120000]),
  maxProfiles: 150,
  stopPatterns: Object.freeze([
    "Rate limit",
    "Something went wrong",
    "Try again",
    "認証",
    "制限",
  ]),
});

export const CORE_CSV_FIELDS = Object.freeze([
  "day", "priority", "artist", "handle", "circle", "booth",
  "is_wall", "is_r18", "menu_ready", "venue_only",
  "genre", "characters", "budget", "budget_confirmed",
  "notes", "memo", "links",
]);

function resolveFirstExisting(candidates) {
  for (const p of candidates) {
    if (fs.existsSync(p)) return p;
  }
  return null;
}

export function loadParserAndConfig(customConfig) {
  const repoRoot = path.resolve(__dirname, "../../../..");
  const coordsPath = resolveFirstExisting([
    path.join(repoRoot, "static/core/coords.js"),
    path.join(__dirname, "lib/coords.js"),
  ]);
  const parserPath = resolveFirstExisting([
    path.join(repoRoot, "static/core/booth_text_parser.js"),
    path.join(__dirname, "lib/booth_text_parser.js"),
  ]);
  if (!coordsPath || !parserPath) {
    throw new Error("Unable to locate M18 booth_text_parser.js / coords.js");
  }

  const coords = require(coordsPath);
  const parser = require(parserPath);

  let config = customConfig;
  if (!config) {
    const cfgPath = resolveFirstExisting([
      path.join(repoRoot, "data/event_config.json"),
      path.join(__dirname, "data/event_config.json"),
    ]);
    config = cfgPath
      ? JSON.parse(fs.readFileSync(cfgPath, "utf8"))
      : {
          event_code: "C109",
          days: [
            { day: 1, date: "2026-12-29", label: "1日目 12/29" },
            { day: 2, date: "2026-12-30", label: "2日目 12/30" },
            { day: 3, date: "2026-12-31", label: "3日目 12/31" },
          ],
        };
  }

  const eventCode = String(config.event_code || "C109").trim().toUpperCase();
  const cellsPath = resolveFirstExisting([
    path.join(repoRoot, `data/booth_cells_${eventCode}.json`),
    path.join(__dirname, `data/booth_cells_${eventCode}.json`),
  ]);
  if (cellsPath && !config.booth_cells) {
    const cellsJson = JSON.parse(fs.readFileSync(cellsPath, "utf8"));
    coords.setBoothCells(cellsJson, eventCode);
  }

  return { coords, parser, config };
}

function normalizeHandle(raw) {
  if (!raw) return "";
  const cleaned = String(raw).trim().replace(/^@+/, "");
  return cleaned ? `@${cleaned}` : "";
}

/**
 * Checks whether displayName + bio contains Comiket / target event / booth signals.
 */
export function hasCandidateSignal(text, parsed, eventCode) {
  if (parsed && (parsed.booth || parsed.day !== null)) return true;
  const code = String(eventCode || "C109").trim().toUpperCase();
  const escapedCode = code.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const eventSignalRe = new RegExp(
    `${escapedCode}|C10\\d|C11\\d|冬コミ|夏コミ|コミケ|コミックマーケット|[123一二三]日目|DAY\\s*[123]|[東西南]\\s*[1-7]\\s*[ア-ンあ-んA-Z]|スペース|お品書き|新刊`,
    "i"
  );
  return eventSignalRe.test(String(text || ""));
}

/**
 * Determine human-readable Chinese source note based on parsed line numbers.
 */
function inferSourceNote(displayNameLines, bioLines, parsed, hasPinnedText) {
  const boothLine = parsed && parsed.sources ? parsed.sources.booth : undefined;
  const dayLine = parsed && parsed.sources ? parsed.sources.day : undefined;
  const primaryLine = boothLine !== undefined ? boothLine : dayLine;

  if (primaryLine === undefined) {
    return hasPinnedText ? "来自置顶" : "来自简介";
  }
  if (primaryLine <= displayNameLines) return "来自昵称";
  if (primaryLine <= displayNameLines + bioLines) return "来自简介";
  return "来自置顶";
}

/**
 * Classify a single account record using M18 `parseBoothText`.
 * Returns `null` if the account has no Comiket candidate signal.
 */
export function classifyAccount(account, config, deps) {
  const { parser, config: resolvedCfg } = deps || loadParserAndConfig(config);
  const cfg = config || resolvedCfg;
  const displayName = String((account && (account.displayName || account.name)) || "").trim();
  const bio = String((account && account.bio) || "").trim();
  const pinnedText = String((account && (account.pinnedText || account.profileText)) || "").trim();
  const handle = normalizeHandle(account && account.handle);

  const nameLines = displayName ? displayName.split(/\r\n?|\n/).length : 1;
  const bioLines = bio ? bio.split(/\r\n?|\n/).length : 0;

  const segments = [displayName];
  if (bio) segments.push(bio);
  if (pinnedText) segments.push(pinnedText);
  const combinedText = segments.join("\n");

  const parsed = parser.parseBoothText(combinedText, cfg);
  if (!parsed.handle && handle) {
    parsed.handle = handle;
  }

  if (!hasCandidateSignal(combinedText, parsed, cfg.event_code)) {
    return null;
  }

  const isConfirmed = parsed.day !== null && parsed.booth !== null;
  const sourceNote = inferSourceNote(nameLines, bioLines, parsed, Boolean(pinnedText));

  return {
    handle: handle || parsed.handle || "",
    name: parsed.artist || displayName || handle.replace(/^@/, ""),
    displayName,
    circle: parsed.circle || "",
    status: isConfirmed ? "confirmed" : "needs_profile",
    sourceNote,
    followers: account && Number.isFinite(Number(account.followers)) ? Number(account.followers) : null,
    parsed,
  };
}

/**
 * Filter a following list with M19 safety caps:
 * - Processes at most `maxAccounts` (default 2,000) following accounts
 * - Caps `needs_profile` deep-dive queue at `maxProfiles` (default 150)
 * - Places any overflow accounts into `remaining` for next-day continuation
 */
export function filterFollowing(accounts, options) {
  const opts = options || {};
  const maxAccounts = Number.isFinite(Number(opts.maxAccounts)) && Number(opts.maxAccounts) > 0
    ? Number(opts.maxAccounts)
    : DEFAULT_SAFETY_CONFIG.maxAccounts;
  const maxProfiles = Number.isFinite(Number(opts.maxProfiles)) && Number(opts.maxProfiles) > 0
    ? Number(opts.maxProfiles)
    : DEFAULT_SAFETY_CONFIG.maxProfiles;
  const allowedDays = Array.isArray(opts.days) && opts.days.length
    ? new Set(opts.days.map(Number))
    : null;

  const deps = loadParserAndConfig(opts.config);
  const cfg = opts.config || deps.config;

  const list = Array.isArray(accounts) ? accounts : [];
  const withinAccountCap = list.slice(0, maxAccounts);
  const remainingAccounts = list.slice(maxAccounts);

  const candidates = [];
  const confirmed = [];
  const needsProfile = [];
  const deferredProfiles = [];

  for (const acc of withinAccountCap) {
    const item = classifyAccount(acc, cfg, deps);
    if (!item) continue;

    if (item.status === "confirmed") {
      if (allowedDays && !allowedDays.has(Number(item.parsed.day))) {
        continue;
      }
      confirmed.push(item);
      candidates.push(item);
    } else {
      if (needsProfile.length < maxProfiles) {
        needsProfile.push(item);
        candidates.push(item);
      } else {
        deferredProfiles.push(acc);
      }
    }
  }

  const remaining = [...deferredProfiles, ...remainingAccounts];

  return {
    candidates,
    confirmed,
    needsProfile,
    remaining,
    stats: {
      totalInput: list.length,
      processedAccounts: withinAccountCap.length,
      confirmedCount: confirmed.length,
      needsProfileCount: needsProfile.length,
      remainingCount: remaining.length,
      maxAccounts,
      maxProfiles,
      eventCode: cfg.event_code || "C109",
    },
  };
}

function isSafeHttpUrl(url) {
  return /^https?:\/\/[^\s"'<>]+$/i.test(String(url || "").trim());
}

function escapeCsvCell(value, options) {
  let str = value === null || value === undefined ? "" : String(value);
  // Prevent CSV formula injection (=, +, -, @ except handle column)
  const allowLeadingAt = Boolean(options && options.allowLeadingAt);
  if (/^[=+\-]/.test(str) || (!allowLeadingAt && str.startsWith("@"))) {
    str = `'${str}`;
  }
  if (/[",\r\n]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export function estimatePriority(candidate, resolvedCoords) {
  const tier = resolvedCoords && resolvedCoords.booth_tier ? String(resolvedCoords.booth_tier) : "";
  const isWall = Boolean(resolvedCoords && resolvedCoords.is_wall) || tier === "shutter" || tier === "wall";
  const followers = candidate && Number.isFinite(Number(candidate.followers)) ? Number(candidate.followers) : 0;

  if (tier === "shutter" || (isWall && followers >= 50000)) return "S";
  if (isWall || tier === "corner" || followers >= 30000) return "A";
  return "B";
}

/**
 * Generate RFC 4180 UTF-8 CSV matching `backend/db.py` `CSV_FIELDS` (17 core columns).
 * Unknown heat/budget fields are left empty so M16 default rules apply on import.
 */
export function generateBoothsCsv(confirmedCandidates, options) {
  const opts = options || {};
  const deps = loadParserAndConfig(opts.config);
  const cfg = opts.config || deps.config;

  const lines = [CORE_CSV_FIELDS.join(",")];

  for (const item of confirmedCandidates || []) {
    if (!item || !item.parsed || !item.parsed.booth || item.parsed.day === null) continue;
    const p = item.parsed;
    const resolved = deps.coords.resolveBoothCoords(p.booth, cfg);
    const isWall = Boolean(resolved && resolved.is_wall);
    const priority = item.priority || estimatePriority(item, resolved);

    const safeLinks = [];
    for (const rawUrl of p.links || []) {
      if (isSafeHttpUrl(rawUrl)) {
        safeLinks.push(`告知|${rawUrl}`);
      }
    }
    if (safeLinks.length === 0 && item.handle && /^@[A-Za-z0-9_]{1,15}$/.test(item.handle)) {
      safeLinks.push(`主页|https://x.com/${item.handle.slice(1)}`);
    }

    const row = {
      day: String(p.day),
      priority,
      artist: item.name || p.artist || item.displayName || "",
      handle: item.handle || p.handle || "",
      circle: item.circle || p.circle || "",
      booth: p.booth,
      is_wall: isWall ? "true" : "false",
      is_r18: item.is_r18 ? "true" : "false",
      menu_ready: item.menu_ready ? "true" : "false",
      venue_only: item.venue_only ? "true" : "false",
      genre: item.genre || "",
      characters: item.characters || "",
      budget: item.budget !== undefined && item.budget !== null ? String(item.budget) : "",
      budget_confirmed: item.budget_confirmed ? "true" : "false",
      notes: item.notes || item.sourceNote || "来自简介",
      memo: item.memo || "",
      links: safeLinks.join(" ; "),
    };

    const csvLine = CORE_CSV_FIELDS.map((field) =>
      escapeCsvCell(row[field], { allowLeadingAt: field === "handle" })
    ).join(",");
    lines.push(csvLine);
  }

  return lines.join("\n") + "\n";
}

function parseCliArgs(argv) {
  const args = {
    input: null,
    out: "candidates.json",
    csv: null,
    remaining: "remaining.json",
    progress: "progress.json",
    event: null,
    days: null,
  };
  for (let i = 0; i < argv.length; i++) {
    const token = argv[i];
    if (token === "--out" && argv[i + 1]) {
      args.out = argv[++i];
    } else if (token === "--csv" && argv[i + 1]) {
      args.csv = argv[++i];
    } else if (token === "--remaining" && argv[i + 1]) {
      args.remaining = argv[++i];
    } else if (token === "--progress" && argv[i + 1]) {
      args.progress = argv[++i];
    } else if (token === "--event" && argv[i + 1]) {
      args.event = argv[++i];
    } else if (token === "--days" && argv[i + 1]) {
      args.days = argv[++i].split(",").map((s) => Number(s.trim())).filter(Number.isFinite);
    } else if (!token.startsWith("--") && !args.input) {
      args.input = token;
    }
  }
  return args;
}

function runCli() {
  const args = parseCliArgs(process.argv.slice(2));
  if (!args.input) {
    console.error("Usage: node filter_candidates.mjs <following.json> [--out candidates.json] [--csv comiket-import/booths.csv] [--remaining remaining.json] [--progress progress.json]");
    process.exit(1);
  }

  const raw = JSON.parse(fs.readFileSync(args.input, "utf8"));
  const accounts = Array.isArray(raw) ? raw : (Array.isArray(raw.accounts) ? raw.accounts : []);
  const { config } = loadParserAndConfig();
  const effectiveCfg = args.event ? { ...config, event_code: args.event } : config;

  const result = filterFollowing(accounts, {
    config: effectiveCfg,
    days: args.days,
  });

  fs.mkdirSync(path.dirname(path.resolve(args.out)), { recursive: true });
  fs.writeFileSync(args.out, JSON.stringify(result.candidates, null, 2), "utf8");

  if (result.remaining.length > 0 && args.remaining) {
    fs.mkdirSync(path.dirname(path.resolve(args.remaining)), { recursive: true });
    fs.writeFileSync(args.remaining, JSON.stringify(result.remaining, null, 2), "utf8");
  }

  if (args.progress) {
    fs.mkdirSync(path.dirname(path.resolve(args.progress)), { recursive: true });
    fs.writeFileSync(
      args.progress,
      JSON.stringify(
        {
          status: result.remaining.length > 0 ? "partial" : "filtered",
          ...result.stats,
          updatedAt: new Date().toISOString(),
        },
        null,
        2
      ),
      "utf8"
    );
  }

  if (args.csv) {
    const csvText = generateBoothsCsv(result.confirmed, { config: effectiveCfg });
    fs.mkdirSync(path.dirname(path.resolve(args.csv)), { recursive: true });
    fs.writeFileSync(args.csv, csvText, "utf8");
  }

  console.log(JSON.stringify(result.stats));
}

function isDirectRun() {
  if (!process.argv[1]) return false;
  try {
    return fs.realpathSync(process.argv[1]) === fs.realpathSync(__filename);
  } catch {
    return path.resolve(process.argv[1]) === __filename;
  }
}

if (isDirectRun()) {
  runCli();
}
