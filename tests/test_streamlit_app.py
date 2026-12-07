"""Headless Streamlit AppTest verification across multipage navigation."""

from __future__ import annotations

from pathlib import Path
from streamlit.testing.v1 import AppTest

ENTRY = str(Path(__file__).resolve().parent.parent / "streamlit_app.py")


def test_streamlit_pages_load_without_exceptions() -> None:
    at = AppTest.from_file(ENTRY, default_timeout=25).run()
    assert not at.exception

    for page_path in (
        "app_pages/workflow.py",
        "app_pages/questionnaire.py",
        "app_pages/calculator.py",
        "app_pages/conflicts.py",
        "app_pages/audit_and_benchmark.py",
    ):
        at.switch_page(page_path).run(timeout=25)
        assert not at.exception, f"Exception on {page_path}: {at.exception}"
