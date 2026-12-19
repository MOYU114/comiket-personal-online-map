(function (root) {
  "use strict";

  const W = 1800;
  const H = 1270;
  const SVG_NS = "http://www.w3.org/2000/svg";
  const BLOCK_PALETTE = [
    { fill: "#e11d48", stroke: "#be123c" },
    { fill: "#d97706", stroke: "#b45309" },
    { fill: "#0284c7", stroke: "#0369a1" },
    { fill: "#7c3aed", stroke: "#6d28d9" },
    { fill: "#059669", stroke: "#047857" },
    { fill: "#db2777", stroke: "#9d174d" },
  ];
  let active = null;

  function escapeAttr(value) {
    return String(value ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }
  const samePair = (a, b) => Array.isArray(a) && Array.isArray(b) && a[0] === b[0] && a[1] === b[1];
  const toWorld = point => ({ x: Number(point.x) / 100 * W, y: Number(point.y) / 100 * H });

  function create(options) {
    const manual = root.ComiketManualRouteEditor;
    const { ui, provider, render, toast, getRoute, getState, getSelectedPair, getWaypointsFor, selectLeg, commitPath, deleteWaypoint, mapStageWrap } = options;
    const currentConfig = () => ui.config || options.config || null;
    const cache = { cells: new Map(), loading: new Set() };
    const drag = { current: null, preview: null };

    function mapIdOf() { return ui.mapId; }

    function navGraph() {
      return root.__COMIKET_NAV_GRAPH__ || currentConfig()?.nav_graph || null;
    }

    function lanesFor(mapId) {
      const graph = navGraph();
      if (graph) {
        const lanes = manual.lanesFromNavGraph(graph, mapId);
        if (lanes.length) return lanes;
      }
      return manual.lanesFromConfig(currentConfig(), mapId);
    }

    function ensureCells(mapId) {
      if (!mapId || mapId === "overview") return null;
      if (cache.cells.has(mapId)) return cache.cells.get(mapId);
      if (cache.loading.has(mapId) || typeof provider?.loadBoothCells !== "function") return null;
      cache.loading.add(mapId);
      Promise.resolve(provider.loadBoothCells(mapId)).then(data => {
        const cellsMap = (data && data.cells) || {};
        const list = Object.values(cellsMap).filter(cell => !cell.map_id || cell.map_id === mapId);
        const blocks = manual.computeBlocks(list);
        const separators = manual.blockSeparators(blocks);
        cache.cells.set(mapId, { cellsMap, list, blocks, separators });
        cache.loading.delete(mapId);
        if (ui.editingRoute || ui.showCellGrid) render();
      }).catch(() => {
        cache.loading.delete(mapId);
      });
      return null;
    }

    function clientPointToMapPct(clientX, clientY) {
      if (!mapStageWrap || typeof mapStageWrap.getBoundingClientRect !== "function") return null;
      const rect = mapStageWrap.getBoundingClientRect();
      if (!rect.width || !rect.height) return null;
      const win = typeof window !== "undefined" ? window : root;
      let world;
      if (win.MapViewport && typeof win.MapViewport.screenToWorld === "function") {
        world = win.MapViewport.screenToWorld(clientX - rect.left, clientY - rect.top);
      } else {
        world = { x: (clientX - rect.left) / rect.width * W, y: (clientY - rect.top) / rect.height * H };
      }
      return { x: world.x / W * 100, y: world.y / H * 100 };
    }

    function snapOptions(mapId) {
      const info = cache.cells.get(mapId);
      let tolerance = 3.2;
      if (mapStageWrap && typeof mapStageWrap.getBoundingClientRect === "function") {
        const rect = mapStageWrap.getBoundingClientRect();
        if (rect.width > 0) tolerance = Math.max(2.5, Math.min(5.5, 22 / rect.width * 100));
      }
      return {
        lanes: lanesFor(mapId),
        cells: info ? info.list : null,
        navGraph: navGraph(),
        tolerance,
      };
    }

    function pathPoints(route, pair) {
      if (!route || !Array.isArray(pair)) return null;
      const steps = route.steps || [];
      const index = steps.findIndex(step => step.booth_id === pair[1]);
      if (index < 0) return null;
      const saved = (route.manual_paths || []).find(path => samePair(path.pair, pair));
      if (saved && Array.isArray(saved.pts) && saved.pts.length >= 2) return saved.pts;
      const pts = steps[index].corridor_pts;
      return Array.isArray(pts) && pts.length >= 2 ? pts : null;
    }

    function waypointsOf(route, pair) {
      if (typeof getWaypointsFor === "function") return getWaypointsFor(route, pair) || [];
      const saved = (route?.manual_paths || []).find(path => samePair(path.pair, pair));
      return saved && Array.isArray(saved.waypoints) ? saved.waypoints : [];
    }

    function lockedPair(route, pair) {
      return (route?.edit?.locks || []).some(lock => samePair(lock, pair));
    }

    function startDrag(event, mode, pair, index) {
      if (drag.current) return;
      const route = getRoute();
      if (!route || !pair) return;
      if (lockedPair(route, pair)) {
        selectLeg?.(pair);
        toast?.("这段 A → B 已锁定，请先解锁路径");
        return;
      }
      const pts = pathPoints(route, pair);
      if (!pts) return;
      const waypoints = waypointsOf(route, pair).map(point => ({ x: Number(point.x), y: Number(point.y), axis: point.axis }));
      drag.current = {
        pointerId: event.pointerId, mode, pair: pair.slice(), index,
        startClient: { x: event.clientX, y: event.clientY },
        start: { x: Number(pts[0].x), y: Number(pts[0].y) },
        end: { x: Number(pts[pts.length - 1].x), y: Number(pts[pts.length - 1].y) },
        waypoints, pts: pts.map(point => ({ x: Number(point.x), y: Number(point.y) })),
        moved: false, mapId: mapIdOf(),
      };
      try { mapStageWrap.setPointerCapture?.(event.pointerId); } catch (_) {}
    }

    function updateDrag(event) {
      const current = drag.current;
      if (!current || event.pointerId !== current.pointerId) return;
      const point = clientPointToMapPct(event.clientX, event.clientY);
      if (!point) return;
      const opts = snapOptions(current.mapId);
      if (current.mode === "add-pending") {
        if (Math.hypot(event.clientX - current.startClient.x, event.clientY - current.startClient.y) < 5) return;
        const result = manual.addWaypoint(current.start, current.waypoints, current.end, point, currentConfig(), current.mapId, opts);
        if (!result?.pts) return;
        current.mode = "add";
        current.index = result.index;
        current.waypoints = result.waypoints;
        current.pts = result.pts;
        current.moved = true;
        current.snapped = result.snapped;
      } else if (current.mode === "add" || current.mode === "move") {
        const result = manual.moveWaypoint(current.start, current.waypoints, current.end, current.index, point, currentConfig(), current.mapId, opts);
        if (result?.pts) {
          current.waypoints = result.waypoints;
          current.pts = result.pts;
          current.snapped = result.snapped;
          current.moved = true;
        }
      }
      if (current.moved) {
        drag.preview = { pair: current.pair, pts: current.pts, snapped: current.snapped, index: current.index };
        updatePreviewDom();
      }
      event.preventDefault();
      event.stopPropagation();
    }

    function finishDrag(event) {
      const current = drag.current;
      if (!current || event.pointerId !== current.pointerId) return;
      drag.current = null;
      drag.preview = null;
      clearPreviewDom();
      try { mapStageWrap.releasePointerCapture?.(event.pointerId); } catch (_) {}
      if (event.type === "pointercancel") return;
      if (current.mode === "add-pending") {
        selectLeg?.(current.pair);
      } else if (current.moved) {
        commitPath?.(current.pair, current.pts, current.waypoints);
      }
      event.stopPropagation();
    }

    function onPointerDown(event) {
      if (!ui.editingRoute || !getState()) return;
      const target = event.target?.closest?.(".route-waypoint, .route-seg-hit, .route-seg-group");
      if (!target) return;
      if (event.button != null && event.button !== 0) return;
      const route = getRoute();
      if (!route) return;
      if (target.classList?.contains("route-waypoint")) {
        let payload = null;
        try { payload = JSON.parse(target.dataset.routeWaypoint || "null"); } catch (_) {}
        if (!payload) return;
        startDrag(event, "move", payload.pair, Number(payload.index));
        if (drag.current) {
          event.preventDefault();
          event.stopPropagation();
        }
        return;
      }
      const raw = target.dataset.routeSegment || target.closest?.("[data-route-segment]")?.dataset.routeSegment;
      if (!raw) return;
      let pair = null;
      try { pair = JSON.parse(raw); } catch (_) {}
      if (!Array.isArray(pair)) return;
      selectLeg?.(pair);
      if (lockedPair(route, pair)) {
        toast?.("这段 A → B 已锁定，请先解锁路径");
        event.preventDefault();
        event.stopPropagation();
        return;
      }
      startDrag(event, "add-pending", pair, null);
      if (drag.current) {
        event.preventDefault();
        event.stopPropagation();
      }
    }

    function onDoubleClick(event) {
      if (!ui.editingRoute || !getState()) return;
      const target = event.target?.closest?.(".route-waypoint");
      if (!target) return;
      let payload = null;
      try { payload = JSON.parse(target.dataset.routeWaypoint || "null"); } catch (_) {}
      if (!payload) return;
      deleteWaypoint?.(payload.pair, Number(payload.index));
      event.preventDefault();
      event.stopPropagation();
    }

    if (mapStageWrap && typeof mapStageWrap.addEventListener === "function") {
      mapStageWrap.addEventListener("pointerdown", onPointerDown, true);
      mapStageWrap.addEventListener("pointermove", updateDrag, true);
      mapStageWrap.addEventListener("pointerup", finishDrag, true);
      mapStageWrap.addEventListener("pointercancel", finishDrag, true);
      mapStageWrap.addEventListener("dblclick", onDoubleClick, true);
    }

    function previewMarkup() {
      const preview = drag.preview;
      if (!preview || !Array.isArray(preview.pts) || preview.pts.length < 2) return "";
      const d = preview.pts.map((point, index) => {
        const world = toWorld(point);
        return `${index === 0 ? "M" : "L"} ${world.x.toFixed(1)} ${world.y.toFixed(1)}`;
      }).join(" ");
      const last = preview.snapped || preview.pts[Math.min(preview.index ?? preview.pts.length - 2, preview.pts.length - 1)];
      const worldLast = last ? toWorld(last) : null;
      return `<path class="editor-drag-path" d="${d}" fill="none" vector-effect="non-scaling-stroke" />` +
        (worldLast ? `<circle class="editor-drag-point${preview.snapped?.snapped === false ? " is-free" : ""}" cx="${worldLast.x.toFixed(1)}" cy="${worldLast.y.toFixed(1)}" r="7" vector-effect="non-scaling-stroke" />` : "");
    }

    function clearPreviewDom() {
      const svg = document.getElementById("mapSvg");
      svg?.querySelector?.("#layerEditorDragPreview")?.remove?.();
    }

    function updatePreviewDom() {
      const svg = document.getElementById("mapSvg");
      if (!svg) return;
      let layer = svg.querySelector?.("#layerEditorDragPreview");
      if (!layer) {
        layer = document.createElementNS(SVG_NS, "g");
        layer.setAttribute("id", "layerEditorDragPreview");
        layer.setAttribute("pointer-events", "none");
        svg.appendChild(layer);
      }
      layer.innerHTML = previewMarkup();
    }

    function insertLayer(svg, id, markup, beforeSelector, fallbackSelector) {
      const element = document.createElementNS(SVG_NS, "g");
      element.setAttribute("id", id);
      element.innerHTML = markup;
      const before = (beforeSelector && svg.querySelector(beforeSelector)) || (fallbackSelector && svg.querySelector(fallbackSelector));
      if (before && before.parentNode) before.parentNode.insertBefore(element, before);
      else svg.appendChild(element);
      return element;
    }

    function cellsMarkup(info, mapId) {
      const groups = new Map();
      for (const cell of info.list) {
        if (!cell || typeof cell !== "object") continue;
        const key = `${cell.hall || ""}|${cell.block || ""}`;
        if (!groups.has(key)) groups.set(key, { hall: cell.hall || "", block: cell.block || "", rects: [] });
        const x0 = Math.min(Number(cell.x0), Number(cell.x1));
        const x1 = Math.max(Number(cell.x0), Number(cell.x1));
        const y0 = Math.min(Number(cell.y0), Number(cell.y1));
        const y1 = Math.max(Number(cell.y0), Number(cell.y1));
        if (![x0, y0, x1, y1].every(Number.isFinite)) continue;
        groups.get(key).rects.push([x0, y0, x1, y1]);
      }
      const keys = Array.from(groups.keys()).sort();
      return keys.map((key, index) => {
        const group = groups.get(key);
        const palette = BLOCK_PALETTE[index % BLOCK_PALETTE.length];
        const d = group.rects.map(([x0, y0, x1, y1]) => {
          const wx0 = (x0 / 100 * W).toFixed(1);
          const wy0 = (y0 / 100 * H).toFixed(1);
          const wx1 = (x1 / 100 * W).toFixed(1);
          const wy1 = (y1 / 100 * H).toFixed(1);
          return `M${wx0} ${wy0}H${wx1}V${wy1}H${wx0}Z`;
        }).join("");
        return `<path class="editor-cell-block" data-hall="${escapeAttr(group.hall)}" data-block="${escapeAttr(group.block)}" d="${d}" fill="${palette.fill}" stroke="${palette.stroke}" vector-effect="non-scaling-stroke" />`;
      }).join("");
    }

    function separatorsMarkup(info) {
      return info.separators.map(cell => {
        const x = cell.x0 / 100 * W;
        const y = cell.y0 / 100 * H;
        const width = (cell.x1 - cell.x0) / 100 * W;
        const height = (cell.y1 - cell.y0) / 100 * H;
        return `<rect class="block-separator" data-between="${escapeAttr(cell.between.join("|"))}" x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${Math.max(0.8, width).toFixed(1)}" height="${Math.max(0.8, height).toFixed(1)}" />`;
      }).join("");
    }

    function lanesMarkup(mapId, side) {
      const lanes = lanesFor(mapId);
      const right = side === "right";
      const offset = 4.2;
      const parts = [];
      for (const lane of lanes) {
        const vertical = lane.axis === "vertical";
        const start = toWorld(vertical ? { x: lane.pos, y: lane.start } : { x: lane.start, y: lane.pos });
        const end = toWorld(vertical ? { x: lane.pos, y: lane.end } : { x: lane.end, y: lane.pos });
        const firstDir = vertical ? (right ? "down" : "up") : (right ? "left" : "right");
        const secondDir = vertical ? (right ? "up" : "down") : (right ? "right" : "left");
        const lines = vertical
          ? [{ dir: firstDir, ax: start.x - offset, bx: end.x - offset, ay: start.y, by: end.y, side: "left" },
             { dir: secondDir, ax: start.x + offset, bx: end.x + offset, ay: start.y, by: end.y, side: "right" }]
          : [{ dir: firstDir, ax: start.x, bx: end.x, ay: start.y - offset, by: end.y - offset, side: "top" },
             { dir: secondDir, ax: start.x, bx: end.x, ay: start.y + offset, by: end.y + offset, side: "bottom" }];
        for (const line of lines) {
          parts.push(`<line class="editor-lane-line editor-lane-line--${line.dir}" data-lane-id="${escapeAttr(lane.id)}" data-lane-side="${line.side}" data-lane-dir="${line.dir}" x1="${line.ax.toFixed(1)}" y1="${line.ay.toFixed(1)}" x2="${line.bx.toFixed(1)}" y2="${line.by.toFixed(1)}" vector-effect="non-scaling-stroke" />`);
          const length = Math.hypot(line.bx - line.ax, line.by - line.ay);
          const angle = Math.atan2(line.by - line.ay, line.bx - line.ax) * 180 / Math.PI;
          const spacing = 78;
          const count = Math.max(1, Math.floor(length / spacing));
          for (let step = 0; step <= count; step++) {
            const t = count === 0 ? 0.5 : (step + 0.5) / (count + 1);
            const x = line.ax + (line.bx - line.ax) * t;
            const y = line.ay + (line.by - line.ay) * t;
            parts.push(`<path class="editor-lane-arrow editor-lane-arrow--${line.dir}" d="M -4.2 -2.8 L 4.2 0 L -4.2 2.8 Z" transform="translate(${x.toFixed(1)}, ${y.toFixed(1)}) rotate(${angle.toFixed(1)})" vector-effect="non-scaling-stroke" />`);
          }
        }
      }
      return parts.join("");
    }

    function labelsMarkup(info, mapId) {
      const lanes = lanesFor(mapId);
      const labels = manual.blockLabelsForLanes(info.blocks, lanes);
      return labels.map((item, index) => {
        const fraction = index % 2 === 0 ? 0.3 : 0.7;
        const mid = item.axis === "vertical"
          ? toWorld({ x: item.pos, y: item.start + (item.end - item.start) * fraction })
          : toWorld({ x: item.start + (item.end - item.start) * fraction, y: item.pos });
        const a = item.sideA?.block || "";
        const b = item.sideB?.block || "";
        const vertical = item.axis === "vertical";
        const textA = a ? `<text class="block-kana-label" data-block="${escapeAttr(a)}" data-side="${item.sideALabel}" x="${vertical ? -10 : 0}" y="${vertical ? 4 : -10}" text-anchor="${vertical ? "end" : "middle"}">${escapeAttr(a)}</text>` : "";
        const textB = b ? `<text class="block-kana-label" data-block="${escapeAttr(b)}" data-side="${item.sideBLabel}" x="${vertical ? 10 : 0}" y="${vertical ? 4 : 16}" text-anchor="${vertical ? "start" : "middle"}">${escapeAttr(b)}</text>` : "";
        return `<g class="lane-block-label" data-lane-id="${escapeAttr(item.laneId)}" data-axis="${item.axis}" data-side-a="${escapeAttr(a)}" data-side-b="${escapeAttr(b)}" transform="translate(${mid.x.toFixed(1)}, ${mid.y.toFixed(1)})">${textA}${textB}</g>`;
      }).join("");
    }

    function decorate({ svg, route, mapId }) {
      if (!svg || typeof svg.querySelector !== "function") return;
      const editing = Boolean(ui.editingRoute && getState());
      const showCells = Boolean(ui.showCellGrid || editing);
      if (showCells) ensureCells(mapId);
      for (const id of ["layerEditorCells", "layerBlockSeparators", "layerEditorLanes", "layerEditorLabels", "layerEditorHandles"]) {
        svg.querySelector(`#${id}`)?.remove?.();
      }
      const info = cache.cells.get(mapId);
      const beforeCells = svg.querySelector("#layerBoothCells") || svg.querySelector("#layerRoute") || svg.querySelector("#layerOrderBadges");
      if (showCells && info) {
        if (info.separators.length) insertLayer(svg, "layerBlockSeparators", separatorsMarkup(info), "#cellGrid", "#layerBoothCells");
        insertLayer(svg, "layerEditorCells", cellsMarkup(info, mapId), "#layerBoothCells", "#layerRoute");
      }
      if (editing) {
        const side = route?.preferred_side === "right" ? "right" : "left";
        insertLayer(svg, "layerEditorLanes", lanesMarkup(mapId, side), "#layerRoute", "#layerOrderBadges");
        if (info) insertLayer(svg, "layerEditorLabels", labelsMarkup(info, mapId), "#layerRoute", "#layerOrderBadges");
      } else if (ui.showCellGrid && info) {
        insertLayer(svg, "layerEditorLabels", labelsMarkup(info, mapId), "#layerRoute", "#layerOrderBadges");
      }

      const steps = route?.steps || [];
      const selectedPair = typeof getSelectedPair === "function" ? getSelectedPair() : null;
      const hitPaths = [];
      for (const group of svg.querySelectorAll(".route-seg-group[data-sim-step-order]")) {
        if (group.classList?.contains("route-exit-seg")) continue;
        const order = Number(group.getAttribute("data-sim-step-order"));
        const index = steps.findIndex(step => Number(step.order) === order);
        if (index < 0) continue;
        const step = steps[index];
        const previous = index > 0 ? steps[index - 1] : null;
        if (!previous) continue;
        const pair = [previous.booth_id, step.booth_id];
        group.setAttribute("data-route-segment", JSON.stringify(pair));
        const d = group.querySelector?.(".route-line")?.getAttribute("d");
        if (editing && d) hitPaths.push(`<path class="route-seg-hit" data-route-segment="${escapeAttr(JSON.stringify(pair))}" d="${escapeAttr(d)}" />`);
        const selected = Boolean(editing && selectedPair && samePair(selectedPair, pair));
        group.classList?.toggle("is-route-selected", selected);
        group.classList?.toggle("is-route-dimmed", Boolean(editing && selectedPair && !selected));
        group.classList?.toggle("is-route-locked", lockedPair(route, pair));
      }
      if (editing && hitPaths.length) insertLayer(svg, "layerEditorRouteHits", hitPaths.join(""), null, null);

      if (editing && selectedPair) {
        const waypoints = waypointsOf(route, selectedPair);
        if (waypoints.length) {
          const markup = waypoints.map((point, index) => {
            const world = toWorld(point);
            return `<g class="route-waypoint-group"><circle class="route-waypoint" data-route-waypoint="${escapeAttr(JSON.stringify({ pair: selectedPair, index }))}" data-waypoint-index="${index}" cx="${world.x.toFixed(1)}" cy="${world.y.toFixed(1)}" r="7" vector-effect="non-scaling-stroke"><title>途经点 ${index + 1}：拖动移动，双击删除</title></circle><text class="route-waypoint-label" x="${(world.x + 11).toFixed(1)}" y="${(world.y - 10).toFixed(1)}">${index + 1}</text></g>`;
          }).join("");
          insertLayer(svg, "layerEditorHandles", markup, null, null);
        }
      }
      if (drag.preview) {
        const layer = document.createElementNS(SVG_NS, "g");
        layer.setAttribute("id", "layerEditorDragPreview");
        layer.setAttribute("pointer-events", "none");
        layer.innerHTML = previewMarkup();
        svg.appendChild(layer);
      }
    }

    return { decorate, lanesFor, ensureCells, snapOptionsFor: snapOptions, clientPointToMapPct };
  }

  root.ComiketRouteEditorMap = {
    create(options) {
      active = create(options);
      return active;
    },
    decorate(args) {
      active?.decorate(args);
    },
  };
})(typeof window !== "undefined" ? window : globalThis);
