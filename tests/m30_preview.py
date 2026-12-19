"""Run M30 end-to-end checks on an isolated demo database and capture evidence."""
from pathlib import Path
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.review_screenshots import LocalApp, _node_env

if __name__ == '__main__':
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    app = LocalApp()
    try:
        app.start()
        app.seed()
        job = dict(base=app.base, cookies=app.cookies(), out=str(out.resolve()))
        subprocess.run(['node', 'tests/m30_browser.js'], cwd=ROOT, env=_node_env(),
                       input=json.dumps(job), text=True, check=True)
    finally:
        app.stop()
