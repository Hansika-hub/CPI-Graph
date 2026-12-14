import json
import pytest
from cpigraph.mospi import build


@pytest.fixture
def source(tmp_path):
    meta = dict(state="Test", sector="Combined", release_id="toy", published="2026-11-12",
                source="synthetic", headline_code="H", cfpi_code="C",
                status={"2025-10": "final", "2026-10": "provisional"})
    (tmp_path / "release.json").write_text(json.dumps(meta))
    codes = [f"{i:02}" for i in range(1, 13)]
    (tmp_path / "divisions.csv").write_text("code,name,weight,source_page\n" + "".join(
        f"{c},Test {c},{12 if c == '01' else 8},toy p1\n" for c in codes))
    rows = [dict(state="Test", sector="Combined", base_year="2024", series="Current",
                 month="October", year=y, code=c, index=150 if c == "C" else v)
            for y, v in [(2025, 100), (2026, 105)] for c in codes + ["H", "C"]]
    rows.append(dict(rows[0], group="Food", index=999))
    return tmp_path, rows


@pytest.mark.parametrize("case", ["valid", "missing", "duplicate", "mismatch", "infinite"])
def test_snapshot(source, case):
    folder, rows = source
    out = folder / "ready"
    if case == "missing":
        rows.pop(0)
    elif case == "duplicate":
        rows.append(rows[0])
    elif case == "mismatch":
        rows[0]["index"] = 120
    elif case == "infinite":
        rows[0]["index"] = "Infinity"
    (folder / "api.json").write_text(json.dumps({"data": rows}))
    if case == "valid":
        report = build(folder, out)
        assert sum(report[1]["contributions_pp"].values()) == 5
        assert report[1]["residual_pp"] == 0
        assert len((out / "observations.csv").read_text().splitlines()) == 29
        with pytest.raises(FileExistsError):
            build(folder, out)
    else:
        with pytest.raises(ValueError):
            build(folder, out)
        assert not out.exists()
