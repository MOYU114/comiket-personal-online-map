"""M20 draft state and submission scopes with a fictional provider."""
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = r"""
const assert = require('node:assert/strict');
const core = require('./static/core/route_editor.js');
const keys = ['alpha', 'bravo', 'charlie', 'delta', 'echo', 'foxtrot'];
function sample(edit = {}) {
  return {
    day: 1, entry: {id: 'north'}, ticket_type: 'pm', preferred_side: 'left',
    steps: keys.map(id => ({booth_id: id, booth: {id, bought: id === 'delta'}})),
    edit: {version: 'plan-a', side_version: 'side-a', fixed: true, legacy: false,
      context_changed: false, locks: [], invalid_locks: [], ...edit},
  };
}
function open(base, overrides = {}) {
  const requests = [], saved = [], errors = [];
  const reply = body => ({request_id: body.request_id, groups: [], route: {
    ...base, preferred_side: body.preferred_side || base.preferred_side,
    steps: body.ordered_ids?.map(id => base.steps.find(step => step.booth_id === id)) || base.steps,
    edit: body.locks ? {...base.edit, locks: body.locks, invalid_locks: []} : base.edit,
  }});
  const send = async body => { requests.push(body); return reply(body); };
  const provider = {previewRoute: send, confirmRoute: send};
  const editor = core.create({provider, render() {}, getIdentity: () => 'demo',
    onSaved: (result, order) => saved.push(order), onError: message => errors.push(message), ...overrides});
  editor.begin(base);
  return {editor, requests, saved, errors, provider, reply};
}
"""


class RouteEditorStateTests(unittest.TestCase):
    def run_js(self, source):
        script = FIXTURE + "\n(async () => {\n" + source + "\n})().catch(error => {console.error(error); process.exitCode = 1;});"
        result = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_confirm_legacy_entry_ticket_without_moving(self):
        self.run_js(r"""
        for (const edit of [{legacy: true}, {context_changed: true}, {fixed: false}]) {
          const {editor, requests, saved} = open(sample(edit));
          assert.equal(editor.changes().order, true);
          await editor.save();
          assert.deepEqual(requests, [{request_id: 1, day: 1, entry: 'north', ticket: 'pm',
            ordered_ids: keys, version: 'plan-a', locks: [], unlocked: []}]);
          assert.deepEqual(saved, [true]);
        }
        for (const base of [sample(), {...sample({legacy: true}), steps: []}]) {
          const {editor, requests} = open(base);
          await editor.save();
          assert.equal(requests.length, 0);
        }
        """)

    def test_side_only_does_not_confirm_day(self):
        self.run_js(r"""
        for (const edit of [{}, {fixed: false}, {legacy: true}, {context_changed: true}]) {
          const {editor, requests, saved} = open(sample(edit));
          editor.prefer('right');
          assert.deepEqual(editor.changes(), {side: true, order: false});
          await editor.save();
          assert.deepEqual(requests, [{request_id: 1, day: 1, side_version: 'side-a', preferred_side: 'right'}]);
          assert.deepEqual(saved, [false]);
        }
        """)

    def test_side_only_restores_entry_preview_without_repeating_write(self):
        self.run_js(r"""
        for (const failRead of [false, true]) {
          const base = sample({legacy: true});
          const displayed = [];
          const {editor, requests, errors, provider} = open(base, {onSaved: result => displayed.push(result.route)});
          const confirm = provider.confirmRoute;
          provider.confirmRoute = async body => {
            const result = await confirm(body);
            result.route.entry = {id: 'default'};
            result.route.ticket_type = 'early';
            result.route.edit = {...base.edit, side_version: 'side-b'};
            return result;
          };
          const reads = [];
          provider.planRoute = async options => {
            reads.push(options);
            if (failRead) throw new Error('模拟读取失败');
            return {...base, preferred_side: 'right', edit: {...base.edit, side_version: 'side-b'}};
          };
          editor.prefer('right');
          await Promise.all([editor.save(), editor.save()]);
          assert.equal(requests.length, 1);
          assert.deepEqual(reads, [{day: 1, entryId: 'north', ticketType: 'pm'}]);
          assert.equal(displayed.length, 1);
          assert.equal(displayed[0].ticket_type, failRead ? 'early' : 'pm');
          assert.equal(displayed[0].preferred_side, 'right');
          assert.equal(editor.state, null);
          if (failRead) assert.match(errors[0], /已保存/);
          else assert.equal(errors.length, 0);
        }
        """)

    def test_mixed_explicit_or_reordered_and_retry(self):
        self.run_js(r"""
        for (const includeDay of [false, true]) {
          const {editor, requests, provider, saved} = open(sample({legacy: true}));
          editor.prefer('right');
          if (!includeDay) await editor.move(0, 1, true);
          assert.equal(editor.changes(includeDay).order, true);
          const draft = editor.state.route;
          const confirm = provider.confirmRoute;
          provider.confirmRoute = async () => { throw new Error('模拟写入失败'); };
          await editor.save(includeDay);
          assert.equal(editor.state.route, draft);
          assert.equal(editor.state.saving, false);
          provider.confirmRoute = confirm;
          await editor.save(includeDay);
          const body = requests.at(-1);
          assert.deepEqual(body.ordered_ids, draft.steps.map(step => step.booth_id));
          assert.equal(body.ticket, 'pm');
          assert.equal(body.entry, 'north');
          assert.equal(body.side_version, 'side-a');
          assert.equal(body.preferred_side, 'right');
          assert.deepEqual(saved, [true]);
        }
        """)

    def test_invalid_lock_requires_release_but_not_for_side_only(self):
        self.run_js(r"""
        const locks = [['gone', 'alpha']];
        for (const steps of [sample().steps, []]) {
          const base = {...sample({locks, invalid_locks: locks, context_changed: true}), steps};
          const {editor, requests, saved} = open(base);
          await editor.preview({strategy: 'smart'});
          await editor.save();
          assert.equal(requests.length, 0);
          await editor.preview({locks: []});
          assert.deepEqual(requests[0].unlocked, locks);
          assert.equal(editor.changes().order, true);
          editor.undo();
          assert.deepEqual(editor.state.route.edit.invalid_locks, locks);
          editor.prefer('right');
          await editor.save(true);
          assert(!('ordered_ids' in requests[1]));
          assert.deepEqual(saved, [false]);
        }
        """)

    def test_stale_preview_and_confirmation_retain_draft(self):
        self.run_js(r"""
        for (const phase of ['preview', 'confirm']) {
          for (const field of ['request_id', 'day', 'entry', 'ticket']) {
            const {editor, provider, saved, reply} = open(sample({legacy: true}));
            const draft = editor.state.route;
            provider[phase + 'Route'] = async body => {
              const result = reply(body);
              if (field === 'request_id') result.request_id++;
              if (field === 'day') result.route.day++;
              if (field === 'entry') result.route.entry = {id: 'west'};
              if (field === 'ticket') result.route.ticket_type = 'early';
              return result;
            };
            if (phase === 'preview') await editor.move(0, 1, true);
            else await editor.save();
            assert.equal(editor.state.route, draft);
            assert(editor.state.error);
            assert(!editor.state.saving && !editor.state.previewing);
            assert.deepEqual(saved, []);
          }
        }
        """)

    def test_context_conflict_and_late_save_after_reset(self):
        self.run_js(r"""
        for (const reset of [true, false]) {
          let current = true, finish;
          const {editor, provider, saved, reply} = open(sample({legacy: true}), {isBaseCurrent: () => current});
          provider.confirmRoute = body => new Promise(resolve => { finish = () => resolve(reply(body)); });
          const saving = editor.save();
          if (reset) { editor.reset(); editor.begin(sample()); }
          else current = false;
          finish();
          await saving;
          assert.equal(editor.state.conflict, !reset);
          assert.equal(editor.state.saving, false);
          assert.equal(editor.state.route.edit.legacy, !reset);
          assert.deepEqual(saved, []);
        }
        const {editor, provider, requests} = open(sample({legacy: true}));
        provider.previewRoute = async () => { throw Object.assign(new Error('已过期'), {code: 'ROUTE_CONFLICT'}); };
        await editor.move(0, 1, true);
        editor.prefer('right');
        await editor.save();
        assert.equal(editor.state.error, '已过期');
        assert.equal(requests.length, 0);
        """)

    def test_range_uses_current_order_skips_bought_and_does_not_expand_locks(self):
        self.run_js(r"""
        const {editor, requests} = open(sample({locks: [['alpha', 'bravo']]}));
        await editor.move(5, 4, true);
        editor.select(new Set(['foxtrot']));
        editor.selectRange('foxtrot', 'bravo');
        editor.selectRange('charlie', 'foxtrot');
        editor.prefer('right');
        await editor.preview({strategy: 'strict'});
        assert.deepEqual(requests.at(-1).selected_ids.sort(), ['bravo', 'charlie', 'foxtrot']);
        """)

    def test_prepare_veto_blocks_edit_reset_and_move(self):
        self.run_js(r"""
        const handlers = {};
        const element = id => ({append() {}, addEventListener(event, listener) { handlers[id] = listener; }});
        global.window = {...element('window'), ComiketRouteEditor: core};
        global.document = {...element('document'), createElement: element, getElementById: element, querySelectorAll: () => []};
        require('./static/core/route_editor_ui.js');
        let blocked = 0;
        const ui = {day: 1, route: sample()};
        const view = window.ComiketRouteEditorUI.create({ui, provider: {}, render: assert.fail, toast: assert.fail,
          prepare() { blocked++; return false; }});
        handlers.btnRouteEdit();
        handlers.btnResetOrder();
        await view.move(0, 1, true);
        assert.equal(blocked, 3);
        assert.equal(view.visible(), ui.route);
        assert.equal(view.leave(), true);
        """)
