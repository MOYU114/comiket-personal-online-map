(function (root) {
  "use strict";

  const GSHEET_STORAGE_KEY = "comiket.native.gsheet_url";

  function googleSheetCsvUrl(raw) {
    const trimmed = String(raw || "").trim();
    if (!trimmed) {
      throw new Error("请先粘贴 Google Sheets 分享链接或表格 ID");
    }
    if (/^[A-Za-z0-9_-]{20,128}$/.test(trimmed)) {
      return `https://docs.google.com/spreadsheets/d/${trimmed}/export?format=csv`;
    }
    let parsed;
    try {
      parsed = new URL(trimmed);
    } catch {
      throw new Error("请输入有效的 Google Sheets 分享链接或表格 ID（仅支持 docs.google.com）");
    }
    if (parsed.protocol !== "https:" || parsed.hostname !== "docs.google.com") {
      throw new Error("仅支持 https://docs.google.com/spreadsheets/... 链接或表格 ID");
    }
    const idMatch = /^\/spreadsheets\/d\/([A-Za-z0-9_-]{20,128})(?:\/|$)/.exec(parsed.pathname);
    if (!idMatch) {
      throw new Error("未在链接中找到有效的 Google 表格 ID");
    }
    let gid = parsed.searchParams.get("gid") || "";
    if (!gid && parsed.hash) {
      const hashMatch = /(?:^|[#&])gid=(\d+)/.exec(parsed.hash);
      if (hashMatch) gid = hashMatch[1];
    }
    const safeGid = /^\d+$/.test(gid) ? `&gid=${gid}` : "";
    return `https://docs.google.com/spreadsheets/d/${idMatch[1]}/export?format=csv${safeGid}`;
  }

  function assertCsvPayload(text) {
    const body = String(text || "");
    const head = body.trimStart().slice(0, 256).toLowerCase();
    if (!head) {
      throw new Error("拉取到的表格内容为空，请检查表格或工作表 GID");
    }
    if (head.startsWith("<!doctype") || head.startsWith("<html") || body.includes("accounts.google.com/ServiceLogin")) {
      throw new Error("表格未开启公开读取权限：请在 Google 表格右上角「共享」设为「知道链接的人可查看」，或导出本地 CSV 后用「导入 CSV」导入。");
    }
    return body;
  }

  async function fetchGoogleSheetCsv(rawUrl, options = {}) {
    const url = googleSheetCsvUrl(rawUrl);
    const capHttp = options.capHttp || (root.Capacitor && root.Capacitor.Plugins && root.Capacitor.Plugins.CapacitorHttp);
    if (capHttp && typeof capHttp.get === "function") {
      const res = await capHttp.get({
        url,
        responseType: "text",
        headers: { Accept: "text/csv,text/plain,*/*" },
      });
      const status = Number(res && res.status);
      if (status === 401 || status === 403) {
        throw new Error("无权限读取该表格：请在 Google 表格右上角「共享」中设为「知道链接的人可查看」");
      }
      if (!status || status < 200 || status >= 300) {
        throw new Error(`拉取 Google 表格失败（HTTP ${status || "未知"}）`);
      }
      const data = typeof res.data === "string" ? res.data : String(res.data || "");
      return assertCsvPayload(data);
    }
    const fetchFn = options.fetchFn || (typeof fetch === "function" ? fetch : null);
    if (!fetchFn) throw new Error("当前环境不支持网络请求，请改用本地 CSV 导入");
    const res = await fetchFn(url, { headers: { Accept: "text/csv,text/plain,*/*" } });
    if (res.status === 401 || res.status === 403) {
      throw new Error("无权限读取该表格：请在 Google 表格右上角「共享」中设为「知道链接的人可查看」");
    }
    if (!res.ok) {
      throw new Error(`拉取 Google 表格失败（HTTP ${res.status}）`);
    }
    return assertCsvPayload(await res.text());
  }

  async function exportNativeCsv(provider, options = {}) {
    const rawCsv = await provider.exportCsvText();
    const csv = rawCsv.startsWith("\uFEFF") ? rawCsv : `\uFEFF${rawCsv}`;
    const filename = `comiket-booths-${new Date().toISOString().slice(0, 10)}.csv`;
    const cap = options.cap || root.Capacitor;
    const fsPlugin = cap && cap.Plugins && cap.Plugins.Filesystem;
    const sharePlugin = cap && cap.Plugins && cap.Plugins.Share;
    const toast = options.toast || (() => {});

    if (fsPlugin && typeof fsPlugin.writeFile === "function" && sharePlugin && typeof sharePlugin.share === "function") {
      await fsPlugin.writeFile({
        path: filename,
        data: csv,
        directory: "CACHE",
        encoding: "utf8",
      });
      const uriRes = typeof fsPlugin.getUri === "function"
        ? await fsPlugin.getUri({ path: filename, directory: "CACHE" })
        : null;
      const fileUrl = uriRes && uriRes.uri ? uriRes.uri : filename;
      await sharePlugin.share({
        title: "导出 Comiket 清单 CSV",
        url: fileUrl,
        dialogTitle: "保存或分享 Comiket CSV",
      });
      toast("✅ 已生成 CSV，请选择保存或分享位置");
      return { mode: "share", filename, url: fileUrl };
    }

    const doc = options.doc || (typeof document !== "undefined" ? document : null);
    const URLApi = options.URL || (typeof URL !== "undefined" ? URL : null);
    if (doc && URLApi && typeof URLApi.createObjectURL === "function") {
      const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
      const blobUrl = URLApi.createObjectURL(blob);
      const link = doc.createElement("a");
      link.href = blobUrl;
      link.download = filename;
      link.style.display = "none";
      doc.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URLApi.revokeObjectURL(blobUrl), 3000);
      toast(`✅ 已导出 ${filename}`);
      return { mode: "blob", filename };
    }
    throw new Error("当前环境无法保存 CSV 文件");
  }

  function ensureNativeSheetModal(provider, hooks) {
    const doc = hooks.doc || document;
    let backdrop = doc.getElementById("nativeSheetModalBackdrop");
    if (backdrop) return backdrop;

    backdrop = doc.createElement("div");
    backdrop.id = "nativeSheetModalBackdrop";
    backdrop.className = "modal-backdrop";

    const modal = doc.createElement("div");
    modal.className = "modal";
    modal.style.width = "min(520px, 94vw)";
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    modal.setAttribute("aria-labelledby", "nativeSheetModalTitle");

    const head = doc.createElement("div");
    head.className = "modal-head";
    const title = doc.createElement("span");
    title.id = "nativeSheetModalTitle";
    title.textContent = "☁️ 从 Google 表格导入（免登录）";
    const closeBtn = doc.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "pop-close";
    closeBtn.setAttribute("aria-label", "关闭");
    closeBtn.textContent = "×";
    head.append(title, closeBtn);

    const body = doc.createElement("div");
    body.className = "modal-body";
    const tip = doc.createElement("p");
    tip.style.cssText = "font-size:12.5px;color:var(--muted);margin:0 0 10px;line-height:1.55;";
    tip.textContent = "手机离线版无需登录账号。在网页端同步到 Google 表格后，将表格设为「知道链接的人可查看」，粘贴链接即可一键拉取最新清单（也可直接用本地 CSV 导入）。";

    const label = doc.createElement("label");
    label.htmlFor = "nativeSheetUrlInput";
    label.style.cssText = "display:block;font-size:12px;font-weight:700;margin-bottom:4px;";
    label.textContent = "Google Sheets 分享链接或表格 ID";

    const input = doc.createElement("input");
    input.id = "nativeSheetUrlInput";
    input.type = "url";
    input.placeholder = "https://docs.google.com/spreadsheets/d/.../edit#gid=0";
    input.style.cssText = "width:100%;box-sizing:border-box;padding:9px 10px;border:1px solid var(--border);border-radius:8px;font-size:13px;";
    try {
      input.value = localStorage.getItem(GSHEET_STORAGE_KEY) || "";
    } catch { /* ignore */ }

    const status = doc.createElement("div");
    status.id = "nativeSheetStatus";
    status.className = "x-status";
    status.style.marginTop = "10px";

    body.append(tip, label, input, status);

    const foot = doc.createElement("div");
    foot.className = "modal-foot";
    foot.style.cssText = "justify-content:space-between;flex-wrap:wrap;gap:8px;";

    const localCsvBtn = doc.createElement("button");
    localCsvBtn.type = "button";
    localCsvBtn.className = "btn btn-sm";
    localCsvBtn.textContent = "📤 改用本地 CSV";

    const rightGroup = doc.createElement("div");
    rightGroup.style.cssText = "display:flex;gap:8px;flex-wrap:wrap;";
    const mergeBtn = doc.createElement("button");
    mergeBtn.type = "button";
    mergeBtn.className = "btn btn-primary";
    mergeBtn.textContent = "⬇️ 拉取并合并";
    const replaceBtn = doc.createElement("button");
    replaceBtn.type = "button";
    replaceBtn.className = "btn btn-danger";
    replaceBtn.textContent = "🔄 拉取并覆盖";
    rightGroup.append(mergeBtn, replaceBtn);
    foot.append(localCsvBtn, rightGroup);

    modal.append(head, body, foot);
    backdrop.append(modal);
    doc.body.appendChild(backdrop);

    function setStatus(msg, tone) {
      status.textContent = msg || "";
      status.className = "x-status" + (tone ? " " + tone : "");
    }
    function closeModal() {
      backdrop.classList.remove("open");
      setStatus("");
    }
    closeBtn.addEventListener("click", closeModal);
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) closeModal();
    });
    localCsvBtn.addEventListener("click", () => {
      closeModal();
      doc.getElementById("btnImportCsv")?.click();
    });

    async function runPull(replace) {
      const rawUrl = input.value.trim();
      if (replace && typeof confirm === "function" && !confirm("覆盖导入将清空手机本机已有的全部摊位并替换为 Google 表格内容，确定继续吗？")) {
        return;
      }
      mergeBtn.disabled = true;
      replaceBtn.disabled = true;
      setStatus("正在从 Google 表格拉取最新清单...");
      try {
        const csvText = await fetchGoogleSheetCsv(rawUrl, hooks);
        const preview = await provider.previewCsv(csvText);
        const rows = (preview && preview.rows) || [];
        if (!rows.length) {
          throw new Error("表格中没有可导入的摊位行");
        }
        const validRows = rows.filter(r => r.day && (r.artist || r.circle || r.booth));
        if (!validRows.length) {
          throw new Error("未能识别有效日程或展位，请确认表格包含「日期 / 展位 / 画师」列");
        }
        const colorMap = preview.colors && preview.colors.length ? preview.color_map : undefined;
        const imported = await provider.importRows(validRows, { colorMap, replace });
        try {
          localStorage.setItem(GSHEET_STORAGE_KEY, rawUrl);
        } catch { /* ignore */ }
        if (typeof hooks.reload === "function") await hooks.reload();
        const count = (imported && imported.count != null) ? imported.count : validRows.length;
        closeModal();
        if (typeof hooks.toast === "function") {
          hooks.toast(`✅ 已从 Google 表格导入（${replace ? "覆盖后共" : "合并后共"} ${count} 条）`);
        }
      } catch (err) {
        setStatus((err && err.message) || "拉取失败，请改用本地 CSV 导入", "err");
      } finally {
        mergeBtn.disabled = false;
        replaceBtn.disabled = false;
      }
    }

    mergeBtn.addEventListener("click", () => runPull(false));
    replaceBtn.addEventListener("click", () => runPull(true));
    return backdrop;
  }

  function connect(provider, hooks = {}) {
    const doc = hooks.doc || (typeof document !== "undefined" ? document : null);
    const toast = hooks.toast || ((msg) => {
      if (typeof root.showToast === "function") root.showToast(msg);
    });
    const resolvedHooks = { ...hooks, doc, toast };

    if (doc && typeof doc.querySelectorAll === "function") {
      const byId = (id) => (typeof doc.getElementById === "function" ? doc.getElementById(id) : null);
      // Offline companion APK needs no account login or server-only PDF/heat tools: hide them cleanly.
      const hiddenIds = ["btnLogout", "btnPasswordModal", "btnExportPdf", "btnRefreshHeat"];
      for (const id of hiddenIds) {
        for (const el of doc.querySelectorAll(`#${id}, [data-drawer-trigger="${id}"]`)) {
          el.disabled = true;
          el.hidden = true;
          if (el.style) el.style.display = "none";
        }
      }
      const accountSection = byId("mobileDrawerAccountActions");
      if (accountSection) {
        accountSection.hidden = true;
        if (accountSection.style) accountSection.style.display = "none";
      }

      // Repurpose cloud sync button into login-free Google Sheets CSV pull.
      const cloudBtn = byId("btnCloudSync");
      for (const el of doc.querySelectorAll('#btnCloudSync, [data-drawer-trigger="btnCloudSync"]')) {
        el.disabled = false;
        el.textContent = "☁️ 从 Google 表格导入";
      }
      if (cloudBtn) {
        cloudBtn.onclick = () => {
          const backdrop = ensureNativeSheetModal(provider, resolvedHooks);
          backdrop.classList.add("open");
        };
      }

      // Wire CSV export links to native SQLite CSV export + Android Share sheet.
      for (const link of doc.querySelectorAll('a[href="/api/export/csv"]')) {
        if (typeof link.addEventListener === "function") {
          link.addEventListener("click", async (event) => {
            event.preventDefault();
            try {
              await exportNativeCsv(provider, resolvedHooks);
            } catch (err) {
              toast("导出 CSV 失败：" + ((err && err.message) || String(err)));
            }
          });
        }
      }
    }

    return async (url, options = {}) => {
      const [path, query] = url.split("?");
      const body = options.body ? JSON.parse(options.body) : {};
      const method = options.method || "GET";
      switch (path) {
        case "/api/config": return provider.loadConfig();
        case "/api/auth/me": return { authenticated: true, user: { id: "local", display_name: "本机离线" } };
        case "/api/nav-graph": return root.__COMIKET_NAV_GRAPH__ || {};
        case "/api/booth-cells": return provider.loadBoothCells(new URLSearchParams(query).get("map_id") || "");
        case "/api/coords/resolve": return { resolved: root.ComiketCoords.resolveBoothCoords(body.booth, await provider.loadConfig()) };
        case "/api/settings/planner":
          if (method === "GET") return provider.getPlannerWeights();
          return body.preview ? provider.previewPlannerWeights(body.weights, {
            day: body.day, mode: body.mode, ticketType: body.ticket,
          }) : provider.savePlannerWeights(body.weights);
        case "/api/booths":
          if (method === "GET") {
            if (new URLSearchParams(query).get("scope") === "unassigned") return { booths: await provider.listUnassignedBooths() };
            return provider.listBoothsWithStatus();
          }
          return provider.upsertBooth(body, { forceNew: body.force_new });
        case "/api/booths/confirm-event":
          if (method !== "POST") throw new Error("请明确确认旧清单所属届次");
          return provider.confirmBoothEvent(body);
        case "/api/booths/batch": return { booths: await provider.batchUpdateBooths(body.action, body.day, body) };
        case "/api/booths/import-preview": return provider.previewCsv(body.csv_text, body.column_map);
        case "/api/booths/import-csv": return provider.importRows(body.rows, { colorMap: body.color_map, replace: body.replace });
      }
      if (path.startsWith("/api/booths/")) {
        const id = decodeURIComponent(path.slice("/api/booths/".length));
        if (method === "DELETE") return provider.deleteBooth(id);
        if (method === "PATCH") return provider.patchBooth(id, body);
      }
      throw new Error("离线模式不支持此联网操作");
    };
  }

  const api = { connect, googleSheetCsvUrl, fetchGoogleSheetCsv, exportNativeCsv };
  root.ComiketRouteNative = api;
  if (typeof module === "object" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
