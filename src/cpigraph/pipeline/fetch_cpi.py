"""Download CPI API pages without altering the source records. Python 3.10+."""
import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API = "https://api.mospi.gov.in/api/cpi/getCPIData"


def get(url):
    headers = {"Accept": "application/json"}
    if token := os.getenv("MOSPI_TOKEN"):
        headers["Authorization"] = "Bearer " + token
    with urlopen(Request(url, headers=headers), timeout=45) as response:
        return response.read()


DIVISIONS = {f"{i:02}" for i in range(1, 12)} | {"13"}
REQUIRED = DIVISIONS | {"GENERAL"}


def cached_pages(root):
    pages = {}
    for log in sorted(root.glob("retry-*/sources.txt"), key=lambda p: p.stat().st_mtime):
        for line in log.read_text().splitlines():
            parts = line.split()
            if len(parts) == 2 and Path(parts[0]).name == parts[0]:
                pages[parts[1]] = log.parent / parts[0]
    return pages


def month_rows(folder, fetch, year, month, label, cache):
    found = {}
    for page in range(1, 9):
        query = dict(base_year=2024, series="Current", year=year,
                     month_code=month, limit=100, page=page, Format="JSON", sector_code=3)
        url = API + "?" + urlencode(query)
        saved = cache.get(url)
        reuse = saved and saved.is_file() and saved.stat().st_size > 0
        print(year, label, "page", page, "cached" if reuse else "requesting", flush=True)
        raw = saved.read_bytes() if reuse else fetch(url)
        payload = json.loads(raw)
        if reuse and not payload.get("data"):
            raw = fetch(url)
            payload = json.loads(raw)
        name = f"{year}-{month:02}-all-states-{page}.json"
        (folder / name).write_bytes(raw)
        rows = payload.get("data")
        if payload.get("statusCode") is False or not isinstance(rows, list):
            raise ValueError(f"Unexpected response in {name}")
        with (folder / "sources.txt").open("a") as log:
            print(name, url, file=log)
        for r in rows:
            if (str(r["year"]), r["month"], str(r["base_year"]), r["series"]) != (
                    str(year), label, "2024", "Current"):
                raise ValueError(f"Unexpected filters in {name}")
            if r["state"] != "All India" or r["sector"] != "Combined":
                continue
            if any(r.get(k) for k in ("group", "class", "sub_class", "item")):
                continue
            code = r.get("code")
            if code is None and r.get("division") == "CPI (General)":
                code = "GENERAL"
            if code not in REQUIRED:
                continue
            if code in found:
                raise ValueError(f"Duplicate {code} in {name}")
            found[code] = dict(r, code=code)
        meta = payload.get("meta_data", {})
        if REQUIRED <= found.keys() or not rows or page >= int(meta.get("totalPages") or 8):
            break
    return found


def download(folder, fetch=get):
    from tempfile import mkdtemp
    cache = cached_pages(folder)
    if folder.exists():
        folder = Path(mkdtemp(prefix="retry-", dir=folder))
    else:
        folder.mkdir(parents=True)
    print("Saving to", folder)
    combined, missing = [], []
    for year in (2025, 2026):
        for month, label in [(9, "September"), (10, "October")]:
            found = month_rows(folder, fetch, year, month, label, cache)
            combined.extend(found.values())
            print(year, label, len(found), "/ 13 headline and division rows")
            if REQUIRED - found.keys():
                missing.append(f"{label} {year}: {sorted(REQUIRED - found.keys())}")
    target = folder / ("partial.json" if missing else "api.json")
    target.write_text(json.dumps({"data": combined}, ensure_ascii=False))
    if missing:
        raise ValueError(f"Missing All India Combined codes {missing}. See {target}")
    print("Saved", target, "(CFPI requires a separate source)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=Path("incoming"))
    try:
        download(parser.parse_args().folder)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Download stopped: {error}\n")
