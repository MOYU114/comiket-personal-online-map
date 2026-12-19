(function (root) {
  "use strict";

  function connect(provider) {
    const unavailable = ["btnLogout", "btnPasswordModal", "btnExportPdf", "btnCloudSync", "btnRefreshHeat"];
    for (const id of unavailable) {
      for (const button of document.querySelectorAll(`#${id}, [data-drawer-trigger="${id}"]`)) button.disabled = true;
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
            day: body.day, mode: body.mode, entryId: body.entry, ticketType: body.ticket,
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

  root.ComiketRouteNative = { connect };
})(window);
