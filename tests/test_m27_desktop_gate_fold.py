from pathlib import Path
import unittest


class VenueShellTests(unittest.TestCase):
    def test_no_gate_resources_or_controls(self):
        root = Path(__file__).resolve().parents[1] / 'static'
        for asset in ('core/hall_entrances.js', 'hall_entrances.css'):
            self.assertFalse((root / asset).exists())
        for file in ('index.html', 'app.js', 'sw.js', 'core/data_provider.js', 'core/route_editor_list.js'):
            self.assertNotRegex((root / file).read_text(), 'venueGate|dayOrigin|hallPanel|hall_entrances|venue/choices|入场起点')
        self.assertIn('route_editor', (root / 'index.html').read_text())
