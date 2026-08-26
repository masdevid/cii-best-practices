"""Pytest fixtures for the cii-best-practices test suite."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT_PATH = (
    Path(__file__).resolve().parents[1]
    / "skills" / "cii-best-practices" / "scripts" / "cii_criteria.py"
)


@pytest.fixture(scope="session")
def cii():
    """Import scripts/cii_criteria.py as a module despite its nested path."""
    spec = importlib.util.spec_from_file_location("cii_criteria", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
