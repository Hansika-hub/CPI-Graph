import json
from urllib.parse import parse_qs, urlsplit
import pytest
from cpigraph.pipeline.fetch_cpi import download


def fake(url):
    q = parse_qs(urlsplit(url).query)
    assert "state_code" not in q and q["sector_code"] == ["3"]
    assert urlsplit(url).path == "/api/cpi/getCPIData"
    row = dict(year=q["year"][0], month={"9":"September","10":"October"}[q["month_code"][0]],
               state="All India", sector="Combined", series="Current", base_year="2024", index="100")
    rows = [dict(row, code=None, division="CPI (General)")]
    rows += [dict(row, code=f"{i:02}") for i in [*range(1,12),13]]
    return json.dumps(dict(data=rows,meta_data=dict(totalPages=235))).encode()


def test_stop_and_cache(tmp_path):
    calls = []
    download(tmp_path, lambda url: calls.append(url) or fake(url))
    assert len(calls) == 4
    rows = json.loads(next(tmp_path.glob("retry-*/api.json")).read_text())["data"]
    assert len(rows) == 52 and rows[0]["code"] == "GENERAL"
    download(tmp_path, lambda url: pytest.fail("cache miss"))


def test_pages(tmp_path):
    def split(url):
        d = json.loads(fake(url))
        d["data"] = d["data"][:5] if "&page=1&" in url else d["data"][5:]
        return json.dumps(d).encode()
    download(tmp_path/"raw", split)
    assert len((tmp_path/"raw/sources.txt").read_text().splitlines()) == 8


@pytest.mark.parametrize("mode", ["wrong_scope","empty","missing"])
def test_partial(tmp_path, mode):
    def bad(url):
        d = json.loads(fake(url))
        d["meta_data"]["totalPages"] = 1
        if mode == "wrong_scope":
            d["data"][0]["sector"] = "Urban"
        elif mode == "empty":
            d["data"] = []
        else:
            d["data"].pop()
        return json.dumps(d).encode()
    with pytest.raises(ValueError, match="Missing All India"):
        download(tmp_path/"raw", bad)
    assert not (tmp_path/"raw/api.json").exists()
