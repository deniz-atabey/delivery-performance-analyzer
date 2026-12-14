"""Smoke test: the Streamlit app runs end to end on the demo data (Streamlit AppTest)."""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")
DEMO = Path(__file__).resolve().parents[1] / "data" / "sample" / "olist_demo.csv"


@pytest.mark.skipif(not DEMO.exists(), reason="demo file not built")
def test_app_runs_on_demo_data():
    at = AppTest.from_file(APP, default_timeout=180).run()
    assert not at.exception
    assert [m.label for m in at.metric] == [
        "Delivered orders", "On-time rate", "Avg delay when late", "Avg delivery time", "Promise buffer"]
    assert at.metric[0].value == "96,470"
    assert [t.label for t in at.tabs] == ["Region", "Seller", "Category"]


@pytest.mark.skipif(not DEMO.exists(), reason="demo file not built")
def test_region_filter_and_upload_mode():
    at = AppTest.from_file(APP, default_timeout=180).run()
    at.sidebar.multiselect[0].set_value(["SP"]).run()
    assert not at.exception and at.metric[0].value == "40,494"
    at.sidebar.radio[0].set_value("Upload my own file").run()
    assert not at.exception
