# CPI Graph — Explaining India’s consumer price inflation

![Python 3.13 recommended](https://img.shields.io/badge/Python-3.13_recommended-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B?logo=streamlit&logoColor=white)
![SQLite](https://img.shields.io/badge/Data-SQLite-003B57?logo=sqlite&logoColor=white)
![NetworkX](https://img.shields.io/badge/Graph-NetworkX-41454A)

**CPI Graph** is an interactive workspace for exploring India’s Consumer Price Index (CPI). Ask a question in plain English, follow the calculation back to the Ministry of Statistics and Programme Implementation (MoSPI) data, and inspect the categories behind a change in inflation.

[Quick start](#quick-start) · [Walkthrough](#guided-walkthrough) · [Architecture](#architecture) · [Data coverage](#data-coverage) · [Testing](#testing-and-evaluation)

## Inside the workspace

![CPI Graph showing October 2026 headline inflation of 6.09%, the January–October trend and the execution trace](Demo_app.jpg)


**What drove the October increase?** The archived All India Combined release puts provisional inflation at 6.09%, up from 5.54% in September. Food and beverages accounted for **77.4% of the reconstructed rise**. The distinction matters when reproducing the calculation.

| Calculation | Result |
| --- | ---: |
| Change between the two published inflation rates | +0.55 percentage points |
| Change reconstructed from rounded index values | +0.5398 percentage points |
| Food and beverages contribution to that change | +0.4180 percentage points |
| Share of the reconstructed change | 0.4180 ÷ 0.5398 ≈ 77.4% |

The two totals differ because the published rates and the underlying indices are rounded separately. The **Integrity checks** view exposes the contributions and the remaining difference.

## Quick start

Use **Python 3.13** and Git. The first installation needs internet access. The bundled archive and guided replay work offline after setup.

```sh
git clone https://github.com/Hansika-hub/CPI-Graph.git
cd CPI-Graph
```

| Platform | Run from the repository root |
| --- | --- |
| macOS or Linux | `python3.13 review.py` |
| Windows | `py -3.13 review.py` |

The [launcher](review.py) creates or reuses `.venv`, installs dependencies, checks four release cases and runs the critical regression tests. Open **[localhost:8502](http://127.0.0.1:8502/)** when the dashboard starts. Press Ctrl+C to stop it.

- **Already installed?** Add `--skip-install` to the launch command.
- **Port busy?** Add `--port 8521` and open [localhost:8521](http://127.0.0.1:8521/).
- **Missing `.venv/bin/python`?** Run the launcher from the directory containing `review.py` before using `make ui`.

## Guided walkthrough

Select **Deterministic replay** and choose a scenario under **Guided walkthrough**. No API key is required.

| Scenario | What to inspect |
| --- | --- |
| Headline CPI | Open **Answer** for the October rate, **Data** for the observations and **Query** for the database read. |
| Inflation drivers | Compare the food contribution with the net change. Look for divisions that offset the increase. |
| Oil transmission | Follow a possible route from oil prices to consumer prices. Inspect the available monthly pairs before interpreting the relationship. |
| Row limit | See how the workspace handles a request that exceeds the output budget. |

For an item-level example, open **Consumer basket** and follow tomato through its parent categories. Adding an item’s contribution to its parent’s contribution would count the item twice.

## Asking your own questions

| Mode | How it works | Default archive |
| --- | --- | --- |
| Deterministic replay | Uses saved plans and local templates, then reads the archive again. | Original |
| Live run | Gemini selects a structured operation. Python checks the arguments, binds SQL parameters and calculates the answer. Known questions can fall back to local plans. | Original |
| Dynamic SQL | Gemini generates a read-only SQLite query using the available schema and coverage. The workspace validates the query and returns rows with a trace. | Expanded |

Configure **Gemini settings** in the dashboard or set `GEMINI_API_KEY` in your environment for model-assisted queries. The provider receives the question and relevant catalogue or schema information. Keep credentials out of version control. Check the trace to see whether a provider call ran.

### Try a geographic comparison

In **Dynamic SQL**, ask:

> Which top 5 States or Union Territories recorded the highest Combined CPI (General) inflation rate in September 2026?

The recorded example returned the following ranking.

| Rank | State or union territory | Year-on-year inflation |
| ---: | --- | ---: |
| 1 | Puducherry | 6.86% |
| 2 | Tamil Nadu | 6.81% |
| 3 | Odisha | 6.71% |
| 4 | Madhya Pradesh | 6.68% |
| 5 | Telangana | 6.64% |

To verify the result, check that the query selects September 2026, Combined, General and the year-on-year rate. Exclude the All India aggregate before sorting. A query can execute successfully while ranking the wrong measure.

## Architecture

```mermaid
flowchart TD
    CPI["MoSPI CPI · API and releases"] --> A["Layer A · Data infrastructure"]
    WPI["WPI · Excel"] --> A
    DOC["Methodology documents"] --> A
    A --> INGEST["Ingest, normalize and store"]

    subgraph OFF["Layer B · Offline knowledge construction"]
        PROFILE["Data profiling · Column values, types, keys and patterns"]
        PROFILE --> STRUCT["Structural discovery · Joins and hierarchy"]
        PROFILE --> SEM["Semantic discovery · Definitions and hypotheses"]
        STRUCT --> CHECK["Validation and certification"]
        SEM --> CHECK
        CHECK --> REVIEW["Deterministic checks and human review"]
        REVIEW --> PUB["Publish approved knowledge for this snapshot"]
    end
    INGEST --> PROFILE

    subgraph KNOW["Data and knowledge layer"]
        OBS["SQLite observations"]
        TREE["Structural hierarchy"]
        HYP["Economic hypotheses"]
        KPI["KPI rules"]
    end
    PUB --> KNOW

    subgraph ONLINE["Layer B · Online reasoning"]
        PLAN["Gemini · Natural language to structured plan"]
        PLAN --> SQL["SQL · Data retrieval"]
        PLAN --> PY["Python · Calculations"]
        PLAN --> NX["NetworkX · Graph paths"]
        SQL --> RESULT["Verified analytical result"]
        PY --> RESULT
        NX --> RESULT
        RESULT --> EVIDENCE["Evidence, provenance and uncertainty"]
    end
    KNOW --> PLAN
    EVIDENCE --> C["Layer C · Presentation"]
    C --> OUTPUT["Answers, charts and execution traces"]
```


### How the semantic layer works

1. **Construct the ontology.** The [constructor](src/cpigraph/ontology.py) profiles SQLite tables and checks candidate joins against key uniqueness and value coverage. For CPI, the [hierarchy builder](src/cpigraph/ontology_hierarchy.py) uses classification codes to propose parents and checks for cycles and a single General root. The national hierarchy has 668 categories and 667 parent links.
2. **Attach evidence.** [Domain sources](src/cpigraph/domain_sources.py) connect proposed meanings to source material. A reviewer can inspect and accept or reject proposals. The [publication](src/cpigraph/history_publication.py) ties accepted definitions to a specific data snapshot so a changed archive can be checked again.
3. **Define the calculation.** [KPI proposals](src/cpigraph/kpi_proposals.py) connect a measure definition to a calculator. For year-on-year inflation, the [engine](src/cpigraph/engine.py) compares the same category, geography and sector twelve months apart using `100 × (current index / year-ago index − 1)`. A monthly change uses the previous month instead.
4. **Explain the change.** The [decomposition](src/cpigraph/decomposition.py) uses scope-specific weights and the prior-year headline index to express contributions in percentage points. The [economic evidence](src/cpigraph/economic_evidence.py) path keeps hypotheses about transmission separate from the basket hierarchy.
5. **Expose the execution.** The [workspace](src/cpigraph/workspace.py) records planning, semantic resolution, routing and answer generation. The [SQL validator](src/cpigraph/nl2sql.py) restricts generated queries to permitted reads. Inspect generated SQL for scope, joins and arithmetic before relying on a result.

### Technology stack

| Component | Technology and role |
| --- | --- |
| Interface | Streamlit, JavaScript and CSS for the workspace, charts and trace |
| Calculation | Python and decimal arithmetic for rates, weights and contributions |
| Storage | SQLite for observations, source records and semantic metadata |
| Graph analysis | NetworkX for graph traversal and structural checks |
| Language model | Optional Gemini integration for planning and SQL generation |
| Verification | Python regression tests, archived release cases and GitHub Actions |

## Data coverage

The bundled CPI series uses **2024 as the base year**. Coverage depends on the month, geography, sector and category.

| Archive | CPI observations | Typical use |
| --- | ---: | --- |
| `history/history.sqlite` | 16,840 | National history, selected state and sector slices, guided examples |
| `history/expanded-history.sqlite` | 37,784 | Geographic rankings and selected cross-sector and monthly comparisons |

The expanded archive includes September 2026 Combined headline rates for **36 states and union territories**, August 2026 Rural food observations for **35**, and Tamil Nadu Combined headline indices for **January–October 2026**. Chandigarh returned no Rural rows for that August. Missing observations must not be treated as zero.

See the [coverage manifest](history/expansion_manifest.json) for request outcomes, preserved values and archive hashes.

## Testing and evaluation

Run checks without starting the dashboard. On Windows, replace `python3.13` with `py -3.13`.

```sh
python3.13 review.py --check-only
python3.13 review.py --check-only --full-tests
```

The four release checks test specific published figures. The regression suite covers application behaviour. A separate [saved comparison](reports/current-replay.json) scored **11/13 for each route** when relational tools and graph access received the same plans and edges. This comparison measures those routes under shared inputs. It does not estimate accuracy on unseen natural-language questions.

## Limitations

- **Economic interpretation.** A graph path represents a possible transmission mechanism. In the oil example, 21 paired observations fall short of the 24 required for the downstream check.
- **Definitions.** A request for core inflation needs explicit exclusions and a weighting convention. Different choices can produce different answers.
- **Historical scope.** The bundled snapshot ends in October 2026. Later releases require ingestion and validation.

## Project structure

| Path | Contents |
| --- | --- |
| [src/cpigraph/](src/cpigraph/) | Semantic rules, query planning, calculations and graph operations |
| [src/cpigraph/ui/](src/cpigraph/ui/) | Dashboard and ontology review interfaces |
| [src/cpigraph/pipeline/](src/cpigraph/pipeline/) | Collection, ingestion and archive builds |
| [src/cpigraph/evaluation/](src/cpigraph/evaluation/) | Replays, planner comparisons and evidence evaluation |
| [history/](history/) | Databases, source bundles and snapshot publications |
| [tests/](tests/) | Regression and integration checks |
| [scripts/](scripts/) | Geographic expansion and review packaging |

