import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "..", "tools"))

import pytest


@pytest.fixture(autouse=True)
def _test_requester(monkeypatch):
    """Drawings need the requester's initials (drawing/settings.py); tests use a test person, never the PC's file."""
    monkeypatch.setenv("DRAWING_INITIALS", "TP")


@pytest.fixture(autouse=True)
def _drawing_units_reset():
    """the drawing engine keeps the units of the drawing being built in a module global (dwg.UNITS); a test that sets them
    must not change the next test's drawing, so it is put back to 'not set' after every test."""
    yield
    dwg = sys.modules.get("dwg")
    if dwg is not None and hasattr(dwg, "set_units"):
        dwg.set_units(None)
    if dwg is not None and hasattr(dwg, "slot_style"):
        dwg.slot_style()      # and the way slots are sized (dwg.SLOT) goes back to the default
