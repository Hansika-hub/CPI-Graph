"""Bundle only reviewer inputs, working code, source records and tests."""
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED,ZipFile
import argparse

ROOT=Path(__file__).resolve().parents[1]
FILES="""README.md review.py .streamlit/config.toml .env.example .github/workflows/ci.yml scripts/check_archive.py docs/ONTOLOGY_ROADMAP.md Makefile pyproject.toml .gitignore
scripts/package_review.py scripts/expand_geography.py history/history.sqlite history/sources.zip history/basket.graphml
history/expanded-history.sqlite history/expanded-sources.zip history/expansion_manifest.json
history/audit.json history/semantic-publication.json reports/current-replay.json reports/wpi-semantic-pilot.json""".split()
PATTERNS=["src/cpigraph/ui/*.js","src/cpigraph/ui/*.css","src/cpigraph/**/*.py","tests/*.py","examples/*.py","data/real/*","data/scopes/*",
          "data/eval/*","data/fixtures/**/*","snapshots/october/*","reports/frozen_v1/*",
          "reports/history_benchmark/4503d12456505234/*.json","reports/holdout_v1/c3ff42372e3a8011/*.json",
          "reports/benchmark/e2c5119ef8295166/summary.json"]
def package(destination):
    paths={ROOT/name for name in FILES}
    for pattern in PATTERNS:
        paths.update(p for p in ROOT.glob(pattern) if p.is_file() and not p.name.startswith(".") and "__pycache__" not in p.parts)
    with NamedTemporaryFile(dir=destination.parent,delete=False) as temp:
        tmp=Path(temp.name)
    try:
        with ZipFile(tmp,"w",compression=ZIP_DEFLATED) as archive:
            for file in sorted(paths):
                archive.write(file,"cpi-graph/"+file.relative_to(ROOT).as_posix())
        with ZipFile(tmp) as archive:
            if archive.testzip(): raise ValueError("Unreadable reviewer archive")
        tmp.replace(destination)
    finally:
        tmp.unlink(missing_ok=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("destination",type=Path,default=ROOT.parent/"CPI-Review.zip",nargs="?")
    package(parser.parse_args().destination)
