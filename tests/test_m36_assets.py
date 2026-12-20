import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import db
from scripts import sync_mobile_assets as sync


class OfflinePlans(unittest.TestCase):
    def test_rebuild(self):
        if __package__:
            from .test_m29_waypoints import Waypoints
        else:
            from test_m29_waypoints import Waypoints
        case = Waypoints()
        self.addCleanup(case.doCleanups)
        case.setUp()
        path = case.path()
        point = path['visits'][0]
        path['controls'] = [dict(x=point['x'], y=point['y'], slot=0)]
        payload = dict(config=db.load_event_config(), path=path, booths=[s['booth'] for s in case.route['steps']])
        subprocess.run(['node', '-e', '''
const assert = require('node:assert/strict');
const {config,path,booths} = JSON.parse(require('fs').readFileSync(0));
global.ComiketRouter = require('./static/core/router.js');
global.ComiketRoutePlan = require('./static/core/route_plan.js');
const d = require('./static/core/idb_drafts.js');
const ids = booths.map(b=>b.id);
const row = {graph_version:'old',manual_paths:[path],ordered_ids:ids,route:{day:1,edit:{fixed:true}}};
path.pts = [{x:-1,y:-1}];
const route = d.rebuild(row,booths.slice().reverse(),1,config);
assert.deepEqual(route.steps.map(s=>s.booth_id),ids);
assert.equal(route.total_stay_mins,7);
assert.deepEqual(route.manual_paths[0].visits,path.visits);
assert.equal(route.manual_paths[0].controls.length,1);
assert.deepEqual(d.order(booths,1,ids.slice(1)),[...ids.slice(1),ids[0]]);
const key = (id,event_code,day)=>d.key({user:{id},config:{event_code},day});
assert.equal(new Set([key(1,'A',1),key(2,'A',1),key(1,'B',1),key(1,'A',2)]).size,4);
assert.equal(d.restore({draft_version:3}).readOnly,true);
const fresh = booths.map(b => ({...b, route_order:0})).reverse();
assert.deepEqual(d.rebuild(null,fresh,1,config).steps.map(s=>s.booth_id),ids.slice().reverse());
const nav = require('./data/nav_graph_C109.json');
global.__COMIKET_NAV_GRAPH__ = {...nav, graph_version:'current'};
const cached = {...row, graph_version:'current', booths:JSON.stringify(booths),
  route:{...route, marker:'cached', ticket_type:'early'}};
assert.equal(d.rebuild(cached,booths,1,config).marker,'cached');
const later = d.rebuild(cached,booths,1,config,'pm');
assert.equal(later.marker,undefined);
assert.equal(later.ticket_type,'pm');
assert.equal(later.total_stay_mins,7);
const moved = d.rebuild(cached,booths.slice(2),1,config);
assert.equal(moved.marker,undefined);
assert.equal(moved.edit.invalid_manual_paths.length,1);
assert.equal(moved.total_stay_mins,0);
assert.equal(moved.warnings.some(w=>w.message.includes('手绘')),true);
// Missing graph versions never inherit the shell build ID.
global.__CMK_BUILD__='current';
delete global.__COMIKET_NAV_GRAPH__.graph_version;
assert.equal(d.rebuild(cached,booths,1,config).marker,undefined);
const preview=global.ComiketRoutePlan.previewLocal({day:1,version:route.edit.version,ordered_ids:ids,
  locks:[],manual_paths:route.manual_paths,request_id:9},booths,route,config);
assert.equal(preview.route.total_stay_mins,7);
assert.equal(preview.request_id,9);
assert.throws(()=>global.ComiketRoutePlan.previewLocal({day:1,version:'obsolete'},booths,route,config));
'''], input=json.dumps(payload), text=True, check=True)


class MobileDraftAssets(unittest.TestCase):
    def test_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "bundle"
            sync.sync_mobile_assets(dest)
            html = (dest / "index.html").read_text()
            self.assertIn('src="./core/idb_drafts.js"', html)
            self.assertNotRegex(html, r'(src|href)="/[^/"]+\.(css|js)"')
            sw = (dest / "sw.js").read_text()
            for path in ["core/idb_drafts.js", "data/nav_graph_C109.json", "maps/e123.svg", "maps/e7.svg", "maps/w12.svg", "maps/s12.svg"]:
                self.assertIn("/" + path, sw)
                self.assertTrue((dest / path).is_file())
            source = Path(tmp) / "fixture"
            (source / "maps").mkdir(parents=True)
            (source / "maps/s12.svg").write_text("<svg/>")
            with patch.object(sync, "STATIC_DIR", source):
                sync.sync_mobile_assets(Path(tmp) / "fourth")
            self.assertTrue((Path(tmp) / "fourth/maps/s12.svg").is_file())
