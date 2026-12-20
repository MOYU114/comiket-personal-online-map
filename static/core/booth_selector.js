(function (root) {
  "use strict";

  const coords = root.ComiketCoords || require("./coords.js");
  const keyboards = {
    katakana: ["アイウエオ", "カキクケコ", "サシスセソ", "タチツテト", "ナニヌネノ", "ハヒフヘホ", "マミムメモ", "ヤ ユ ヨ", "ラリルレロ", "ワ   ヲ", "ン    "],
    hiragana: ["あいうえお", "かきくけこ", "さしすせそ", "たちつてと", "なにぬねの", "はひふへほ", "まみむめも", "や ゆ よ", "らりるれろ", "わ   を", "ん    "],
    south: ["abcde", "fghij", "klmno", "pqrst"],
    latin: ["ABCDE", "FGHIJ", "KLMNO", "PQRST", "UVWXY", "Z    "],
    corporate: [],
  };
  const labels = { katakana: "片假名", hiragana: "平假名", latin: "英文字母", south: "小写英文字母" };
  const readings = [
    ["a", "i", "u", "e", "o"], ["ka", "ki", "ku", "ke", "ko"], ["sa", "shi", "su", "se", "so"],
    ["ta", "chi", "tsu", "te", "to"], ["na", "ni", "nu", "ne", "no"], ["ha", "hi", "fu", "he", "ho"],
    ["ma", "mi", "mu", "me", "mo"], ["ya", "", "yu", "", "yo"], ["ra", "ri", "ru", "re", "ro"],
    ["wa", "", "", "", "wo"], ["n"],
  ];
  const splitBooth = coords.splitBooth;

  function createCatalog(config) {
    const halls = new Map();
    for (const group of config.booth_halls || []) {
      if (!keyboards[group.keyboard]) continue;
      for (const hall of group.halls) {
        halls.set(hall, { ...group, blocks: new Set() });
      }
    }
    const cells = coords.cellsForConfig(config);
    for (const cell of Object.values(cells)) {
      const group = halls.get(cell.hall);
      if (group && group.map_id === cell.map_id && cell.block) group.blocks.add(cell.block);
    }
    for (const [hall, group] of halls) {
      if (!group.blocks.size) group.blocks = new Set(group.fallback_blocks?.[hall] || "");
    }
    return { halls, cells };
  }

  function canSelect(group, block) {
    return Boolean(group && block?.length === 1 && block !== " " && keyboards[group.keyboard].some(row => row.includes(block))
      && (!group.blocks.size || group.blocks.has(block)));
  }

  function keyboardRows(group) {
    return (keyboards[group?.keyboard] || []).map((row, rowIndex) => Array.from(row, (character, column) => ({
      character,
      romaji: ["latin", "south"].includes(group.keyboard) ? "" : readings[rowIndex][column] || "",
      enabled: canSelect(group, character),
    }))).filter(row => row.some(key => key.enabled));
  }

  function validate(draft, catalog) {
    const hall = coords.toHalfWidth(String(draft.hall || "")).replace(/\s+/g, "");
    const rawBlock = coords.normalizeBoothText(draft.block).trim();
    const block = hall.startsWith("南") ? rawBlock.toLowerCase() : rawBlock.toUpperCase();
    const seat = coords.toHalfWidth(String(draft.seat ?? "")).trim().toLowerCase();
    const number = coords.toHalfWidth(String(draft.number ?? "")).trim();
    const group = catalog.halls.get(hall);
    const corporate = group?.keyboard === "corporate";
    const errors = {};
    if (!group) errors.hall = hall ? `${hall} 不在本届展馆内，请重新选择` : "请选择本届展馆";
    if (corporate && (block || seat)) errors.hall = "企业摊只需填写企业编号";
    if (group && !corporate && !canSelect(group, block)) {
      errors.block = block ? `${hall} 不含区块 ${block}，请重新选择` : "请选择区块";
    }
    if (!number) errors.number = "请填写摊号";
    else if (!coords.validBoothNumber(number, corporate)) {
      errors.number = corporate ? "请输入 3–4 位非零企业编号" : "请输入 1–99 的整数";
    }
    if (group && !corporate && block && !errors.number) {
      const cell = catalog.cells[`${group.map_id}:${block}:${Number(number)}`];
      if (group.map_id === "s12" && !cell) errors.number = "南馆官方格表未找到此摊号";
      if (cell?.hall && cell.hall !== hall) errors.hall = `官方格表显示该格在${cell.hall}，请核对展馆或摊号`;
    }
    if (!corporate && !["a", "b", "ab", ""].includes(seat)) errors.seat = "请选择席位或未标注";
    const code = Object.keys(errors).length ? "" : coords.formatBooth({ hall, block, number, seat });
    return { code, errors };
  }

  function markSelected(button, selected, prepend = false) {
    button.setAttribute("aria-pressed", String(selected));
    const existing = button.querySelector(".booth-check");
    if (!selected) {
      existing?.remove();
    } else if (!existing) {
      const check = document.createElement("span");
      check.className = "booth-check";
      check.setAttribute("aria-hidden", "true");
      check.textContent = "✓";
      if (prepend) button.prepend(check);
      else button.append(check);
    }
  }

  function blockKey({ character, romaji, enabled }, selected) {
    if (character === " ") {
      const gap = document.createElement("span");
      gap.className = "booth-gap";
      gap.setAttribute("aria-hidden", "true");
      return gap;
    }
    const key = document.createElement("button");
    key.type = "button";
    key.disabled = !enabled;
    key.tabIndex = -1;
    key.dataset.block = character;
    key.setAttribute("aria-label", character);
    const glyph = document.createElement("span");
    glyph.className = "booth-char";
    glyph.textContent = character;
    key.append(glyph);
    if (romaji) {
      const reading = document.createElement("small");
      reading.className = "booth-romaji";
      reading.textContent = romaji;
      key.setAttribute("aria-description", romaji);
      key.append(reading);
    }
    markSelected(key, character === selected);
    return key;
  }

  function nextKey(keys, current, command) {
    const cells = Array.from(keys.children);
    const index = cells.indexOf(current);
    if (index < 0) return null;
    const column = index % 5;
    const row = index - column;
    const enabled = key => key.dataset.block && !key.disabled;
    if (command === "ArrowLeft") return cells.slice(row, index).reverse().find(enabled);
    if (command === "ArrowRight") return cells.slice(index + 1, row + 5).find(enabled);
    if (command === "Home") return cells.slice(row, row + 5).find(enabled);
    if (command === "End") return cells.slice(row, row + 5).reverse().find(enabled);
    const start = command === "ArrowUp" ? row - 5 : row + 5;
    if (start < 0 || start >= cells.length) return null;
    const adjacent = cells.slice(start, start + 5);
    for (let distance = 0; distance < 5; distance++) {
      const nearby = [adjacent[column - distance], adjacent[column + distance]].find(key => key && enabled(key));
      if (nearby) return nearby;
    }
    return null;
  }

  function mount(onChange) {
    const hall = document.getElementById("xfHall");
    const block = document.getElementById("xfBlock");
    const number = document.getElementById("xfNumber");
    const seats = document.getElementById("xfSeat");
    const keyboard = document.getElementById("xfKeyboard");
    const keys = document.getElementById("xfBlockKeys");
    const bridge = document.getElementById("xfLocationValue");
    const fields = { hall, block, number, seat: seats };
    let catalog = { halls: new Map(), cells: {} };
    let draft = splitBooth(bridge.value);
    let original = draft.number ? "" : bridge.value;
    let reselect = false;
    let submitted = false;

    function focusKey(target) {
      if (!target) return;
      const previous = keys.querySelector('button[tabindex="0"]');
      if (previous) previous.tabIndex = -1;
      target.tabIndex = 0;
      target.focus();
    }

    function toggleKeyboard(open) {
      keyboard.hidden = !open;
      block.setAttribute("aria-expanded", String(open));
      if (open) {
        focusKey(keys.querySelector('[aria-pressed="true"]:enabled') || keys.querySelector("button:enabled"));
      }
    }

    function collapse() {
      if (keyboard.hidden) return false;
      toggleKeyboard(false);
      block.focus();
      return true;
    }

    function renderSeats() {
      const names = { a: "A 半桌", b: "B 半桌", ab: "AB 整桌", "": "未标注" };
      seats.setAttribute("aria-description", `当前${names[draft.seat]}，再次按已选席位可取消标注`);
      for (const button of seats.querySelectorAll("button[data-seat]")) {
        button.setAttribute("aria-label", names[button.dataset.seat]);
        markSelected(button, button.dataset.seat === draft.seat, true);
      }
    }

    function renderOptions() {
      const group = catalog.halls.get(draft.hall);
      const corporate = group?.keyboard === "corporate";
      hall.value = draft.hall;
      if (number.value !== draft.number) number.value = draft.number;
      document.getElementById("xfBlockField").hidden = corporate;
      document.getElementById("xfSeatField").hidden = corporate;
      document.getElementById("xfNumberLabel").textContent = corporate ? "企业编号 No. *" : "摊号 *";
      number.placeholder = corporate ? "例：1234" : "例：04";
      block.disabled = !group || corporate;
      block.textContent = draft.block || (group && !corporate ? `选择${labels[group.keyboard]}` : "请先选择展馆");
      block.setAttribute("aria-label", `区块：${block.textContent}`);
      renderSeats();
      const focused = keys.contains(document.activeElement) ? document.activeElement.dataset.block : "";
      keys.replaceChildren();
      if (!group || corporate) {
        toggleKeyboard(false);
        return;
      }
      const layout = keyboardRows(group).flat();
      const count = layout.filter(key => key.enabled).length;
      const title = ["latin", "south"].includes(group.keyboard) ? labels[group.keyboard] : `五十音 · ${labels[group.keyboard]}`;
      document.getElementById("xfKeyboardTitle").textContent = `${title} · ${draft.hall} 可选 ${count} 个`;
      keys.lang = ["latin", "south"].includes(group.keyboard) ? "en" : "ja";
      keys.append(...layout.map(key => blockKey(key, draft.block)));
      if (focused) {
        const previous = Array.from(keys.children).find(key => key.dataset.block === focused && !key.disabled);
        if (previous) focusKey(previous);
        else toggleKeyboard(true);
      }
    }

    function showError(field, message) {
      const input = fields[field];
      input.setAttribute("aria-invalid", String(Boolean(message)));
      document.getElementById(input.getAttribute("aria-describedby")).textContent = message || "";
    }

    function sync(submit = false) {
      submitted ||= submit;
      const { code, errors } = validate(draft, catalog);
      bridge.value = code;
      if (original) errors.hall = `请核对原展位：${original}`;
      if (reselect && errors.block) errors.block = "原区块不在此馆，请重新选择";
      for (const field of Object.keys(fields)) {
        const visible = submitted || draft[field] || (field === "block" && reselect) || (field === "hall" && original);
        showError(field, visible ? errors[field] : "");
      }
      if (submit && !code) fields[Object.keys(fields).find(field => errors[field])].focus();
      return code;
    }

    function configure(config) {
      catalog = createCatalog(config);
      hall.replaceChildren(new Option("选择展馆", ""));
      for (const [name, group] of catalog.halls) {
        hall.add(new Option(group.keyboard === "corporate" ? `${name}（企业）` : name, name));
      }
      renderOptions();
      sync();
    }

    function setValue(value, fallbackHall) {
      draft = splitBooth(value, fallbackHall);
      original = draft.number ? "" : String(value || "").trim();
      reselect = false;
      submitted = false;
      toggleKeyboard(false);
      renderOptions();
      sync();
    }

    function changed() {
      original = "";
      sync();
      onChange();
    }

    hall.addEventListener("change", () => {
      const group = catalog.halls.get(hall.value);
      const corporate = group?.keyboard === "corporate";
      const wasCorporate = catalog.halls.get(draft.hall)?.keyboard === "corporate";
      draft.hall = hall.value;
      if (draft.block && !canSelect(group, draft.block)) {
        draft.block = "";
        reselect = true;
      }
      if (corporate) {
        reselect = false;
        draft.seat = "";
      }
      if (wasCorporate !== corporate && !coords.validBoothNumber(coords.toHalfWidth(draft.number).trim(), corporate)) {
        draft.number = "";
      }
      toggleKeyboard(false);
      renderOptions();
      changed();
    });
    block.addEventListener("click", () => toggleKeyboard(keyboard.hidden));
    block.addEventListener("keydown", event => {
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
      event.preventDefault();
      toggleKeyboard(true);
    });
    keyboard.addEventListener("keydown", event => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        collapse();
        return;
      }
      if (!["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      event.stopPropagation();
      focusKey(nextKey(keys, event.target, event.key));
    });
    keys.addEventListener("click", event => {
      const key = event.target.closest("button");
      if (!key || key.disabled) return;
      draft.block = key.dataset.block;
      reselect = false;
      collapse();
      renderOptions();
      changed();
    });
    number.addEventListener("input", () => {
      draft.number = number.value;
      changed();
    });
    seats.addEventListener("click", event => {
      const button = event.target.closest("button[data-seat]");
      if (!button || button.disabled) return;
      draft.seat = draft.seat === button.dataset.seat ? "" : button.dataset.seat;
      renderSeats();
      changed();
    });
    bridge.addEventListener("input", () => {
      setValue(bridge.value);
      onChange();
    });
    return {
      configure, setValue, sync, showError, collapse,
      draft: () => ({ ...draft }),
      mapId: () => catalog.halls.get(draft.hall)?.map_id,
    };
  }

  const api = { keyboards, keyboardRows, createCatalog, canSelect, splitBooth, validate, mount };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.ComiketBoothSelector = api;
})(typeof window !== "undefined" ? window : globalThis);
