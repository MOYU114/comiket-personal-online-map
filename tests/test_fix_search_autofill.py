"""Regression tests for fix-search-autofill:
- Prevents browser password managers from autofilling email into #searchInput
- Isolates #pwdCurrent/#pwdNew/#pwdConfirm in a dedicated <form id="pwdForm" autocomplete="off">
- Resets search/filter state on login (onAuthSuccess) and logout (clearSessionState)
- Clears delayed unfocused email autofill in loadUserData / input handler
- Renders active filter summary + CSP-safe one-click #btnResetListFilters button on empty results
"""
from __future__ import annotations

import json
import re
import subprocess
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"


class _DomNode:
    def __init__(self, tag: str, attrs: dict[str, str | None], parent: "_DomNode | None") -> None:
        self.tag = tag
        self.attrs = attrs
        self.parent = parent
        self.children: list[_DomNode] = []


class _SimpleDomParser(HTMLParser):
    VOID_TAGS = {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _DomNode("document", {}, None)
        self._stack: list[_DomNode] = [self.root]
        self.by_id: dict[str, _DomNode] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): v for k, v in attrs}
        node = _DomNode(tag.lower(), attr_map, self._stack[-1])
        self._stack[-1].children.append(node)
        node_id = attr_map.get("id")
        if node_id:
            self.by_id[node_id] = node
        if tag.lower() not in self.VOID_TAGS:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): v for k, v in attrs}
        node = _DomNode(tag.lower(), attr_map, self._stack[-1])
        self._stack[-1].children.append(node)
        node_id = attr_map.get("id")
        if node_id:
            self.by_id[node_id] = node

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx].tag == t:
                del self._stack[idx:]
                break


def _has_ancestor(node: _DomNode | None, *, tag: str | None = None, elem_id: str | None = None) -> bool:
    cur = node.parent if node else None
    while cur is not None:
        tag_ok = tag is None or cur.tag == tag
        id_ok = elem_id is None or cur.attrs.get("id") == elem_id
        if tag_ok and id_ok:
            return True
        cur = cur.parent
    return False


class TestFixSearchAutofill(unittest.TestCase):
    def test_search_input_and_password_form_isolation_in_html(self) -> None:
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        parser = _SimpleDomParser()
        parser.feed(html)

        # 1. #searchInput anti-autofill attributes
        search = parser.by_id.get("searchInput")
        self.assertIsNotNone(search, "#searchInput must exist in index.html")
        assert search is not None
        self.assertEqual(search.tag, "input")
        self.assertEqual(search.attrs.get("type"), "search")
        self.assertEqual(search.attrs.get("name"), "booth_filter_query")
        self.assertEqual(search.attrs.get("autocomplete"), "off")
        self.assertEqual(search.attrs.get("autocorrect"), "off")
        self.assertEqual(search.attrs.get("autocapitalize"), "off")
        self.assertEqual(search.attrs.get("spellcheck"), "false")
        self.assertEqual(search.attrs.get("data-lpignore"), "true")
        self.assertEqual(search.attrs.get("data-1p-ignore"), "true")
        self.assertEqual(search.attrs.get("data-form-type"), "other")
        self.assertFalse(_has_ancestor(search, elem_id="pwdForm"))

        # 2. #pwdForm isolation inside #pwdModalBackdrop
        pwd_form = parser.by_id.get("pwdForm")
        self.assertIsNotNone(pwd_form, "#pwdForm must exist in index.html")
        assert pwd_form is not None
        self.assertEqual(pwd_form.tag, "form")
        self.assertEqual(pwd_form.attrs.get("autocomplete"), "off")
        self.assertIn("novalidate", pwd_form.attrs)
        self.assertTrue(_has_ancestor(pwd_form, elem_id="pwdModalBackdrop"))

        # 3. Hidden username trap and all password inputs live inside #pwdForm
        trap = parser.by_id.get("pwdUsernameTrap")
        self.assertIsNotNone(trap, "#pwdUsernameTrap must exist inside #pwdForm")
        assert trap is not None
        self.assertEqual(trap.attrs.get("autocomplete"), "username")
        self.assertIn("readonly", trap.attrs)
        self.assertEqual(trap.attrs.get("tabindex"), "-1")
        self.assertEqual(trap.attrs.get("aria-hidden"), "true")
        self.assertTrue(_has_ancestor(trap, tag="form", elem_id="pwdForm"))

        for pwd_id in ("pwdCurrent", "pwdNew", "pwdConfirm"):
            node = parser.by_id.get(pwd_id)
            self.assertIsNotNone(node, f"#{pwd_id} must exist")
            assert node is not None
            self.assertEqual(node.attrs.get("type"), "password")
            self.assertTrue(
                _has_ancestor(node, tag="form", elem_id="pwdForm"),
                f"#{pwd_id} must be isolated inside <form id='pwdForm'>",
            )

        # 4. Button types inside #pwdModalBackdrop / #pwdForm
        self.assertEqual(parser.by_id["pwdModalClose"].attrs.get("type"), "button")
        self.assertEqual(parser.by_id["pwdModalCancel"].attrs.get("type"), "button")
        self.assertEqual(parser.by_id["btnPwdSave"].attrs.get("type"), "submit")
        self.assertTrue(_has_ancestor(parser.by_id["btnPwdSave"], tag="form", elem_id="pwdForm"))

        # 5. Strict CSP: zero inline onclick= in index.html and app.js templates
        self.assertNotIn("onclick=", html.lower())
        app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        self.assertNotRegex(app_js, re.compile(r"(?<![.\w])onclick\s*=", re.IGNORECASE))

    def test_css_supports_type_search_on_desktop_and_mobile(self) -> None:
        styles_css = (STATIC_DIR / "styles.css").read_text(encoding="utf-8")
        mobile_css = (STATIC_DIR / "mobile.css").read_text(encoding="utf-8")

        self.assertIn('input[type="search"]', styles_css)
        self.assertIn('.filter-row input[type="search"]', styles_css)
        self.assertIn(".list-empty-state", styles_css)
        self.assertIn(".sr-only-autofill", styles_css)
        self.assertIn('.filter-row input[type="search"]', mobile_css)

    def test_app_js_syntax_and_runtime_behavior_in_node(self) -> None:
        app_js_path = STATIC_DIR / "app.js"
        chk = subprocess.run(["node", "--check", str(app_js_path)], capture_output=True, text=True)
        self.assertEqual(chk.returncode, 0, f"node --check failed: {chk.stderr}")

        node_script = f"""
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");

const src = fs.readFileSync({json.dumps(str(app_js_path))}, "utf8");

// Extract helper functions and verify real app.js code behavior in a lightweight DOM sandbox
function extractFunction(code, signature) {{
  const start = code.indexOf(signature);
  assert(start !== -1, "Missing signature: " + signature);
  let i = code.indexOf("{{", start);
  let depth = 0;
  for (; i < code.length; i++) {{
    if (code[i] === "{{") depth++;
    else if (code[i] === "}}") {{
      depth--;
      if (depth === 0) return code.slice(start, i + 1);
    }}
  }}
  throw new Error("Unbalanced braces for " + signature);
}}

// Verify required wiring exists in static/app.js
assert(src.includes("resetListFilters(false)"), "resetListFilters(false) must be invoked");
assert(src.includes('document.getElementById("pwdForm").addEventListener("submit"'), "#pwdForm submit listener required");
assert(src.includes('searchInputEl.addEventListener("input", onSearchInputChange)'), "input listener required");
assert(src.includes('searchInputEl.addEventListener("search", onSearchInputChange)'), "search listener required");

const clearSessionSrc = extractFunction(src, "function clearSessionState()");
assert(clearSessionSrc.includes("resetListFilters(false)"), "clearSessionState must reset search/filters");

const onAuthSuccessSrc = extractFunction(src, "async function onAuthSuccess(user)");
assert(onAuthSuccessSrc.includes("resetListFilters(false)"), "onAuthSuccess must reset search/filters");

const loadUserDataSrc = extractFunction(src, "async function loadUserData()");
assert(loadUserDataSrc.includes("clearAutofilledSearchIfNeeded()"), "loadUserData must run delayed autofill guard");

const snippets = [
  'const PFILTER_LABELS = {{ ALL: "全部", SELECTED: "仅已选", SA: "仅 S+A", WALL: "仅壁摊", R18: "仅 R18" }};',
  extractFunction(src, "function escapeHtml(str)"),
  extractFunction(src, "function resetListFilters(rerender = false)"),
  extractFunction(src, "function clearAutofilledSearchIfNeeded()"),
  extractFunction(src, "function renderList()"),
  extractFunction(src, "function onSearchInputChange(e)"),
].join("\\n\\n");

// Build minimal interactive mock DOM
const elements = new Map();
function makeEl(id, extra = {{}}) {{
  const listeners = new Map();
  const classes = new Set();
  const el = {{
    id,
    value: "",
    innerHTML: "",
    dataset: {{}},
    classList: {{
      add: (c) => classes.add(c),
      remove: (c) => classes.delete(c),
      toggle: (c, force) => (force ? classes.add(c) : classes.delete(c)),
      contains: (c) => classes.has(c),
    }},
    addEventListener(evt, fn) {{
      if (!listeners.has(evt)) listeners.set(evt, []);
      listeners.get(evt).push(fn);
    }},
    dispatch(evt, payload = {{}}) {{
      for (const fn of (listeners.get(evt) || [])) fn(payload);
    }},
    querySelectorAll: () => [],
    ...extra,
  }};
  elements.set(id, el);
  return el;
}}

const searchInput = makeEl("searchInput");
const hallFilter = makeEl("hallFilter", {{ value: "ALL" }});
const listContainer = makeEl("listContainer");
const chipAll = makeEl("chipAll", {{ dataset: {{ pfilter: "ALL" }} }});
const chipSelected = makeEl("chipSelected", {{ dataset: {{ pfilter: "SELECTED" }} }});
chipAll.classList.add("active");

// Intercept dynamic #btnResetListFilters inside listContainer.innerHTML
let dynamicResetBtn = null;
Object.defineProperty(listContainer, "innerHTML", {{
  get() {{ return this._html || ""; }},
  set(v) {{
    this._html = String(v);
    if (this._html.includes('id="btnResetListFilters"')) {{
      dynamicResetBtn = makeEl("btnResetListFilters");
    }} else {{
      elements.delete("btnResetListFilters");
      dynamicResetBtn = null;
    }}
  }},
}});

const mockDocument = {{
  activeElement: null,
  getElementById: (id) => elements.get(id) || null,
  querySelectorAll: (sel) => (sel === "[data-pfilter]" ? [chipAll, chipSelected] : []),
}};

const sandbox = {{
  document: mockDocument,
  ui: {{
    user: {{ email: "demo.user@example.com" }},
    booths: [
      {{
        id: "b1", day: 1, hall: "東1", priority: "S", is_wall: true, is_r18: false,
        artist: "Alice", handle: "@alice", circle: "Wonder", booth: "東1 カ-15a",
        genre: "Original", characters: "Hero", notes: "New book", memo: "",
        budget_jpy: 2000, bought: false, exact: true,
      }},
    ],
    route: {{ steps: [] }},
    search: "",
    hallFilter: "ALL",
    pfilter: "ALL",
    sortBy: "route",
    viewMode: "card",
    selectedBoothId: null,
  }},
  visibleDayBooths: () => sandbox.ui.booths,
  prioMeta: (p) => ({{ S: {{ rank: 1, label: "S" }}, NONE: {{ rank: 9, label: "None" }} }}[p] || {{ rank: 5, label: p }}),
  renderTierTag: () => "",
  renderSafeLinks: () => "",
  renderHeatTag: () => "",
  safeHttpUrl: (u) => u,
  formatNum: (n) => String(n || 0),
  patchBooth: () => {{}},
  focusBooth: () => {{}},
  openEditBoothModal: () => {{}},
  console,
}};

vm.runInNewContext(snippets, sandbox);

// Test 1: Unfocused browser autofill with user email is automatically cleared
searchInput.value = "demo.user@example.com";
sandbox.ui.search = "demo.user@example.com";
mockDocument.activeElement = null;
assert.strictEqual(sandbox.clearAutofilledSearchIfNeeded(), true);
assert.strictEqual(searchInput.value, "");
assert.strictEqual(sandbox.ui.search, "");

// Test 2: Focused user explicitly typing email is NOT cleared
searchInput.value = "demo.user@example.com";
sandbox.ui.search = "demo.user@example.com";
mockDocument.activeElement = searchInput;
assert.strictEqual(sandbox.clearAutofilledSearchIfNeeded(), false);
assert.strictEqual(searchInput.value, "demo.user@example.com");

// Test 3: onSearchInputChange catches unfocused email autofill event
mockDocument.activeElement = null;
searchInput.value = "demo.user@example.com";
sandbox.onSearchInputChange({{ target: searchInput }});
assert.strictEqual(sandbox.ui.search, "");
assert.strictEqual(searchInput.value, "");
assert(listContainer.innerHTML.includes("Alice"), "List must show Alice after autofill cleared");

// Test 4: Empty filtered state escapes XSS payload and renders #btnResetListFilters
sandbox.ui.search = '<img src=x onerror=alert(1)>';
sandbox.ui.hallFilter = "東7";
sandbox.ui.pfilter = "SELECTED";
searchInput.value = sandbox.ui.search;
hallFilter.value = "東7";
chipAll.classList.remove("active");
chipSelected.classList.add("active");

sandbox.renderList();
assert(!listContainer.innerHTML.includes("<img src=x"), "XSS payload must be escaped");
assert(listContainer.innerHTML.includes("&lt;img src=x onerror=alert(1)&gt;"), "Escaped search term must be shown");
assert(listContainer.innerHTML.includes("展馆「東7」"), "Active hall filter must be shown");
assert(listContainer.innerHTML.includes("筛选「仅已选」"), "Active pfilter must be shown");
assert(listContainer.innerHTML.includes('id="btnResetListFilters"'), "Reset button must be rendered");
assert(!listContainer.innerHTML.toLowerCase().includes("onclick="), "Zero inline onclick allowed");
assert(dynamicResetBtn !== null, "Reset button element must be wired");

// Clicking #btnResetListFilters resets all filters and restores full booth list
dynamicResetBtn.dispatch("click");
assert.strictEqual(sandbox.ui.search, "");
assert.strictEqual(sandbox.ui.hallFilter, "ALL");
assert.strictEqual(sandbox.ui.pfilter, "ALL");
assert.strictEqual(searchInput.value, "");
assert.strictEqual(hallFilter.value, "ALL");
assert.strictEqual(chipAll.classList.contains("active"), true);
assert.strictEqual(chipSelected.classList.contains("active"), false);
assert(listContainer.innerHTML.includes("Alice"), "Full list must be restored after clicking reset");
"""
        proc = subprocess.run(["node", "-e", node_script], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, f"Node runtime test failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}")


if __name__ == "__main__":
    unittest.main()
