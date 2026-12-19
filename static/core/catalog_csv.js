(function (root) {
  "use strict";
  const provider = root.ComiketDataProvider || require('./data_provider.js');
  const coords = root.ComiketCoords || require('./coords.js');
  const aliases = {
    artist: '画师 作者 執筆者名 ペンネーム author', circle: '社团 サークル名 サークル', day: '日期 参加日 日目 曜日',
    booth: '展位 スペース 配置 space', priority: '优先级 優先度 色', links: '链接 url x twitter pixiv',
    notes: '备注 補足', memo: 'メモ',
  };
  const fields = new Map(provider.CSV_FIELDS.map(field => [field, field]));
  for (const [key, names] of Object.entries(aliases)) for (const name of names.split(' ')) fields.set(name, key);
  const defaultColors = Object.fromEntries(Array.from('BSABCBBBBB', (value, index) => [index, value]));

  function checklist(header) {
    return header[0] === 'Header' && header[1] === 'ComicMarketCD-ROMCatalog';
  }

  function decode(bytes) {
    const first = new TextDecoder().decode(new Uint8Array(bytes).subarray(0, 1024)).split(/[\r\n]/)[0];
    const header = provider.csvRecords(first)[0] || [];
    let labels = ['utf-8', 'shift_jis', 'euc-jp'];
    if (checklist(header) && header[3]) {
      const label = header[3].toLowerCase().replace(/[-_ ]/g, '');
      const encoding = { utf8: 'utf-8', sjis: 'shift_jis', shiftjis: 'shift_jis', windows31j: 'shift_jis', cp932: 'shift_jis', eucjp: 'euc-jp' }[label];
      if (!encoding) throw new Error('不支持的 CSV 编码');
      labels = [encoding];
    }
    for (const label of labels) {
      try { return new TextDecoder(label, { fatal: true }).decode(bytes); } catch {}
    }
    throw new Error('无法解码 CSV，请检查编码');
  }

  function dayFor(value, config) {
    const key = coords.toHalfWidth(value).trim().replace(/曜日$|日目$/, '');
    return config.days.find(entry => [entry.date, String(entry.day), '日月火水木金土'[new Date(entry.date).getUTCDay()]].includes(key))?.day ?? null;
  }

  function place(row, config, cell, half) {
    if (cell) {
      row.booth = `${cell.hall} ${cell.block}-${String(cell.number).padStart(2, '0')}${half}`;
      Object.assign(row, { hall: cell.hall, map_id: cell.map_id, x: cell[half][0], y: cell[half][1], ax: cell.aisle_xy[0], ay: cell.aisle_xy[1] });
    } else if (row.booth) {
      const resolved = coords.resolveBoothCoords(row.booth, config);
      if (resolved?.exact) {
        cell = resolved;
        for (const field of ['booth', 'hall', 'map_id', 'x', 'y', 'ax', 'ay']) row[field] = resolved[field];
      }
    }
    row.status = !row.day ? 'day_mismatch' : cell ? 'ok' : 'booth_unresolved';
  }

  function appendLinks(row, value, label) {
    for (const url of value.match(/https?:\/\/[^\s<>"|]+/gi) || []) {
      try {
        if (new URL(url).hostname && !row.links.some(link => link.url === url)) row.links.push({ label, url });
      } catch {}
    }
  }

  function preview(text, config, columnMap = {}, overrides = {}) {
    const [header = [], ...records] = provider.csvRecords(typeof text === 'string' ? text : decode(text));
    const isCatalog = checklist(header);
    const format = isCatalog ? 'comiket_checklist' : header.length && header.every(name => provider.CSV_FIELDS.includes(name)) ? 'planner' : 'generic';
    const name = isCatalog ? header[2] || '' : '';
    const mapping = { ...defaultColors, ...overrides };
    const result = { format, event_name: name, event_mismatch: isCatalog && name.replace('ComicMarket', 'C') !== config.event_code,
      colors: [], rows: [], column_map: Object.create(null), warnings: [] };
    if (!isCatalog) for (const title of header) {
      const fallback = format === 'planner' ? title : fields.get(title.toLowerCase().replace(/\s/g, '')) || '';
      const key = Object.hasOwn(columnMap, title) ? columnMap[title] : fallback;
      if (key && !provider.CSV_FIELDS.includes(key)) throw new Error('列映射字段错误');
      result.column_map[title] = key;
    }
    const cells = coords.loadBoothCells(config.event_code);
    const descriptions = new Map(), groups = new Map();
    for (const [index, values] of records.entries()) {
      const row = { source_line: index + 2, links: [], booth: '', priority: 'A', circle: '', artist: '' };
      if (!isCatalog) {
        header.forEach((title, pos) => {
          const field = result.column_map[title], value = values[pos] || '';
          if (field === 'links') {
            for (const link of value.split(/;+/)) {
              const [label, url] = link.split('|');
              appendLinks(row, url || label, url ? label.trim() : '宣传推文');
            }
          } else if (field) row[field] = provider.unescapeCsvCell(value);
        });
        row.artist ||= row.circle;
        row.day = dayFor(row.day ?? '1', config);
        row.priority = defaultColors[row.priority] || row.priority.toUpperCase();
        const rowWarnings = [];
        if (row.heat_override !== undefined && row.heat_override !== null && String(row.heat_override).trim() !== '') {
          const rawHo = row.heat_override;
          try {
            row.heat_override = provider.parseHeatOverride(rawHo, true);
          } catch (_) {
            row.heat_override = null;
            rowWarnings.push(`第 ${row.source_line} 行手动热度分「${rawHo}」无效，已按空值处理`);
          }
        }
        if (row.popularity_preset !== undefined && row.popularity_preset !== null && String(row.popularity_preset).trim() !== '') {
          const rawPp = row.popularity_preset;
          try {
            row.popularity_preset = provider.parsePopularityPreset(rawPp, true);
          } catch (_) {
            row.popularity_preset = null;
            rowWarnings.push(`第 ${row.source_line} 行热度档位「${rawPp}」无效，已按空值处理`);
          }
        }
        if (rowWarnings.length) {
          row.warnings = rowWarnings;
          result.warnings.push(...rowWarnings);
        }
        place(row, config);
        result.rows.push(row);
        continue;
      }
      while (values.length < 22) values.push('');
      if (values[0] === 'Color' && Object.hasOwn(mapping, values[1])) descriptions.set(values[1], values[4]);
      Object.assign(row, { followers: null, post_likes: null, post_retweets: null, post_bookmarks: null, notes: '' });
      if (values[0] === 'UnKnown') {
        result.rows.push({ ...row, circle: values[1], artist: values[3] || values[1], memo: values[4],
          day: config.days[0].day, priority: 'NONE', status: 'booth_unresolved' });
        continue;
      }
      if (values[0] !== 'Circle') continue;
      const color = Object.hasOwn(mapping, values[2]) ? values[2] : '0';
      if (!descriptions.has(color)) descriptions.set(color, '');
      Object.assign(row, { color, priority: mapping[color], day: dayFor(values[5], config), circle: values[10], artist: values[12] || values[10],
        notes: [values[13], values[16]].filter(Boolean).join('\n'), memo: values[17] });
      for (const field of [values[14], ...values.slice(22)]) appendLinks(row, field, '参考');
      const [area, rawBlock, number] = values.slice(6, 9).map(value => coords.toHalfWidth(value).trim().toUpperCase());
      const block = area === '南' ? rawBlock.toLowerCase() : rawBlock;
      const maps = ({ '東': ['e123', 'e7'], '西': ['w12'], '南': ['s12'] })[area] || [];
      const half = ['a', 'b'][values[21].trim()] || 'ab';
      const space = /^\d{1,3}$/.test(number) ? Number(number) : 0;
      const cell = maps.map(zone => cells[`${zone}:${block}:${space}`]).find(Boolean);
      const base = [values[5], area, block, space];
      const keys = [];
      if (values[1]) keys.push(JSON.stringify([...base, 'serial', values[1]]));
      if (row.circle) keys.push(JSON.stringify([...base, 'name', row.circle, row.artist]));
      const prev = keys.map(key => groups.get(key)).find(Boolean);
      if (prev && cell) {
        if (!prev.booth.endsWith(half) || prev.booth.endsWith('ab')) place(prev, config, cell, 'ab');
        for (const link of row.links) appendLinks(prev, link.url, link.label);
        continue;
      }
      for (const key of keys) groups.set(key, row);
      place(row, config, cell, half);
      if (!cell) row.booth = `${area} ${block}-${number}${half}`;
      result.rows.push(row);
    }
    result.colors = [...descriptions.keys()].sort().map(number => ({ number, description: descriptions.get(number), priority: mapping[number] }));
    return result;
  }

  root.ComiketCatalog = { decode, preview, defaultColors };
  if (typeof module !== 'undefined') module.exports = root.ComiketCatalog;
})(typeof window !== 'undefined' ? window : globalThis);
