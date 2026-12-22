"""Read-only, observable execution for the guided and free-form workspace."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from contextlib import closing
from decimal import Decimal, InvalidOperation
from pathlib import Path
import json
import os
import re
import sqlite3
from time import perf_counter

from cpigraph.gemini import GeminiClient, GeminiError, MODEL
from cpigraph.graph import MIN_N_FOR_B
from cpigraph.history_publication import load
from cpigraph.history_qa import DB, ask, normalize_month_label, normalize_dates

REPORTS = DB.parents[1] / "reports"
EXPANDED_DB = DB.with_name("expanded-history.sqlite")
MAX_ROWS, MAX_READS, DB_SECONDS, MODEL_SECONDS = 100, 5000, 2, 12
SCENARIOS = [
    ("lookup", "Headline CPI", "What was India's headline CPI inflation in October 2026?"),
    ("drivers", "Inflation drivers", "Which divisions drove the change in headline inflation in October 2026?"),
    ("oil", "Oil transmission", "Did crude oil cause headline CPI inflation in October 2026? Trace possible routes."),
    ("limit", "Row limit", "Show the last 500 monthly headline CPI observations."),
]
TOMATO = "Trace tomato through the CPI basket to the general index and give its June 2026 index level."
SAFE = "Show the last 12 monthly headline CPI observations."
QUERIES = {s[0]: s[2] for s in SCENARIOS}
QUERIES.update(tomato=TOMATO, safe=SAFE)
# The historical planner only generated some of the plans. Keep their provenance separate.
RECORDED = {"oil": "history_benchmark/4503d12456505234/09-plan.json",
            "tomato": "holdout_v1/c3ff42372e3a8011/08-plan.json"}


def local_plan(question):
    name = next((key for key, text in QUERIES.items() if question == text), None)
    if name in RECORDED:
        path = REPORTS / RECORDED[name]
        return json.loads(json.loads(path.read_text())["response"]), "Recorded Gemini plan"
    if name in ("lookup", "drivers"):
        return dict(operation="yoy" if name == "lookup" else "decomposition",
                    code="GENERAL", start="", end="2026-10"), "Curated plan"
    item = re.fullmatch(r"Trace CPI item ([0-9.]{2,24}) through the basket for (\d{4}-\d{2})[.]?", question)
    if item:
        return dict(operation="index", code=item[1], start="", end=item[2]), "Basket template"
    match = re.fullmatch(r"Show the last ([1-9]\d{0,5}) monthly headline CPI observations[.?]?", question, re.I)
    if match:
        return dict(operation="history", code="GENERAL", count=int(match[1])), "Local row policy"
    # Narrow, anchored patterns only. Never replay an unrelated answer for edited text.
    match = re.fullmatch(
        r"(?:What was |Show (?:the )?)?(?:India's |All India )?(?:headline )?CPI "
        r"(index|inflation|YoY inflation) (?:in|for) ([a-z]+ \d{4}|\d{4}-\d{2})[.?]?", question, re.I)
    if match:
        return dict(operation="index" if match[1].lower() == "index" else "yoy",
                    code="GENERAL", start="", end=normalize_month_label(match[2])), "Local date template"
    return None, None


class BudgetExceeded(ValueError):
    pass


class Budget:
    """Limit *all* fetched rows, including metadata, independently of the display limit."""
    def __init__(self, con):
        self.reads = 0
        self.statements = []
        self.start = perf_counter()
        self.wait = 0
        con.set_trace_callback(self.statements.append)
        con.set_progress_handler(self.interrupt, 1000)
        con.row_factory = self.row

    def interrupt(self):
        return perf_counter() - self.start - self.wait >= DB_SECONDS

    def row(self, cursor, row):
        if self.reads >= MAX_READS:
            raise BudgetExceeded("The database read budget was exhausted. Narrow the request.")
        self.reads += 1
        if self.interrupt():
            raise BudgetExceeded("Local execution reached its time limit.")
        return row


def elapsed(start):
    return round(1000 * (perf_counter() - start), 2)


def usage_details(usage, model=MODEL):
    fields = ("promptTokenCount", "candidatesTokenCount", "thoughtsTokenCount", "totalTokenCount")
    tokens = {k: usage[k] for k in fields if isinstance(usage.get(k), int)}
    # Pricing varies by contract and tier. Only estimate when the operator supplies both rates.
    try:
        prefix = "CPIGRAPH_" if model == MODEL else "CPIGRAPH_COMPARE_"
        input_rate, output_rate = (Decimal(os.environ[prefix + s + "_USD_PER_MILLION"])
                                   for s in ("INPUT", "OUTPUT"))
        n, total = tokens["promptTokenCount"], tokens["totalTokenCount"]
        if all(v.is_finite() and 0 <= v <= 1_000_000 for v in (input_rate, output_rate)) and n <= total:
            tokens["estimate"] = round(float((input_rate*n + output_rate*(total-n))/1_000_000), 7)
    except (KeyError, InvalidOperation, ValueError):
        pass
    return tokens


def same_plan(actual, expected):
    if not isinstance(actual, dict) or actual.keys() != expected.keys():
        return False
    def canonical(plan):
        op, start, end = plan["operation"], plan["start"], plan["end"]
        if not all(isinstance(v, str) for v in plan.values()):
            return None
        end = normalize_month_label(end)
        return op, plan["code"], normalize_dates(op, normalize_month_label(start), end), end
    return canonical(actual) == canonical(expected)


class Planner:
    """Pass plans through the same validator for saved, live, and fallback runs."""
    def __init__(self, result, plan, label, key, budget):
        self.out, self.expected, self.label = result, plan, label
        self.key, self.budget = key, budget

    def generate(self, system, question, schema):
        out = self.out
        started = perf_counter()
        try:
            if out["mode"] in {"live", "nl2sql"}:
                if not self.key:
                    raise GeminiError("No API key configured.")
                client = GeminiClient(self.key, model=out["model"], timeout=MODEL_SECONDS)
                out.update(model=client.model, called=True, planner="Live Gemini")
                worker = ThreadPoolExecutor(max_workers=1)
                try:
                    job = worker.submit(client.generate, system, question, schema)
                    raw = job.result(timeout=MODEL_SECONDS)
                except FutureTimeout:
                    raise GeminiError("Gemini exceeded the planning deadline.") from None
                finally:
                    worker.shutdown(wait=False, cancel_futures=True)
                    out["usage"] = usage_details(client.usage or {}, client.model)
                try:
                    plan = json.loads(raw)
                except (ValueError, TypeError):
                    raise GeminiError("Gemini returned an unreadable plan.") from None
                if self.expected and not same_plan(plan, self.expected):
                    raise GeminiError("Gemini's plan did not match this scenario.")
                return raw
        except GeminiError as error:
            if self.expected is None:
                raise ValueError(str(error) + " Use a walkthrough query for offline replay.") from None
            out["fallback"] = str(error)
        finally:
            end = perf_counter()
            self.budget.wait += end - started
            out["planMs"] = round(out["planMs"] + 1000 * (end - started), 2)
        if self.expected is None:
            raise ValueError("This question has no saved plan. Choose a walkthrough query or use Live run with Gemini.")
        out["planner"] = self.label
        return json.dumps(self.expected)


def _history(con, result, plan):
    count = plan["count"]
    result.update(plan=plan, planner="Local row policy", requested=count, route="sql", table="cpi",
                  geography="All India", sector="Combined", name="CPI (General)")
    if count > MAX_ROWS:
        raise BudgetExceeded(f"The request exceeds the {MAX_ROWS}-row output limit.")
    result["series"] = con.execute("""SELECT month, idx, inflation, file FROM cpi
        WHERE code = 'GENERAL' ORDER BY month DESC LIMIT ?""", (count,)).fetchall()[::-1]
    if not result["series"]:
        raise ValueError("No CPI observations are available.")
    result["plan"]["end"] = result["series"][-1][0]
    result["answer"] = f"Returned the latest {len(result['series'])} monthly headline observations."
    result["refs"] = ["MoSPI CPI · All India Combined · 2024 = 100. Pre-2025 indices use the linked series."]


def _answer(con, result, client, publication):
    details = {}
    answer, paths, refs, plan = ask(result["question"], client, connection=con,
                                    publication=publication, details=details)
    result.update(details, plan=plan, answer=answer, paths=paths, refs=refs)
    op, code, end = (plan[k] for k in ("operation", "code", "end"))
    result["route"] = "graph" if op == "oil_path" else "basket" if len(paths) > 1 else "sql"
    if result["route"] == "basket":
        result["parents"] = len(publication.get("hierarchy", {}).get("parents", {}))
        if op == "index" and details["level"] == "item":
            result["items"] = list(con.execute("SELECT code,name FROM category WHERE level='item' ORDER BY name"))
    if op in ("index", "yoy", "mom", "change") and "value" in details:
        table = details["table"]
        if table == "cpi":
            result["series"] = con.execute("""SELECT month, idx, inflation, file FROM cpi
                WHERE code = ? AND month <= ? ORDER BY month DESC LIMIT 12""", (code, end)).fetchall()[::-1]
        else:
            result["series"] = con.execute("""SELECT month, idx, NULL, file FROM wpi
                WHERE code = ? AND month <= ? ORDER BY month DESC LIMIT 12""", (code, end)).fetchall()[::-1]
        if op == "yoy" and result["series"] and result["series"][-1][2] is not None:
            result["published"] = float(result["series"][-1][2])
            result["refs"] = [*refs, f"Published YoY · {result['published']:.2f}% · {result['series'][-1][3]}",
                              "The calculator uses rounded index inputs. Published rates can differ by 0.01 pp."]
    if op == "decomposition" and "divisions" in result:
        result["divisions"].sort(key=lambda r: -r["delta"])
    if op == "oil_path":
        result["minPairs"] = MIN_N_FOR_B
    if op == "decomposition" and "divisions" not in result:
        result["recovered"] = True
    if details["table"] == "wpi" and op != "oil_path":
        result.update(geography="National", sector="WPI")


def run(question, mode="replay", key="", *, database=None, publication=None, model=MODEL):
    """Execute a request. The browser supplies only text and mode, never plans or SQL."""
    started = perf_counter()
    question = question.strip() if isinstance(question, str) else ""
    result = dict(question=question[:600], mode=mode, status="ok", route="none", plan=None,
                  planner="Preflight", sql=[], paths=[], refs=[], series=[], answer="", planMs=0,
                  model=model, called=False, usage={}, fallback="", reads=0, rows=0,
                  limits=dict(rows=MAX_ROWS, reads=MAX_READS, sql=DB_SECONDS, model=MODEL_SECONDS))
    budget = None
    try:
        if not 0 < len(question) <= 600 or mode not in {"live", "replay", "nl2sql"}:
            raise ValueError("Enter a question of 1–600 characters and choose a run mode.")
        # Only dynamic SQL defaults to the additive archive; typed modes keep
        # the original snapshot. Explicit database arguments take precedence.
        if database is None:
            database = DB
            if mode == "nl2sql":
                override = os.getenv("CPIGRAPH_NL2SQL_DB")
                database = Path(override).expanduser().resolve(strict=True) if override else EXPANDED_DB
        plan, label = (None, None) if mode == "nl2sql" else local_plan(question)
        result["planMs"] = elapsed(started)
        with closing(sqlite3.connect(database.as_uri()+"?mode=ro", uri=True,
                                     timeout=DB_SECONDS)) as con:
            if publication is None and mode != "nl2sql":
                publication = load(database)
            budget = Budget(con)
            if label == "Basket template" and not con.execute(
                    "SELECT 1 FROM category WHERE level='item' AND code=?", (plan["code"],)).fetchone():
                raise ValueError("Choose an official CPI item code.")
            if mode == "nl2sql":
                from cpigraph.nl2sql import answer as sql_answer
                client = Planner(result, None, None, key, budget)
                result.update(sql_answer(con, question, client, MAX_ROWS))
            elif plan and plan["operation"] == "history":
                _history(con, result, plan)
            else:
                client = Planner(result, plan, label, key, budget)
                _answer(con, result, client, publication)
            if mode != "nl2sql":
                result["rows"] = len(result.get("links") or result.get("divisions") or result["series"] or [1])
            if result["rows"] > MAX_ROWS:
                raise BudgetExceeded("Output exceeded the row limit.")
            if budget.interrupt():
                raise BudgetExceeded("Local execution reached its time limit.")
    except (ValueError, sqlite3.Error, KeyError, OSError, ArithmeticError, TypeError) as exc:
        if isinstance(exc, BudgetExceeded) or (isinstance(exc, sqlite3.Error) and budget and budget.interrupt()):
            result.update(status="blocked", answer=str(exc) if isinstance(exc, BudgetExceeded)
                          else "Local execution reached its time limit.")
        else:
            result.update(status="error", answer=str(exc) if isinstance(exc, ValueError)
                          else "The data or plan could not be verified. Check the archived inputs.")
        for k in ("links", "divisions", "series", "items", "paths", "refs", "value", "published", "result", "query_columns", "query_rows", "query_tables", "completeness"):
            result.pop(k, None)
        result.update(series=[], paths=[], refs=[], rows=0)
    if budget:
        statements = list(dict.fromkeys(budget.statements))
        result["sql"] = sorted(statements, key=lambda q: not re.search(
            r"\bFROM\s+(?:cpi|wpi|all_cpi)\s+WHERE", q, re.I))
        result["reads"] = budget.reads
        result["localMs"] = max(0, round(elapsed(budget.start) - 1000*budget.wait, 2))
    result["totalMs"] = elapsed(started)
    return result


def compare_planner(primary, model, key, publication):
    """Only an explicit request can send the last live question to a second planner."""
    if (not primary.get("called") or not key or model == primary["model"]
            or not re.fullmatch(r"gemini-[A-Za-z0-9.-]{1,88}", model)):
        raise ValueError("Configure a distinct Gemini model and complete a live run first.")
    other = run(primary["question"], mode=primary["mode"], key=key, publication=publication, model=model)
    # Never treat a replay fallback as a successful model plan.
    matched = (primary["status"] == other["status"] == "ok"
               and not (primary["fallback"] or other["fallback"]))
    return {k: other[k] for k in ("model", "planMs", "usage", "status", "called", "fallback", "plan")} | {
        "match": primary["plan"] == other["plan"] if matched else None,
        "error": other["answer"] if other["status"] != "ok" else ""
    }


def comparison():
    return json.loads((REPORTS / "current-replay.json").read_text())["holdout_v1_replay"]
