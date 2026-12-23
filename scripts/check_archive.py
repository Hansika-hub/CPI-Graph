"""Reject private or machine-specific files in the reviewer archive."""
from pathlib import PurePosixPath
import sys
from zipfile import ZipFile

BLOCKED = {".venv", ".venv313", "__pycache__", ".pytest_cache", ".DS_Store",
           ".env", ".git", "Extras", "ontology-reviews.db"}
REQUIRED = {"review.py", "pyproject.toml", ".github/workflows/ci.yml",
            "src/cpigraph/ui/history_app.py", "src/cpigraph/ui/workspace.css",
            "src/cpigraph/ui/workspace.js", "src/cpigraph/workspace.py", "history/history.sqlite",
            "src/cpigraph/nl2sql.py", "history/expanded-history.sqlite",
            "history/expanded-sources.zip", "history/expansion_manifest.json", "scripts/expand_geography.py"}


def check(path):
    with ZipFile(path) as archive:
        if archive.testzip():
            raise ValueError("Archive contains corrupt data")
        names = set(archive.namelist())
        for name in names:
            parts = PurePosixPath(name).parts
            if BLOCKED.intersection(parts) or any(p.endswith(".egg-info") for p in parts):
                raise ValueError(f"Unwanted archive entry: {name}")
        missing = {"cpi-graph/" + name for name in REQUIRED} - names
        if missing:
            raise ValueError(f"Missing reviewer files: {sorted(missing)}")
    print(f"Archive verified: {len(names)} entries, no blocked files")


if __name__ == "__main__":
    check(sys.argv[1])
