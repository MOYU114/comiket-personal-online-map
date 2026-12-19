"""M27 desktop venue gate fold structural regressions."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
INDEX = (ROOT / "static/index.html").read_text()
CSS = (ROOT / "static/hall_entrances.css").read_text()
JS = (ROOT / "static/core/hall_entrances.js").read_text()


class M27DesktopGateFoldTests(unittest.TestCase):
    def test_desktop_gate_is_closed_by_default_and_controls_panel(self):
        self.assertIn('id="venueGateToggle"', INDEX)
        self.assertIn('aria-expanded="false"', INDEX)
        self.assertIn('id="venueGatePanel" hidden', INDEX)
        self.assertIn('aria-controls="venueGatePanel"', INDEX)
        self.assertIn('gatePanel.hidden = !gateOpen', JS)

    def test_gate_contains_existing_venue_controls_and_m24_mobile_hook(self):
        self.assertIn('id="dayOrigin"', INDEX)
        self.assertIn('id="hallPanel"', INDEX)
        self.assertIn('mountHallSettings()', JS)
        self.assertIn('data-action="confirm"', JS)
        self.assertIn('data-action="cancel"', JS)
        self.assertIn('data-action="pick"', JS)
        self.assertIn('本届通行规则', JS)

    def test_desktop_overlay_does_not_change_map_and_list_flow(self):
        self.assertIn('.venue-gate-panel { position: absolute;', CSS)
        self.assertIn('.venue-gate-panel[hidden] { display: none; }', CSS)
        self.assertIn('@media (max-width: 768px)', CSS)
        self.assertIn('.venue-gate-control, .venue-gate-panel { display: contents; }', CSS)
        styles = (ROOT / "static/styles.css").read_text()
        self.assertIn('.workspace {', styles)
        self.assertIn('.list-scroll { max-height:', styles)
        self.assertIn('overflow-y: auto;', styles)


if __name__ == "__main__":
    unittest.main()
