"""M22: shared insert-order logic on fictional one-day stations (Node runtime)."""
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = r"""
const assert = require('node:assert/strict');
const list = require('./static/core/route_editor_list.js');
const groups = require('./static/core/route_groups.js');
const keys = ['alpha', 'bravo', 'charlie', 'delta', 'echo', 'foxtrot'];
const booth = (id, extra = {}) => ({id, artist: id, booth: id, day: 1, priority: 'A', bought: false, ...extra});
const steps = (rows = keys.map(booth)) => rows.map((b, i) => ({booth_id: b.id, order: i + 1, booth: b}));
const det = (rows = keys.map(booth), extra = {}) => ({steps: steps(rows), locks: [], selected: null, index: 2, day: 1, ...extra});
const ids = rows => rows.map(b => b.id);
function land(details, position) {
  const plan = list.resolvePosition(details, position);
  return plan ? groups.move(details.steps.map(s => s.booth), details.locks, details.selected,
    plan.from, plan.to, false) : null;
}
"""


class MergeOrderLogicTests(unittest.TestCase):
    def run_js(self, source):
        script = FIXTURE + "\n(async () => {\n" + source + "\n})().catch(error => {console.error(error); process.exitCode = 1;});"
        result = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_destination_labels_and_single_source_order(self):
        self.run_js(r"""
        const info = list.destinations(det());
        assert.equal(info.current, 3);
        assert.equal(info.reason, "");
        assert.deepEqual(info.options.map(o => o.position), [1, 2, 4, 5, 6]);
        assert.deepEqual(info.options.map(o => o.label),
          ['移到第 1 位', '移到第 2 位', '移到第 4 位', '移到第 5 位', '移到第 6 位']);
        assert(info.options.every(o => Number.isInteger(o.value) && o.value >= 0));
        assert.equal(list.resolvePosition(det(), 3), null);
        """)

    def test_insert_shifts_everyone_and_tail_head(self):
        self.run_js(r"""
        assert.deepEqual(land(det(keys.map(booth), {index: 4}), 2),
          ['alpha', 'echo', 'bravo', 'charlie', 'delta', 'foxtrot']);
        assert.deepEqual(land(det(keys.map(booth), {index: 0}), 6),
          ['bravo', 'charlie', 'delta', 'echo', 'foxtrot', 'alpha']);
        assert.deepEqual(land(det(keys.map(booth), {index: 5}), 1),
          ['foxtrot', 'alpha', 'bravo', 'charlie', 'delta', 'echo']);
        for (const bad of [0, 7, 1.5, '', 'x', null]) {
          assert.throws(() => list.resolvePosition(det(), bad), /请输入 1～6/);
        }
        """)

    def test_locked_chain_and_bought_station_are_protected(self):
        self.run_js(r"""
        const locks = [['bravo', 'charlie']];
        const info = list.destinations(det(keys.map(booth), {locks}));
        assert(info.options.length > 0);
        for (const option of info.options) {
          const result = land(det(keys.map(booth), {locks}), option.position);
          assert.equal(new Set(result).size, 6);
          assert(result.indexOf('bravo') + 1 === result.indexOf('charlie'), '锁链未拆分');
        }
        const bought = keys.map((key, i) => booth(key, {bought: i === 2}));
        assert.equal(list.destinations(det(bought, {index: 2})).reason, '已买站或相连锁链保持原位');
        assert.throws(() => list.resolvePosition(det(bought, {index: 2}), 1), /已买站|保护|选区/);
        const chain = list.destinations(det(keys.map(booth), {index: 1, locks}));
        assert(chain.options.length > 0, '整段锁链应可一起移动');
        for (const option of chain.options) {
          const result = land(det(keys.map(booth), {index: 1, locks}), option.position);
          assert.equal(result.indexOf('bravo') + 1, result.indexOf('charlie'), '锁链未拆分');
        }
        """)

    def test_selected_range_and_cross_day_guard(self):
        self.run_js(r"""
        const selected = new Set(['bravo', 'charlie', 'delta']);
        const info = list.destinations(det(keys.map(booth), {selected, index: 2}));
        assert(info.options.every(o => o.position >= 2 && o.position <= 4));
        const otherDay = det(keys.map(booth), {index: 2, day: 2});
        let toast = '';
        assert.equal(list.apply({details: otherDay, position: 1, move: () => assert.fail('不应发起移动'),
          toast: message => { toast = message; }}), false);
        assert.match(toast, /跨天不混排/);
        """)

    def test_apply_uses_m20_draft_move_and_never_writes_directly(self):
        self.run_js(r"""
        const calls = [];
        assert.equal(list.apply({details: det(keys.map(booth), {index: 4}), position: 2,
          move: (...args) => calls.push(args), toast: () => assert.fail('不应报错')}), true);
        assert.deepEqual(calls, [[4, 1, false]]);
        const info = list.destinations(det(keys.map(booth), {index: 4}));
        const hit = info.options.find(o => o.position === 2);
        assert.equal(calls[0][1], hit.value);
        assert.equal(calls[0][2], false, '必须走 preview 草稿而不是直接写库');
        """)
