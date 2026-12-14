from pathlib import Path
import pytest
from cpigraph import db
from cpigraph.importer import import_dir

FIX = Path(__file__).resolve().parents[1] / "data" / "fixtures"
G = ("Toyland", "Combined", 2024)


@pytest.fixture
def conn():
    c = db.connect()
    import_dir(c, FIX)
    return c
