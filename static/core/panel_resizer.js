// The editor moves the live map and checklist. Keep all handles in their original parents.
(() => {
  "use strict";
  const desktop = matchMedia("(min-width: 1141px)");
  const clamp = (value, min, max) => Math.max(min, Math.min(max, value));

  function bind(handle) {
    const height = handle.getAttribute("aria-orientation") === "horizontal";
    const panel = document.getElementById(handle.getAttribute("aria-controls"));
    const host = height ? panel.parentElement : handle.parentElement;
    const side = height ? null : handle.nextElementSibling;
    const axis = height ? "clientY" : "clientX";
    const key = "comiket.ui." + handle.id;
    let preference = null;
    let drag = null;
    let frame = 0;

    function apply(value) {
      if (height) {
        host.style.setProperty("--map-height", value === null ? "" : value + "px");
        host.classList.toggle("has-custom-map-height", value !== null);
      }
      else {
        host.style.setProperty("--map-track", value === null ? "" : value + "fr");
        host.style.setProperty("--side-track", value === null ? "" : (1 - value) + "fr");
      }
    }

    function save(value) {
      preference = value;
      apply(value);
      try {
        if (value === null) localStorage.removeItem(key);
        else localStorage.setItem(key, String(value));
      } catch { /* Storage may be disabled. Keep the in-page preference. */ }
    }

    function measure() {
      if (height) return { size: panel.getBoundingClientRect().height, min: 280, max: Math.max(480, innerHeight) };
      const rect = panel.getBoundingClientRect();
      const total = rect.width + side.getBoundingClientRect().width;
      return { size: rect.width, min: 360, max: total - 320, total };
    }

    function adjusted(size, bounds) {
      const min = Number.isFinite(bounds.min) ? bounds.min : 0;
      const max = Number.isFinite(bounds.max) && bounds.max >= min ? bounds.max : min;
      if (!height && (!Number.isFinite(bounds.total) || bounds.total <= 0)) return null;
      const safeSize = Number.isFinite(size) ? size : min;
      const pixels = clamp(safeSize, min, max);
      return height ? Math.round(pixels) : pixels / bounds.total;
    }

    function updateAria() {
      if (!desktop.matches || !handle.offsetWidth) return;
      const { size, min, max } = measure();
      handle.setAttribute("aria-valuemin", min);
      handle.setAttribute("aria-valuemax", Math.round(max));
      handle.setAttribute("aria-valuenow", Math.round(size));
      handle.setAttribute("aria-valuetext", Math.round(size) + " 像素");
    }

    function finish(commit) {
      if (!drag) return;
      const { id, value } = drag;
      drag = null;
      cancelAnimationFrame(frame);
      frame = 0;
      handle.classList.remove("resizing");
      if (handle.hasPointerCapture(id)) handle.releasePointerCapture(id);
      if (commit && value !== preference) save(value);
      else apply(preference);
    }

    handle.addEventListener("pointerdown", event => {
      if (!desktop.matches || drag || event.button !== 0 || !event.isPrimary) return;
      event.preventDefault();
      handle.focus({ preventScroll: true });
      handle.setPointerCapture(event.pointerId);
      drag = { id: event.pointerId, start: event[axis], bounds: measure(), value: preference };
      handle.classList.add("resizing");
    });
    handle.addEventListener("pointermove", event => {
      if (event.pointerId !== drag?.id) return;
      const delta = event[axis] - drag.start;
      drag.value = delta ? (adjusted(drag.bounds.size + delta, drag.bounds) ?? preference) : preference;
      if (!frame) frame = requestAnimationFrame(() => { frame = 0; apply(drag.value); });
    });
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
      handle.addEventListener(type, event => { if (event.pointerId === drag?.id) finish(type === "pointerup"); });
    }
    handle.addEventListener("dblclick", () => save(null));
    handle.addEventListener("keydown", event => {
      if (!desktop.matches || drag) return;
      const { key } = event;
      const bounds = measure();
      let size = bounds.size;
      if (key === (height ? "ArrowUp" : "ArrowLeft")) size -= 10;
      else if (key === (height ? "ArrowDown" : "ArrowRight")) size += 10;
      else if (key === "Home") size = bounds.min;
      else if (key === "End") size = bounds.max;
      else return;
      event.preventDefault();
      event.stopPropagation();
      const next = adjusted(size, bounds);
      if (next !== null) save(next);
    });

    try {
      const value = Number(localStorage.getItem(key));
      if (Number.isFinite(value) && value > 0 && (height || value < 1)) preference = value;
    } catch { /* Use the stylesheet defaults. */ }
    apply(preference);
    const observer = new ResizeObserver(updateAria);
    observer.observe(panel);
    observer.observe(handle);
    if (side) observer.observe(side);
    window.addEventListener("blur", () => finish(false));
    window.addEventListener("resize", () => { finish(false); updateAria(); });
  }

  document.querySelectorAll(".panel-resizer").forEach(bind);
})();
