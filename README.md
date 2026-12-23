# CPI Graph · India’s inflation explained

A semantic layer for MoSPI CPI that traces products through the consumer basket, calculates contributions to inflation and checks economic hypotheses against WPI and release evidence.

**October 2026 example** · Food and beverages accounted for 77.4% of the reconstructed rise in national headline inflation. The query workspace shows the calculation, traces a product through the published hierarchy and tests the limits of the oil-price evidence.

[Semantic engine](src/cpigraph/) · [Dashboard](src/cpigraph/ui/) · [Data pipeline](src/cpigraph/pipeline/) · [Evaluation](src/cpigraph/evaluation/) · [Tests](tests/) · [Roadmap](docs/ONTOLOGY_ROADMAP.md)

## Reviewer quick start

Requires Python 3.10+ with `venv`. From the project directory, run one command.

**Windows · PowerShell**

```powershell
py review.py
```

**macOS / Linux**

```sh
python3 review.py
```

The launcher creates or reuses `.venv`, installs dependencies, verifies four official CPI cases, runs the critical regression tests and starts the dashboard at [http://127.0.0.1:8502](http://127.0.0.1:8502). Initial dependency installation requires internet access. Archived CPI and WPI exploration works offline after setup. Gemini is optional. Use **Gemini settings** in the top bar or set the environment variable `GEMINI_API_KEY`.

Pass `--port 8521` if the default port is occupied. For subsequent offline runs, pass `--skip-install`. Pass `--check-only` to verify without launching, or add `--full-tests` to run the complete regression suite. Stop the server with Ctrl+C. Make remains available for development with `make review`.

The instructions below use `.venv/bin/python` for macOS/Linux. On Windows, use `.\.venv\Scripts\python.exe`, for example `.\.venv\Scripts\python.exe -m pytest -q`.

The CI workflow tests Python 3.10 and 3.13 on Windows, macOS and Linux through the same launcher. Windows and Linux runtime support remains pending successful CI runs. Local validation was performed on macOS.

## One workspace for questions and walkthroughs

Open the [dashboard](http://127.0.0.1:8502/). The walkthrough starts on the October snapshot and runs directly in the question bar. Select a scenario to run it. Collapse **Guided walkthrough** to focus on a custom question. The former demo URL opens this same workspace.

| Scenario | What to inspect | Why it matters |
| --- | --- | --- |
| Headline CPI | **View evidence** shows the two indices and the published rate. | The calculation from rounded inputs gives 6.08%. The provisional release reports 6.09%. |
| Inflation drivers | Inspect all 12 divisions in **Data**, then select **Trace a basket item** and change the product. | Food and beverages accounts for 77.4% of the reconstructed net increase. Parent links prevent double counting. |
| Oil transmission | Switch between transport and housing. Open **Query** to see the graph traversal and SQL reads. | At the October cutoff, the fuel-to-transport link has 21 same-month pairs. Reporting a correlation requires 24. No causal share is estimated. |
| Row limit | A 500-row request stops before retrieval. Retry with 12 months. | The trace shows the output limit, database reads and execution time. |

Click the trace steps to inspect planning, mapping, route selection and synthesis. **Compare** uses the saved held-out scores. Relational tools and graph access both scored 11/13 when supplied with the same plans and edges. The workspace routes by operation. SQLite supplies observations, Python follows reviewed parent links, and NetworkX traverses economic hypotheses. The comparison is a replay of one model family. It does not establish that a particular model or database is superior.

**Deterministic replay** calls no provider. The oil and tomato scenarios reuse recorded Gemini plans. Headline and contribution scenarios use curated plans. Local templates also accept questions such as “CPI index in September 2026” and “Show the last 12 monthly headline CPI observations.” Each run reads the archive again. The dashboard maps to MoSPI category codes. It does not need a live SDMX service.

**Live run** sends the question and catalogue to the configured Gemini model for structured planning. Approved Python tools bind SQL parameters, perform arithmetic and format the answer. Known questions can fall back to local plans on missing keys, a timeout or an invalid model response. Unrecognized requests without a valid plan return an explanation. The row-limit scenario is a local policy check in both modes. The query viewer distinguishes executed SQLite reads from illustrative Cypher and SPARQL translations.

**Dynamic SQL (NL2SQL)** asks Gemini to generate a read-only SQLite query against the actual catalogued schema and geographic coverage. The server validates and executes the SQL and returns database rows with a query trace. Results require semantic review; successful execution alone does not establish correctness. Select **Dynamic SQL** and configure a Gemini key. It defaults to the expanded archive below. Deterministic replay and Live run retain the original archive and typed tools.

### Expanded CPI coverage (Dynamic SQL)

The additive archive `history/expanded-history.sqlite` contains 37,784 CPI observations (16,840 original plus 20,944 new), including September 2026 Combined headline inflation for all 36 states/UTs, August 2026 Rural food coverage for 35 states/UTs, and Tamil Nadu Combined headline indices from January through October 2026. Additional selected national Urban and southern-state months are included. Coverage varies by category, sector and month; this is not a complete historical state-level cube.

The original `history/history.sqlite`, classification, weights, and semantic publication remain unchanged. The expanded data use the official MoSPI API, base 2024 Current series. Chandigarh Rural returned no rows; state code 1 is the national aggregate, which is not counted as a state. Two conflicting downloaded values retain the original snapshot values. The publication vintage of new rows is unspecified.

- `history/expansion_manifest.json` records coverage, requests, conflicts and database hashes.
- `history/expanded-sources.zip` contains the cached API JSON pages and request URLs, including no-data/discovery pages. The expanded database source table records hashes for ingested responses; original source files remain in `history/sources.zip`.
- `scripts/expand_geography.py` collects and validates the data in a separate archive. Rebuild from the bundled cache without fetching new values by extracting the ZIP into a separate writable directory and running:

```sh
python scripts/expand_geography.py --repo . --output-dir /path/to/fresh-output --raw-dir /path/to/extracted-cache
```

Omit `--raw-dir` to collect fresh API pages (network required). A rebuild may have a different binary hash; the published manifest identifies the bundled snapshot. Set `CPIGRAPH_NL2SQL_DB` to an alternate SQLite archive to override the dynamic SQL default. Explicit database arguments to the Python entry point take precedence.

The workspace allows up to 100 output rows, 5,000 fetched database rows including metadata and a 2-second local execution budget. The planner has a separate 12-second wait limit. A timed-out provider call may still incur charges. Token counts come from provider metadata. To show an estimated USD cost, set both `CPIGRAPH_INPUT_USD_PER_MILLION` and `CPIGRAPH_OUTPUT_USD_PER_MILLION` to your rates. The estimate uses prompt tokens and all remaining tokens as output. With no prices configured, live cost is marked unpriced.

For an optional head-to-head comparison, enter a second model ID under **Gemini settings** or set `CPIGRAPH_COMPARISON_MODEL`. After a live question, select **Compare** and **Run second model** to send that question and catalogue once more using the same key. The two runs show model IDs, planning latency, token use, fallback status and whether the validated plans match. A matching plan is not proof of accuracy. Optional second-model rate variables use the `CPIGRAPH_COMPARE_` prefix. No second-model call happens during replay.

Open **Data explorer** for the source download, release audit, model evaluations, scoped baskets and ontology review. Expand **Integrity checks** for reconciliation, **Ontology review** for hierarchy and KPI evidence, or **Oil pathways** for the evidence available at each cutoff.

## Review the October change

Under **Integrity checks**, select October 2026. The change in national Combined headline YoY is +0.5398 percentage points using published rounded indices. Food and beverages contributes +0.4180 pp, or 77.4% of the net change and 58.3% of gross positive changes. Division 13 contributes −0.1788 pp, split into −0.0413 pp of current momentum and −0.1375 pp of base effect. The bridge first updates the year-ago division index and headline denominator, then the current division index. Its unallocated headline residual is +0.0016 pp.

Under **Consumer basket**, choose **Tamil Nadu · Combined**, **General**, October 2026. Food contributes +0.5218 pp to a +0.4771 pp change. Negative contributions offset part of that increase. Select a category to inspect its own YoY contribution. Detailed national Combined indices start in January 2025. The additional five geography/sector combinations contain the first official API page for September and October 2025 and 2026, including headline and division rows. A missing item or month produces an explicit coverage message.

## Graph, measures and sources

The national classification contains 668 categories. Its 667 parent links are derived from official codes. The October snapshot graph also carries CFPI as a separate, non-additive aggregate. SQLite stores typed measure rules, scoped weights, observation keys, source files and hashes. The deterministic tools resolve index, YoY, MoM, weight and contribution against the requested scope. The October release preserves final/provisional labels. Where the API omits vintage status the database records that explicitly. The optional Gemini planner selects a tool. Python validates arguments, performs the calculation and renders the answer.

The primary accounting view reproduces the published division-weight precision. The detailed and state views sum full-precision item shares in [MoSPI Annexure 5.3, sheet 5.3d](https://www.mospi.gov.in/uploads/documents/documents/1769670019171-Annex_5.3.xlsx). Each sector's weights are normalized within its own geography and sector. The build checks national division shares against sheet 5.3a and reconstructs the national headline independently from all 358 item indices. Contributions are always computed against the prior-year headline for the same scope. Parent and child contributions overlap. Compare disjoint categories when summing.

Under **Ontology review → Draft a KPI rule from MoSPI evidence**, the dashboard recognizes the approved CPI inflation FAQ definition and drafts a 12-month percentage change rule. It shows the source, matched formula, and curated scope constraints separately. The matched calculator must pass the four archived release checks before the reviewer can approve the draft for publication or export. This flow uses one approved definition and needs no Gemini key.

For a national decomposition in the query workspace, the dashboard checks the change in each division's contribution again with full-precision weights derived from the item shares. If a division check fails, the dashboard can show the change calculated directly from headline indices and its source inputs.

The classification identifies possible accounting operations. Economic transmission edges remain curated. Automatic certification across arbitrary datasets remains experimental.

## Source quirks found

- A null category code identifies the general CPI row. Official item codes have a longer suffix than subgroup codes.
- The linked pre-2025 history contains national headline observations. It cannot supply a detailed CPI basket for those years.
- Food and beverages and CFPI have separate identifiers. CFPI has no additive weight in the headline basket.
- Published October headline YoY is 6.09%. The rounded indices give 6.08%. Published food-division YoY is 8.51%, versus 8.50% calculated. Page 1 of the archived release supplies the headline and CFPI rates. API rows supply food-division rates.
- Sector shares in Annexure 5.3d are contributions to the national total. Reusing them directly as state-basket weights would understate contributions.
- Rounded weights and indices leave a residual. The rebuild checks national index errors against 0.01 index points and per-month division YoY residuals against 0.02 pp. A comparison of two reconstructed months can accumulate both residuals. The legacy qualitative driver checker applies a separate 0.01 pp materiality threshold. Quantitative answers retain smaller estimates.

## Oil evidence

In **Oil pathways → Draft economic hypotheses from a source**, enter a topic and select **Find evidence**. The local search ranks the saved RBI excerpt and extracted October MoSPI CPI release passages by matching words. Review the selected passage and its section or page, or switch to **Paste a passage** to supply your own evidence. Searching does not require a Gemini key. When you select **Draft hypotheses**, Gemini reads the selected passage and a catalogue of fuel-related CPI and WPI series. The JSON export records the source, locator, retrieval method, and PDF fingerprint where available. Review the proposed mechanism and classify each candidate series as a direct match, proxy, or unmapped. The dashboard computes an association only for an accepted hypothesis with two confirmed direct matches. The initial publication carries over the three curated oil hypotheses. A reviewed hypothesis with two direct series matches can be published as an edge. It appears as a route if it connects crude petroleum to a weighted CPI division. Its source and hypothesis status remain attached.

Under **Oil pathways**, the contemporaneous crude-to-wholesale-fuel correlation is 0.517 over 42 pairs. At a one-month lead it is 0.833 over 41. The grade-B label means a screened descriptive association. The screen uses the same-month coefficient, at least 24 monthly changes and a positive lower confidence limit. Four exploratory lags across six link comparisons use approximate family-adjusted Fisher intervals, with a three-month Bartlett serial-dependence adjustment and an independent-pair standard-error floor. This is a retrospective screen. Statistical coverage is approximate, particularly with short or persistent series.

Both wholesale-to-division links have 21 same-month pairs and remain grade C. The **Wholesale prices** diagnostics also compare wholesale petrol and diesel against their retail CPI items, and wholesale LPG against the broader LPG-and-piped-gas CPI item. These series distinguish retail products from the coal, electricity and mineral oils in wholesale Fuel & Power. Policy, taxes and basket overlap limit interpretation. The longer upstream series cannot supply missing downstream history. The two CPI divisions together added about 0.096 pp. That accounting amount includes other goods and offsetting changes and cannot identify or bound a causal oil effect.

## Evaluation and reproduction

The original October scores (raw 18/30, tools 25/30, graph 30/30) and first historical holdout (3/14, 9/14, 13/14) used unequal access to paths. The four historical gains were two hierarchy and two oil questions. Both structured arms met 7/8 original numeric targets. Labels were developer-reviewed. These are historical results for a different capability set.

The revised tools arm uses SQL traversal with the same edges and weights available to graph traversal. Both arms share a planner output. The question-specific hierarchy override has been removed. Frozen Gemini replay scores **11/13 for each structured arm** on the 14 historical holdout questions. One planner response is unavailable because the previous implementation rejected that scope before calling the model. Current labels include newly supported item attribution. This is a paired regression comparison, with no fresh model calls or independent labels. Raw replay uses its original subset of data. Offline template/regex tests exercise software behavior. They cannot rank LLMs.

Run `make test` for regression tests, including a synthetic November ingestion with WPI still ending in October. Run `.venv/bin/python -m cpigraph.evaluation.replay_history` to reproduce the saved-response comparison. For a fresh comparison on these known questions, run `.venv/bin/python -m cpigraph.evaluation.compare_planners gemini` or `.venv/bin/python -m cpigraph.evaluation.compare_planners claude` with the corresponding provider key. Both use the historical planner task. Each provider gets its own checkpoint. A new independent evaluation needs unseen questions, independent labels and paired scoring. There is no new vendor performance claim.

## Updating an edition

Run `.venv/bin/python -m cpigraph.pipeline.build_history` for an offline rebuild from the archived source bundle. For a later national release run `.venv/bin/python -m cpigraph.pipeline.collect_history --through YYYY-MM --wpi-url OFFICIAL_WORKBOOK_URL`, then `CPI_HISTORY_RAW=history/raw .venv/bin/python -m cpigraph.pipeline.build_history`. Extend the selected state and sector pages with `.venv/bin/python -m cpigraph.pipeline.collect_scopes YYYY-MM` before the build. Include year-ago comparison months as needed. Coverage derives from inputs. CPI and WPI can have different end dates. A change in basket membership triggers classification review. The four October release checks remain pinned to their archived inputs. No November observations are shipped.

Use `make ui` to reopen the dashboard. `make package` builds the reviewer archive with an explicit file list. Development examples are retained for tests. The reviewer's entry point is `src/cpigraph/ui/history_app.py`.

## Review the ontology in the dashboard

See [the implementation roadmap](docs/ONTOLOGY_ROADMAP.md) for progress and acceptance checks.

Run `make ui` and open **Ontology review**. Build from the current CPI history snapshot, inspect the evidence, and certify or reject proposals with a reviewer name and reason. You can also review the hierarchy links that match the existing CPI classification as a batch.

The comparison uses the same series, month, and calculation for both answers. The preview requires a certified path to the headline. Proposals and review history are tied to the snapshot and saved locally in `history/ontology-reviews.db`. You can download the proposal and review log. Join and label decisions are recorded for review, and the CPI preview uses certified hierarchy edges. A complete certified tree can be published to drive **Consumer basket**, the query workspace, and the oil graph’s division-to-headline links. The bundle includes an initial snapshot-bound publication with the 667 certified parent links, the checked YoY rule, and the curated oil hypotheses. Later publications are saved locally in the review database and override the corresponding sections for that snapshot. If a rebuilt snapshot has no publication, the dashboard uses its existing catalogue and rules while it awaits review.

The **CPI definitions and calculation rules** panel extracts supported passages from the bundled October 2026 release. Its catalog records the PDF hash, page and passage for each concept, and identifies the application functions behind YoY, headline reconstruction and contribution. A missing or ambiguous source passage is flagged as unavailable. The join coverage summary reports each profiled candidate's disposition before human review.

**Review definitions across months** covers CFPI and all 12 national Combined divisions. Add another MoSPI release PDF to `data/real/` as `YYYY-MM-release.pdf`. The parser accepts the national division annex with or without the weight column. The dashboard requires a single PDF per reference month and carries approvals through consecutive months only when the definition still matches. Each published value keeps its own source evidence. Save the Expert Group PDF as `data/real/cpi-expert-group-report.pdf` to include its aggregation paragraph, page, and file hash in the catalog export.

**Compare release editions and API values** shows published provisional and final values where available, alongside archived API values and rates reconstructed from archived rounded indices. The original September MoSPI PDF is bundled as `2026-09-release.pdf`. The checked extract is a fallback when the PDF is absent. The comparison derives the previous month from each release. API values retain unspecified vintage even when they equal a final release. A source disagreement enters review independently of the approval for its measure definition.

**Try food measure questions** accepts a reference month and an optional explicit final or provisional vintage for published inflation. Contribution uses the verified national division weight and three archived index inputs. The response shows the evidence locator for each input. October Food and beverages contributed +3.1316 percentage points to October headline YoY. Its contribution increased by +0.4180 percentage points from September to October in the separate decomposition.

Run `.venv/bin/python -m cpigraph.evaluation.evaluate_domain_sources` for the WPI transfer pilot. Add `--gemini` with `GEMINI_API_KEY` set to run source selection on four CPI audit claims. The model sees the published evidence and candidate labels. Its suggestions do not change the source audit.

## Construct an ontology proposal

Open the interactive ontology demo with `.venv/bin/python -m streamlit run src/cpigraph/ui/ontology_app.py --server.address 127.0.0.1 --server.port 8518`. It starts with the bundled blind CPI snapshot. You can also upload a SQLite snapshot, inspect join and hierarchy proposals, view the structural graph, and download the proposal JSON. Gemini options are optional and require `GEMINI_API_KEY`.

Run the offline constructor when onboarding a SQLite snapshot or when its schema or classification changes.

```bash
cpigraph build-ontology path/to/snapshot.sqlite --version 2026-12 > ontology.json
```

The constructor opens SQLite read-only and records evidence and a decision for each profiled join. It discovers hierarchies on tables with `code` and `level` columns. To select different columns, pass `--hierarchy TABLE CODE LEVEL`. The JSON includes the dataset version, hierarchy evidence, and a typed graph. Accepted join proposals have passed structural screening and still require certification for trusted reasoning.

Add `--gemini` to resolve ambiguous joins that survive deterministic matching. Add `--semantic-labels` to draft entity labels and descriptions for review. Both options use `GEMINI_API_KEY` and send schema evidence to Gemini. Semantic descriptions require separate source verification. CPI query and calculation entry points continue to use the curated dataset and executable rules.
