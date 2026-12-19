(function (root) {
  "use strict";

  const coords = root.ComiketCoords || require("./coords.js");
  const keyboards = {
    katakana: ["アイウエオ", "カキクケコ", "サシスセソ", "タチツテト", "ナニヌネノ", "ハヒフヘホ", "マミムメモ", "ヤ ユ ヨ", "ラリルレロ", "ワ   ヲ", "ン    "],
    hiragana: ["あいうえお", "かきくけこ", "さしすせそ", "たちつてと", "なにぬねの", "はひふへほ", "まみむめも", "や ゆ よ", "らりるれろ", "わ   を", "ん    "],
    latin: ["ABCDE", "FGHIJ", "KLMNO", "PQRST", "UVWXY", "Z    "],
    corporate: [],
  };
  const labels = { katakana: "片假名", hiragana: "平假名", latin: "英文字母" };

  function createCatalog(config) {
    const halls = new Map();
    for (const group of config.booth_halls || []) {
      if (!keyboards[group.keyboard]) continue;
      for (const hall of group.halls) {
        halls.set(hall, { ...group, blocks: new Set() });
      }
    }
    const cells = config.booth_cells || coords.loadBoothCells(config.event_code);
    for (const cell of Object.values(cells)) {
      const group = halls.get(cell.hall);
      if (group && group.map_id === cell.map_id) group.blocks.add(cell.block);
    }
    return { halls, cells };
  }

  function canSelect(group, block) {
    return Boolean(group && block?.length === 1 && block !== " " && keyboards[group.keyboard].some(row => row.includes(block))
      && (!group.blocks.size || group.blocks.has(block)));
  }

  function splitBooth(value, fallbackHall = "") {
    const text = coords.toHalfWidth(String(value || "")).replace(/\s+/g, "").replace(/ホ-ル|館/g, "");
    const corporate = text.match(/^(西[34])?(?:企業(?:ブ-ス)?)?No\.?(\d+)$/i);
    if (corporate) return { hall: corporate[1] || fallbackHall, block: "", number: corporate[2], seat: "" };
    const match = text.match(/^([東西]\d)?-?([ア-ンあ-んA-Z])-?(\d+)(ab|a|b)?$/i);
    if (!match) return { hall: "", block: "", number: "", seat: "" };
    return {
      hall: match[1] || fallbackHall,
      block: match[2].toUpperCase(),
      number: match[3],
      seat: (match[4] || "").toLowerCase(),
    };
  }

  function validate(draft, catalog) {
    const { hall, block, seat } = draft;
    const group = catalog.halls.get(hall);
    const corporate = group?.keyboard === "corporate";
    const number = coords.toHalfWidth(String(draft.number)).trim();
    const errors = {};
    if (!group) errors.hall = "请选择本届展馆";
    if (group && !corporate && !canSelect(group, block)) {
      errors.block = block ? `${hall} 不含区块 ${block}，请重新选择` : "请选择区块";
    }
    if (!number) errors.number = "请填写摊号";
    else if (corporate) {
      if (!/^\d{3,4}$/.test(number) || !Number(number)) errors.number = "请输入 3–4 位非零企业编号";
    } else if (!/^0*\d{1,2}$/.test(number) || !Number(number)) {
      errors.number = "请输入 1–99 的整数";
    }
    if (group && !corporate && block && !errors.number) {
      const cell = catalog.cells[`${group.map_id}:${block}:${Number(number)}`];
      if (cell && cell.hall !== hall) errors.hall = `官方格表显示该格在${cell.hall}，请核对展馆或摊号`;
    }
    if (!corporate && !["a", "b", "ab", ""].includes(seat)) errors.seat = "请选择席位或未标注";
    const code = corporate ? `${hall} No.${number}` : `${hall} ${block}-${String(Number(number)).padStart(2, "0")}${seat}`;
    return { code: Object.keys(errors).length ? "" : code, errors };
  }

  function mount(onChange) {
    const hall = document.getElementById("xfHall");
    const block = document.getElementById("xfBlock");
    const number = document.getElementById("xfNumber");
    const seats = document.getElementById("xfSeat");
    const keyboard = document.getElementById("xfKeyboard");
    const keys = document.getElementById("xfBlockKeys");
    const bridge = document.getElementById("xfBooth");
    const fields = { hall, block, number, seat: seats };
    let catalog = { halls: new Map(), cells: {} };
    let draft = splitBooth("");
    let reselect = false;
    let submitted = false;

    function toggleKeyboard(open) {
      keyboard.hidden = !open;
      block.setAttribute("aria-expanded", String(open));
      if (open) {
        const selected = keys.querySelector('[aria-pressed="true"]:enabled') || keys.querySelector("button:enabled");
        selected?.focus();
      }
    }

    function renderOptions() {
      const group = catalog.halls.get(draft.hall);
      const corporate = group?.keyboard === "corporate";
      hall.value = draft.hall;
      number.value = draft.number;
      document.getElementById("xfBlockField").hidden = corporate;
      document.getElementById("xfSeatField").hidden = corporate;
      document.getElementById("xfNumberLabel").textContent = corporate ? "企业编号 No. *" : "摊号 *";
      number.placeholder = corporate ? "例：1234" : "例：04";
      block.disabled = !group;
      block.textContent = draft.block || (group && !corporate ? `选择${labels[group.keyboard]}` : "请先选择展馆");
      for (const button of seats.querySelectorAll("button")) {
        button.setAttribute("aria-pressed", String(button.dataset.seat === draft.seat));
      }
      keys.replaceChildren();
      if (!group || corporate) {
        toggleKeyboard(false);
        return;
      }
      document.getElementById("xfKeyboardTitle").textContent = `${draft.hall} · ${labels[group.keyboard]}`;
      for (const character of keyboards[group.keyboard].join("")) {
        if (character === " ") {
          keys.append(document.createElement("span"));
          continue;
        }
        const key = document.createElement("button");
        key.type = "button";
        key.textContent = character;
        key.disabled = !canSelect(group, character);
        key.setAttribute("aria-pressed", String(character === draft.block));
        keys.append(key);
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
      if (reselect && errors.block) errors.block = "原区块不在此馆，请重新选择";
      for (const field of Object.keys(fields)) {
        const visible = submitted || draft[field] || (field === "block" && reselect);
        showError(field, visible ? errors[field] : "");
      }
      if (submit && !code) fields[Object.keys(errors)[0]].focus();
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
      reselect = false;
      submitted = false;
      toggleKeyboard(false);
      renderOptions();
      sync();
      if (value && !draft.number) showError("hall", `请核对原展位：${value}`);
    }

    function changed() {
      sync();
      onChange();
    }

    hall.addEventListener("change", () => {
      const group = catalog.halls.get(hall.value);
      const wasCorporate = catalog.halls.get(draft.hall)?.keyboard === "corporate";
      draft.hall = hall.value;
      if (draft.block && !canSelect(group, draft.block)) {
        draft.block = "";
        reselect = true;
      }
      if (wasCorporate !== (group?.keyboard === "corporate")) {
        draft.seat = "";
        draft.number = "";
      }
      toggleKeyboard(false);
      renderOptions();
      changed();
    });
    block.addEventListener("click", () => toggleKeyboard(keyboard.hidden));
    keyboard.addEventListener("keydown", event => {
      if (event.key !== "Escape") return;
      event.stopPropagation();
      toggleKeyboard(false);
      block.focus();
    });
    keys.addEventListener("click", event => {
      const key = event.target.closest("button");
      if (!key || key.disabled) return;
      draft.block = key.textContent;
      reselect = false;
      toggleKeyboard(false);
      renderOptions();
      block.focus();
      changed();
    });
    number.addEventListener("input", () => {
      draft.number = number.value;
      changed();
    });
    seats.addEventListener("click", event => {
      const button = event.target.closest("button");
      if (!button) return;
      draft.seat = button.dataset.seat;
      renderOptions();
      changed();
    });
    bridge.addEventListener("input", () => {
      setValue(bridge.value);
      changed();
    });
    return { configure, setValue, sync, showError, mapId: () => catalog.halls.get(draft.hall)?.map_id };
  }

  const api = { keyboards, createCatalog, canSelect, splitBooth, validate, mount };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.ComiketBoothSelector = api;
})(typeof window !== "undefined" ? window : globalThis);
