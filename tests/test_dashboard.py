"""The committed Grafana dashboard must be exactly what tools/make_dashboard.py generates."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import make_dashboard  # noqa: E402


def test_committed_dashboard_matches_generator():
    assert make_dashboard.OUT.read_text(encoding="utf-8") == make_dashboard.render(), \
        "run: python tools/make_dashboard.py"


def test_panels_have_queries_and_unique_ids():
    dash = json.loads(make_dashboard.render())
    ids = [p["id"] for p in dash["panels"]]
    assert len(ids) == len(set(ids))
    assert all(t["expr"].strip() for p in dash["panels"] for t in p["targets"])
