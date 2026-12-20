"""Translate user-supplied catalog checklists and spreadsheets into editable rows."""
from __future__ import annotations

import csv
import io
import re
from datetime import date

from .config import load_event_config
from .coords import load_booth_cells, resolve_booth_coords, to_half_width
from .db import (
    CSV_FIELDS,
    _parse_heat_override,
    _parse_popularity_preset,
    parse_links,
    sanitize_http_url,
    unsanitize_csv_cell,
)

HEADER = ['Header', 'ComicMarketCD-ROMCatalog']
DEFAULT_COLORS = {str(index): 'B' for index in range(10)}
DEFAULT_COLORS.update(dict(zip('1234', 'SABC')))
ALIASES = {
    'artist': '画师 作者 執筆者名 ペンネーム author', 'circle': '社团 サークル名 サークル',
    'day': '日期 参加日 日目 曜日', 'booth': '展位 スペース 配置 space',
    'priority': '优先级 優先度 色', 'links': '链接 url x twitter pixiv',
    'notes': '备注 補足', 'memo': 'メモ',
}
FIELDS = {alias: field for field in CSV_FIELDS for alias in [field, *ALIASES.get(field, '').split()]}
METRICS = ('followers', 'post_likes', 'post_retweets', 'post_bookmarks')


def _reader(text):
    return csv.reader(io.StringIO(text.lstrip('\ufeff'), newline=''))


def decode(raw_bytes):
    first = next(_reader(raw_bytes.splitlines()[0].decode('ascii', 'ignore')), []) if raw_bytes else []
    encodings = ['utf-8-sig', 'cp932', 'euc_jp']
    if first[:2] == HEADER and len(first) > 3:
        label = re.sub('[-_ ]', '', first[3].lower())
        codec = {'utf8': 'utf-8-sig', 'shiftjis': 'cp932', 'sjis': 'cp932', 'cp932': 'cp932',
                 'windows31j': 'cp932', 'eucjp': 'euc_jp'}.get(label)
        if not codec:
            raise ValueError('不支持的 CSV 编码')
        encodings = [codec]
    for encoding in encodings:
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError('无法解码 CSV，请检查编码')


def detect_format(raw_bytes):
    header = next(_reader(decode(raw_bytes) if isinstance(raw_bytes, bytes) else raw_bytes), [])
    if header[:2] == HEADER:
        return 'comiket_checklist'
    return 'planner' if header and all(name in CSV_FIELDS for name in header) else 'generic'


def color_map(overrides=None):
    overrides = {} if overrides is None else overrides
    if not isinstance(overrides, dict) or any(key not in DEFAULT_COLORS or value not in ('S', 'A', 'B', 'C')
                                              for key, value in overrides.items()):
        raise ValueError('无效的色号映射')
    return {**DEFAULT_COLORS, **overrides}


def _day(value, config):
    value = to_half_width(value).strip().removesuffix('曜日').removesuffix('日目')
    for entry in config['days']:
        weekday = '月火水木金土日'[date.fromisoformat(entry['date']).weekday()]
        if value in (weekday, entry['date'], str(entry['day'])):
            return entry['day']
    return None


def _preview(kind, name='', mismatch=False):
    return dict(format=kind, rows=[], event_name=name, event_mismatch=mismatch, colors=[], column_map={}, warnings=[])


def _place(row, config, cell=None, half=''):
    if cell:
        row['booth'] = f"{cell['hall']} {cell['block']}-{cell['number']:02d}{half}"
        row.update(hall=cell['hall'], map_id=cell['map_id'], x=cell[half][0], y=cell[half][1],
                   ax=cell['aisle_xy'][0], ay=cell['aisle_xy'][1])
    elif row.get('booth'):
        resolved = resolve_booth_coords(row['booth'], config)
        if resolved and resolved['exact']:
            row.update({key: resolved[key] for key in ('booth', 'hall', 'map_id', 'x', 'y', 'ax', 'ay')})
            cell = resolved
    row['status'] = 'day_mismatch' if not row['day'] else 'ok' if cell else 'booth_unresolved'


def parse_checklist(text, event_config, cells, overrides=None):
    reader = _reader(text)
    header = next(reader)
    name = header[2] if len(header) > 2 else ''
    result = _preview('comiket_checklist', name, name.replace('ComicMarket', 'C') != event_config['event_code'])
    mapping = color_map(overrides)
    colors, groups = {}, {}
    for line, fields in enumerate(reader, 2):
        if not fields:
            continue
        fields += [''] * max(0, 22 - len(fields))
        kind = fields[0]
        if kind == 'Color' and fields[1] in mapping:
            colors[fields[1]] = fields[4]
        if kind not in ('Circle', 'UnKnown'):
            continue
        row = dict.fromkeys(METRICS)
        row.update(source_line=line, booth='', links=[], priority='B', notes='')
        if kind == 'UnKnown':
            row.update(circle=fields[1], artist=fields[3] or fields[1], memo=fields[4],
                       day=event_config['days'][0]['day'], priority='NONE', status='booth_unresolved')
            result['rows'].append(row)
            continue
        color = fields[2] if fields[2] in mapping else '0'
        colors.setdefault(color, '')
        row.update(circle=fields[10], artist=fields[12] or fields[10], day=_day(fields[5], event_config),
                   notes='\n'.join(filter(None, [fields[13], fields[16]])), memo=fields[17],
                   color=color, priority=mapping[color])
        for value in [fields[14], *fields[22:]]:
            for url in re.findall(r'https?://[^\s<>"|]+', value, re.I):
                link = dict(label='参考', url=url)
                if sanitize_http_url(url) and link not in row['links']:
                    row['links'].append(link)
        area, block, number = [to_half_width(value).strip().upper() for value in fields[6:9]]
        if area == '南':
            block = block.lower()
        maps = {'東': ('e123', 'e7'), '西': ('w12',), '南': ('s12',)}.get(area, ())
        half = {'0': 'a', '1': 'b'}.get(fields[21].strip(), 'ab')
        space = int(number) if re.fullmatch('[0-9]{1,3}', number) else 0
        cell = next((cells[f'{zone}:{block}:{space}'] for zone in maps if f'{zone}:{block}:{space}' in cells), None)
        base = (fields[5], area, block, space)
        keys = [(*base, 'serial', fields[1])] if fields[1] else []
        if row['circle']:
            keys.append((*base, 'name', row['circle'], row['artist']))
        prev = next((groups[key] for key in keys if key in groups), None)
        if prev and cell:
            if not prev['booth'].endswith(half) or prev['booth'].endswith('ab'):
                _place(prev, event_config, cell, 'ab')
            prev['links'].extend(link for link in row['links'] if link not in prev['links'])
            continue
        for key in keys:
            groups[key] = row
        _place(row, event_config, cell, half)
        if not cell:
            row['booth'] = f'{area} {block}-{number}{half}'
        result['rows'].append(row)
    result['colors'] = [dict(number=key, description=colors[key], priority=mapping[key]) for key in sorted(colors)]
    return result


def parse_generic(text, column_map=None, event_config=None):
    config = event_config or load_event_config()
    reader = _reader(text)
    header = next(reader, [])
    result = _preview(detect_format(text))
    if column_map is not None and not isinstance(column_map, dict):
        raise ValueError('列映射格式错误')
    for name in header:
        alias = ''.join(name.lower().split())
        default = name if result['format'] == 'planner' else FIELDS.get(alias, '')
        field = (column_map or {}).get(name, default)
        if field and field not in CSV_FIELDS:
            raise ValueError('列映射字段错误')
        result['column_map'][name] = field
    for line, fields in enumerate(reader, 2):
        if not any(fields):
            continue
        row = dict(source_line=line, links=[], booth='', priority='A', circle='', artist='')
        for name, value in zip(header, fields):
            field = result['column_map'][name]
            if field == 'links':
                row['links'].extend(parse_links(value))
            elif field:
                row[field] = unsanitize_csv_cell(value)
        row['artist'] = row['artist'] or row['circle']
        row['day'] = _day(row.get('day', '1'), config)
        row['priority'] = DEFAULT_COLORS.get(row['priority'], row['priority'].upper())
        row_warnings = []
        if row.get('heat_override') not in (None, ''):
            raw_ho = row['heat_override']
            try:
                row['heat_override'] = _parse_heat_override(raw_ho, strict=True)
            except ValueError:
                row['heat_override'] = None
                row_warnings.append(f'第 {line} 行手动热度分「{raw_ho}」无效，已按空值处理')
        if row.get('popularity_preset') not in (None, ''):
            raw_pp = row['popularity_preset']
            try:
                row['popularity_preset'] = _parse_popularity_preset(raw_pp, strict=True)
            except ValueError:
                row['popularity_preset'] = None
                row_warnings.append(f'第 {line} 行热度档位「{raw_pp}」无效，已按空值处理')
        if row_warnings:
            row['warnings'] = row_warnings
            result['warnings'].extend(row_warnings)
        _place(row, config)
        result['rows'].append(row)
    return result


def preview(text, column_map=None, overrides=None):
    config = load_event_config()
    if detect_format(text) == 'comiket_checklist':
        return parse_checklist(text, config, load_booth_cells(config['event_code']), overrides)
    return parse_generic(text, column_map, config)


def confirmed_rows(rows):
    if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
        raise ValueError('没有可导入的行')
    days = [entry['day'] for entry in load_event_config()['days']]
    result, seen = [], {}
    for raw in rows:
        row = {key: raw[key] for key in CSV_FIELDS if key in raw}
        if row.get('day') not in days:
            raise ValueError('请先修正日期')
        if not (row.get('artist') or row.get('circle') or row.get('booth')):
            raise ValueError('请先指定画师、社团或展位列')
        row['artist'] = row.get('artist') or row.get('circle', '')
        if any(not isinstance(row.get(key, ''), str) for key in ('artist', 'circle', 'booth', 'handle')):
            raise ValueError('请检查导入行的名称和展位')
        if 'heat_override' in row:
            row['heat_override'] = _parse_heat_override(row['heat_override'], strict=False)
        if 'popularity_preset' in row:
            row['popularity_preset'] = _parse_popularity_preset(row['popularity_preset'], strict=False)
        resolved = resolve_booth_coords(row['booth']) if row.get('booth') else None
        if resolved and resolved['exact']:
            row.update({key: resolved[key] for key in ('booth', 'hall', 'map_id', 'x', 'y', 'ax', 'ay')})
        elif not row.get('booth') or raw.get('status') == 'booth_unresolved':
            row.update(priority='NONE', map_id='pending')
        if not row.get('handle') and row.get('booth') and row.get('circle') not in (None, '', '（未填社团）'):
            key = (row['day'], row['booth'], row['circle'].strip().lower())
            if key in seen:
                previous = seen[key]
                links = parse_links(previous.get('links'))
                links.extend(link for link in parse_links(row.get('links')) if link not in links)
                previous.update(row, links=links)
                continue
            seen[key] = row
        result.append(row)
    return result
