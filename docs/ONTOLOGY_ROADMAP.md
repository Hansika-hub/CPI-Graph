# Automatic ontology implementation roadmap

Update this checklist when the acceptance check for an item is complete. The historical CPI snapshot remains the reference for the first semantic demo.

## Scope

CPI is the primary dataset for classifications, observations, and calculations. CPI releases supply published values and revision evidence. The existing methodology workbook and report support the basket definitions, weights, and aggregation rules. WPI supplies upstream price series for the oil pathways. Keep the current sources for this phase. Consider one additional source only if it closes a documented gap in a question the project already answers.

## Priority for the next implementation pass

1. **Reconcile release editions.** Run ingestion on the archived September PDF. Show provisional and final observations side by side when both are available. Record source disagreement when the available evidence cannot establish why two values differ. Keep the published observation, API observation, and rate reconstructed from rounded indices independently traceable.
2. **Carry evidence through the answer.** Use the reviewed measure definition to resolve an ambiguous request, validate its scope and units, and trace each value or calculated result to its release page, API row, or methodology weight. A definition approval can carry forward across matching editions. Each observation keeps its own evidence and review status.
3. **Evaluate with the current sources.** Use fixed cases for CFPI versus Food and beverages, national versus state scope, provisional versus final values, missing weights, source conflicts, and WPI-to-CPI oil claims. Record accuracy, incorrect automatic approvals, and time a reviewer spends. Run the Gemini comparison on the same cases when configured.

## Implementation checklist

- [x] Generate structural proposals from SQLite. Discover the CPI hierarchy, profile candidate joins, and account for each candidate's disposition.
- [x] Review structural proposals in the CPI dashboard. Save decisions by snapshot and compare certified hierarchy paths against the current CPI paths.
- [x] Extract initial evidence from the official October 2026 release. Record the document hash, page, and quoted passage, and flag missing or ambiguous matches.
- [x] Generate typed food measure definitions and release observations. Verify that CFPI and Food and beverages have distinct IDs, scopes, allowed operations, units, and evidence. Keep official published values separate from rates calculated from indices.
- [x] Demonstrate semantic resolution in the dashboard. Ask for clarification on unqualified food inflation, return the published CFPI rate when requested, and route division contribution into the existing CPI engine. Reject requests outside the supported scope and period.
- [x] Compare the food demo claims across the October release, archived CPI API response, and MoSPI methodology weights. Show missing coverage and conflicting values in the dashboard review queue. Include source locators and hashes in the export.
- [x] Add optional Gemini source selection against the same candidates and evidence. Validate exact spans and candidate IDs, and report missing, invalid, duplicate, and unknown suggestions. Verified using a simulated model response.
- [x] Extend the October source audit to all 12 national Combined divisions. Verify each published index, YoY rate, and weight against the archived API or methodology workbook.
- [ ] Run the live Gemini comparison on four selected claims. The CLI and the ontology dashboard use the same runner. The dashboard accepts the Gemini key already entered in the sidebar.
- [x] Add evidence from the MoSPI Expert Group methodology report. The catalog includes its aggregation reference and can extract a page and hash from an archived copy. The locator was verified against published text.
- [x] Pilot semantic review carry-forward for CFPI and Food and beverages across September and October 2026. Display definition changes separately from published rates. Save decisions locally and require a new review when scope, unit, base year, or a registered rule changes.
- [x] Extend semantic review to CFPI and all 12 national Combined divisions. Load additional same-layout release PDFs and carry approvals through consecutive months with matching definitions. Verified with the two archived periods and a simulated third release.
- [x] Run the workflow from the independently archived September MoSPI PDF. The parser extracted all 12 divisions. Out of 24 index and YoY comparisons, 20 agreed with the archived API and four differed by 0.01. The September annex omits the 12 weights. September provisional and final headline and CFPI are independently traceable to the September and October PDFs.
- [x] Use the checked September extract in the dashboard while the original PDF is unavailable. Show provisional and final September headline CPI and CFPI alongside API observations and rates calculated from archived rounded indices. Preserve separate provenance and mark API disagreements for review.
- [x] Use reviewed definitions and release vintage in the food answer panel. Trace the published rate to its release page and trace contribution to the division weight and three archived index inputs. Reject unsupported scope, missing weight, and rejected definitions. Verify the fixed cases through the dashboard and automated tests.
- [x] Run a WPI transfer pilot on six series outside the original WPI import. Independent release references matched all six mappings and all 18 values. The mapper abstained on all three ambiguity or invalid-scope controls.
- [ ] Measure independent human reviewer time on held-out cases from CPI, WPI, and the archived CPI releases. Automated cases cover source disagreements, absent weights, out-of-scope requests, rejected definitions, and oil-path claim limits. The WPI pilot records runtime and review queue size.
- [x] Add document-backed economic hypotheses. Show the proposed mechanism, observed association, missing inputs, and unidentified causal effect in the oil pathways panel.

The first demo was verified in Streamlit with ambiguous food inflation, published CFPI and division rates, division contribution, and unsupported requests for CFPI contribution, a different release month, and Tamil Nadu.
