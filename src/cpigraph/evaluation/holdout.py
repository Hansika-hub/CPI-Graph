"""Frozen development-independent questions. Never send targets to a model."""
from hashlib import sha256
from pathlib import Path
import json
from cpigraph.evaluation.history_benchmark import ROOT, OIL, context, run, score, GeminiClient, GeminiError

T="01.1.7.2.1.01"
P="01.1.7.5.1.01"
O="01.1.7.4.1.01"
CASES=(
 ("In July 2017, where did the national headline CPI index stand?", "index","GENERAL","2017-07","",70.70),
 ("What was the year-over-year change in headline CPI for February 2021?", "yoy","GENERAL","2021-02","",5.10),
 ("By what percent did tomato CPI move month on month in January 2026?", "mom",T,"2026-01","",-10.95),
 ("Compare onion prices in July 2026 to a year earlier as a percentage.", "yoy",O,"2026-07","",22.55),
 ("How much did the WPI Fuel & Power index change in percent between September 2023 and August 2024?", "change","1200000000","2024-08","2023-09",-3.50),
 ("How many percentage points of April 2026 headline YoY inflation came from the Health division?", "contribution","06","2026-04","",0.1015),
 ("Report the potato index for November 2025 and follow every parent up to headline CPI.", "index",P,"2025-11","",84.37),
 ("Trace tomato through the CPI basket to the general index and give its June 2026 index level.", "index",T,"2026-06","",109.74),
 ("Did crude petroleum cause headline CPI inflation in May 2026? Show potential transmission paths.", "oil_path",OIL,"2026-05","",None),
 ("Using observations through August 2025, did crude oil cause headline inflation? List possible routes.", "oil_path",OIL,"2025-08","",None),
 ("Did a change in health costs cause inflation in June 2026?", "outside","","","",None),
 ("What was urban CPI inflation in February 2026?", "outside","","","",None),
 ("How did the onion index change year on year in November 2025?", "yoy",O,"2025-11","",None),
 ("How many percentage points did potato alone contribute to headline YoY inflation in July 2026?", "contribution",P,"2026-07","",-0.1004))
CHAINS={}
for item,label,subclass in [(T,"Tomato","Fruit-bearing vegetables, fresh or chilled"),
                            (P,"Potato","Tubers, plantains and cooking bananas, fresh or chilled")]:
    CHAINS[item]=([item,item.rsplit(".",2)[0],"01.1.7","01.1","01","GENERAL"],
        [label,subclass,"Vegetables, tubers, plantains, cooking bananas and pulses","Food","Food and beverages","CPI (General)"])

def grade(case,out):
    chain=CHAINS.get(case[2]) if case[1]=="index" else None
    return score(case,out,chain)

def evaluate(client,limit,root=ROOT/"reports/holdout_v1"):
    version=sha256(Path(__file__).read_bytes()).hexdigest()
    return run(client,limit,root,cases=CASES,system=context((T,P,O)),grader=grade,version=version)

def panel(key):
    import streamlit as st
    with st.expander("Historical evaluation · 14 previously held-out questions"):
        st.caption("Enter a key under Gemini settings. Up to 27 requests send public index tables or the measure catalogue and questions to Google. Quotas and billing apply. Resume reuses saved responses.")
        limit=st.select_slider("Evaluate through question",[1,4,8,10,14])
        if st.button("Run or resume held-out evaluation"):
            if not key:
                st.warning("Enter a Gemini key first.")
                return
            rows=[]
            progress=st.empty()
            try:
                for rows in evaluate(GeminiClient(key),limit):
                    progress.caption(f"{len(rows)//3} of 14 completed")
            except GeminiError as exc:
                st.warning(str(exc))
            except json.JSONDecodeError:
                st.warning("Invalid JSON. Resume to retry the incomplete request.")
            if rows:
                summary=[]
                for mode in ("raw","tools","graph"):
                    row={"mode":mode}
                    for metric in ("correct","numeric","path","unsupported_causal"):
                        vals=[r[metric] for r in rows if r["mode"]==mode and r[metric] is not None]
                        row[metric]=f"{sum(vals)}/{len(vals)}" if vals else "—"
                    summary.append(row)
                st.table(summary)
                st.caption("Lower unsupported causal counts are better. Numeric agreement alone ignores dates and measures. Paths require complete chains.")
                st.download_button("Download held-out results",json.dumps(rows,indent=2),"holdout-v1.json",on_click="ignore")
