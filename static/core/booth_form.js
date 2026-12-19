window.createBoothForm = function ({ ui, escapeHtml, safeHttpUrl, mountHeat, refresh, edit }) {
  const fields = {
    artist: ["xfArtist", "画师"], circle: ["xfCircle", "社团"], handle: ["xfHandle", "账号"],
    priority: ["xfPrio", "优先级"], budget: ["xfBudget", "预算"], budget_confirmed: ["xfBudgetConfirmed", "预算确认"],
    genre: ["xfGenre", "领域"], characters: ["xfChars", "角色"], notes: ["xfNotes", "备注"],
    is_wall: ["xfWall", "壁摊"], is_r18: ["xfR18", "R18"], menu_ready: ["xfMenu", "菜单"],
    venue_only: ["xfVenueOnly", "会场限定"], booth_tier: ["xfTier", "层级"], queue_mins_override: ["xfQueueOverride", "排队分钟"],
    followers: ["xfFollowers", "粉丝数"], post_likes: ["xfPostLikes", "点赞"],
    popularity_preset: ["popularity_preset", "热度档位"], heat_override: ["heat_override", "手动热度"],
    links: ["xfUrl", "链接"],
  };
  const fieldKeys = Object.keys(fields);
  const form = document.getElementById("xModalBackdrop");
  const banner = document.getElementById("xDupBanner");
  const save = document.getElementById("btnSaveXArtist");
  const touched = new Set();
  const afterFill = new Set();
  let original = null;
  let bound = null;
  let beforeFill = null;
  let suppressed = null;
  let baseline = null;
  let differences = [];
  let blocked = false;

  function control(key) {
    const [name] = fields[key];
    return document.getElementById(name) || form.querySelector(`[name="${name}"]`);
  }

  function read(key) {
    const element = control(key);
    return element.type === "checkbox" ? element.checked : element.value;
  }

  function write(key, value) {
    const element = control(key);
    if (element.type === "checkbox") element.checked = Boolean(value);
    else element.value = value ?? "";
  }

  function snapshot() {
    return Object.fromEntries(fieldKeys.map(key => [key, read(key)]));
  }

  function recordValues(record) {
    const values = { ...record };
    if (values.circle === "（未填社团）") values.circle = "";
    values.links = (record.links || []).map(link => link.url).join("\n");
    return values;
  }

  function fill(record) {
    const values = recordValues(record);
    writeValues(values);
    baseline = snapshot();
  }

  function writeValues(values) {
    for (const key of fieldKeys) {
      if (key !== "popularity_preset" && key !== "heat_override") write(key, values[key]);
    }
    mountHeat(values);
  }

  function reset(record = null) {
    original = record;
    bound = beforeFill = suppressed = baseline = null;
    differences = [];
    blocked = false;
    touched.clear();
    afterFill.clear();
    banner.replaceChildren();
    banner.classList.remove("show");
    save.disabled = false;
    if (original) fill(original);
  }

  function urls(text) {
    return String(text || "").split(/\r?\n/).map(line => line.trim()).filter(Boolean);
  }

  function uniqueUrls(list) {
    const seen = new Set();
    return list.filter(value => {
      const url = safeHttpUrl(value) || value;
      if (seen.has(url)) return false;
      seen.add(url);
      return true;
    });
  }

  function linkObjects(label) {
    const saved = (original || bound)?.links || [];
    const existing = new Map(saved.map(link => [safeHttpUrl(link.url), link]));
    return uniqueUrls(urls(read("links"))).map(raw => {
      const url = safeHttpUrl(raw);
      if (!url) throw new Error("仅允许 http:// 或 https:// 链接，请检查链接栏");
      return { label, url };
    }).filter(link => !existing.has(link.url));
  }

  function attach(record) {
    beforeFill = snapshot();
    bound = record;
    afterFill.clear();
    fill(record);
    differences = fieldKeys.filter(key => key !== "links" && touched.has(key) && beforeFill[key] !== baseline[key]);
    write("links", uniqueUrls([...urls(baseline.links), ...urls(beforeFill.links)]).join("\n"));
  }

  function detach() {
    if (!bound) return;
    const values = { ...beforeFill };
    for (const key of afterFill) values[key] = read(key);
    if (afterFill.has("links")) {
      const old = new Set(urls(baseline.links).map(safeHttpUrl));
      const own = new Set(urls(beforeFill.links).map(safeHttpUrl));
      values.links = urls(values.links).filter(url => !old.has(safeHttpUrl(url)) || own.has(safeHttpUrl(url))).join("\n");
    }
    writeValues(values);
    afterFill.clear();
    bound = beforeFill = baseline = null;
    differences = [];
  }

  function description(record) {
    const name = [...new Set([record.artist, record.circle].filter(Boolean))].join(" / ") || "未署名";
    return `${name} · 第 ${record.day} 天 · ${record.booth} · ${record.priority} · ¥${Number(record.budget).toLocaleString()} · ${record.queue_mins_override ? `排队 ${record.queue_mins_override} 分钟` : "自动估算排队"}`;
  }

  function display(value) {
    if (typeof value === "boolean") return value ? "是" : "否";
    return value === "" ? "空" : value;
  }

  function render({ exact, conflicts, related }, stale) {
    const candidates = bound ? [] : conflicts.length ? conflicts : exact ? [exact] : [];
    blocked = stale || Boolean(candidates.length);
    save.disabled = blocked;
    save.textContent = original ? "保存修改" : bound ? "更新已有摊位" : "保存并规划路线";
    let content = "";
    if (stale) {
      const latest = ui.booths.find(record => record.id === (original || bound).id);
      content = latest ? `<strong>原记录有更新，请核对后再编辑</strong><div>${escapeHtml(description(latest))}</div>
        <button type="button" class="btn btn-sm" data-existing="${escapeHtml(latest.id)}">重新载入最新记录</button>`
        : "<strong>原记录已删除，请先核对清单。本次草稿不会自动另存。</strong>";
    } else if (bound) {
      const who = bound.artist && bound.artist !== bound.circle ? "画师" : bound.circle ? "社团" : "展位";
      const previous = new Set((bound.links || []).map(link => safeHttpUrl(link.url)));
      const added = uniqueUrls(urls(read("links"))).filter(url => !previous.has(safeHttpUrl(url))).length;
      content = `<strong>此${who}已添加，已载入原有配置</strong><div>${escapeHtml(description(bound))}</div>
        <div>将更新这条记录。原有 ${previous.size} 条链接，待追加 ${added} 条。</div>
        <details><summary>查看原记录</summary>${fieldKeys.map(key => `<div>${escapeHtml(fields[key][1])}：${escapeHtml(display(baseline[key]))}</div>`).join("")}</details>
        <button type="button" class="btn btn-sm" data-unfill>撤销回填</button>`;
      for (const key of differences) {
        const options = [["old", "原值", baseline[key]], ["new", "本次", beforeFill[key]]];
        content += `<div class="xf-difference">${escapeHtml(fields[key][1])}${options.map(([source, title, value]) =>
          `<button type="button" class="btn btn-sm" aria-pressed="${read(key) === value}" data-value="${source}" data-field="${escapeHtml(key)}">${title} ${escapeHtml(display(value))}</button>`).join("")}</div>`;
      }
    } else if (blocked || related.length) {
      content = `<strong>${blocked ? "该展位已有记录，请核对或更正展位" : "还有其他参展记录，可独立添加"}</strong>`;
      for (const record of blocked ? candidates : related) {
        content += `<div>${escapeHtml(description(record))}`;
        if (!original && exact?.id === record.id) content += '<button type="button" class="btn btn-sm" data-refill>重新载入</button>';
        else if (!original) content += `<button type="button" class="btn btn-sm" data-existing="${escapeHtml(record.id)}">编辑原记录</button>`;
        content += "</div>";
      }
    }
    banner.classList.toggle("show", Boolean(content));
    banner.innerHTML = content;
  }

  function check(day, booth, catalog, requireConfirmation = false) {
    const location = `${day}|${booth}`;
    if (bound && location !== bound.location) detach();
    if (requireConfirmation) suppressed = location;
    if (suppressed && suppressed !== location) suppressed = null;
    const target = original || bound;
    const stale = Boolean(target && ui.booths.find(record => record.id === target.id)?.updated_at !== target.updated_at);
    const match = () => window.ComiketBoothIdentity.match(ui.booths, {
      day, booth, event_code: ui.config.event_code, artist: read("artist"), circle: read("circle"), handle: read("handle"),
    }, ui.config, original?.id, catalog);
    let result = match();
    if (bound && !stale && result.exact?.id !== bound.id) {
      detach();
      result = match();
    }
    if (!original && !bound && result.exact && !result.conflicts.length && suppressed !== location) {
      attach({ ...result.exact, location });
    }
    render(result, stale);
  }

  function payload(values, changedLocation) {
    const target = original || bound;
    if (!target) return { event_code: ui.config.event_code, ...values };
    const result = { event_code: ui.config.event_code, id: target.id, expected_updated_at: target.updated_at };
    if (values.day !== target.day) result.day = values.day;
    if (original && changedLocation && (values.booth !== target.booth || target.map_id === "pending")) result.booth = values.booth;
    for (const key of fieldKeys) {
      if (key === "links" ? values.links.length : read(key) !== baseline[key]) result[key] = values[key];
    }
    return result;
  }

  function track(event) {
    const key = fieldKeys.find(field => fields[field][0] === (event.target.id || event.target.name));
    if (!key) return;
    touched.add(key);
    if (bound) afterFill.add(key);
  }
  form.addEventListener("input", track, true);
  form.addEventListener("change", track, true);
  banner.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button) return;
    if (button.hasAttribute("data-unfill")) {
      suppressed = bound.location;
      detach();
    } else if (button.hasAttribute("data-refill")) suppressed = null;
    else if (button.dataset.existing) {
      if (confirm("放弃当前输入，进入这条已有记录的编辑页？")) edit(button.dataset.existing);
      return;
    } else if (button.dataset.field) {
      const key = button.dataset.field;
      write(key, button.dataset.value === "new" ? beforeFill[key] : baseline[key]);
      if (key === "heat_override" || key === "popularity_preset") control(key).dispatchEvent(new Event("change"));
      afterFill.delete(key);
    }
    refresh();
  });

  return { reset, check, detach, payload, linkObjects, touched, target: () => original || bound, blocked: () => blocked };
};
