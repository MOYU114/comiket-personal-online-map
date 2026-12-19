import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import sync_mobile_assets as sync


class MobileDraftAssets(unittest.TestCase):
    def test_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "bundle"
            sync.sync_mobile_assets(dest)
            html = (dest / "index.html").read_text()
            self.assertIn('src="./core/idb_drafts.js"', html)
            self.assertNotRegex(html, r'(src|href)="/[^/"]+\.(css|js)"')
            sw = (dest / "sw.js").read_text()
            for path in ["core/idb_drafts.js", "data/nav_graph_C109.json", "maps/e123.svg", "maps/e7.svg", "maps/w12.svg"]:
                self.assertIn("/" + path, sw)
                self.assertTrue((dest / path).is_file())
            source = Path(tmp) / "fixture"
            (source / "maps").mkdir(parents=True)
            (source / "maps/s12.svg").write_text("<svg/>")
            with patch.object(sync, "STATIC_DIR", source):
                sync.sync_mobile_assets(Path(tmp) / "fourth")
            self.assertTrue((Path(tmp) / "fourth/maps/s12.svg").is_file())
