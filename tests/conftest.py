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


@pytest.fixture(autouse=True)
def _no_k_table_of_this_pc(request, monkeypatch):
    """A K factor table in this PC's models folder (drawing/ktable.py) must not change what the tests draw; the K table
    tests set their own."""
    if request.module.__name__ == "test_k_table":
        return
    monkeypatch.delenv("HBCAD_K_TABLE", raising=False)
    kt = sys.modules.get("ktable")
    if kt is None:
        d = os.path.join(HERE, "..", "drawing")
        if d not in sys.path:
            sys.path.insert(0, d)
        try:
            import ktable as kt
        except ImportError:
            return
    monkeypatch.setattr(kt, "models_home", lambda *a, **k: None)
