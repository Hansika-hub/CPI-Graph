from pathlib import Path
import os
import streamlit as st
from cpigraph import db,official,fuel,live
from cpigraph.llm import AnthropicClient
from cpigraph.gemini import GeminiClient, GeminiError, MODEL

st.set_page_config(page_title="Ask CPI",page_icon="📊")
st.caption("INDIA   /   COMBINED   /   CPI 2024 = 100")
st.title("Ask CPI")

conn=db.connect()
g=fuel.overlay(official.build(Path(__file__).resolve().parents[1]/"snapshots/october",conn))
mode=st.radio("Question mode",["Local examples","Gemini","Live Claude planner"],horizontal=True)
if mode=="Gemini" and st.toggle("Use historical database"):
    from cpigraph.history_qa import panel
    conn.close()
    panel(os.getenv("GEMINI_API_KEY") or st.text_input("Gemini API key",type="password",key="gemini_key"))
    st.stop()
st.write("September 2026 final · October 2026 provisional")
samples={"Why did headline inflation increase in October?":("driver","GENERAL"),
         "How much did transport contribute to the rise?":("driver","07"),
         "Did crude oil cause inflation?":("path","CRUDE"),
         "What was October CFPI inflation?":("rate","CFPI")}
if mode=="Local examples":
    q=st.selectbox("Try a checked question",list(samples))
    tool,code=samples[q]
    class Demo:
        def complete(self,*args):
            return live.Request(tool=tool,code=code).model_dump_json()
    model=Demo()
else:
    if mode=="Gemini":
        st.caption(f"{MODEL} · Google receives your question and the measure list. Use a free-tier project to avoid charges. Up to three requests per question. Avoid sensitive data.")
        key=os.getenv("GEMINI_API_KEY") or st.text_input("Gemini API key",type="password",key="gemini_key")
        st.markdown("[Get a Gemini key in Google AI Studio](https://aistudio.google.com/apikey)")
    else:
        st.caption("Anthropic receives your question and the measure list. Up to three paid requests per question.")
        key=os.getenv("ANTHROPIC_API_KEY") or os.getenv("LLM_API_KEY") or st.text_input("Anthropic API key",type="password",key="claude_key")
    q=st.text_input("Question",placeholder="How did education contribute to the October rise?",max_chars=600)
compare=st.checkbox("Compare with graph access disabled")
if st.button("Check answer",type="primary"):
    try:
        if mode!="Local examples":
            if not key or not q.strip():
                st.warning("Enter a key and question first.")
                st.stop()
            model=GeminiClient(key) if mode=="Gemini" else AnthropicClient(key)
        class Cached:
            def __init__(self):
                self.cache={}
            def complete(self,*args):
                if args not in self.cache:
                    self.cache[args]=model.complete(*args)
                return self.cache[args]
        client=Cached()
        for enabled in ([True,False] if compare else [True]):
            result=live.answer(conn,g,q,client,enabled)
            st.subheader(("Graph · " if enabled else "Without graph · ")+result["verdict"])
            st.write(result["answer"])
            for ref in result["evidence"]:
                st.caption(ref)
            with st.expander("Validated plan and retries"):
                st.json(result["trace"])
    except GeminiError as err:
        st.error(str(err))
    except Exception as err:
        st.error(f"Request failed ({type(err).__name__}). Check network, key and model access. No answer was issued.")
conn.close()
st.markdown(f"[CPI release]({official.SOURCE}) · [WPI release]({fuel.SOURCE})")

if mode=="Gemini":
    from cpigraph import benchmark
    import json
    from hashlib import sha256

    # Match the existing run ID without editing the hashed benchmark package.
    def saved_progress():
        folder=benchmark.ROOT/"reports/benchmark"
        if not folder.is_dir():
            return None
        source=Path(benchmark.__file__).parent
        with db.connect() as snapshot:
            official.build(benchmark.SNAP,snapshot)
            _,data=benchmark.context(snapshot)
        snapshot.close()
        fingerprint=sha256((MODEL+data+benchmark.KEY.read_text(encoding="utf-8")+''.join(
            p.read_text(encoding="utf-8") for p in sorted(source.glob("*.py")))).encode()).hexdigest()
        root=folder/fingerprint[:16]
        records=[]
        for case in benchmark.rows(benchmark.KEY):
            path=root/(case["id"]+".json")
            if not path.exists():
                break
            records.append(json.loads(path.read_text(encoding="utf-8")))
        if records:
            return dict(model=MODEL,fingerprint=fingerprint,**benchmark.summary(records))

    with st.expander("Benchmark · 30 questions"):
        st.write("Compare Gemini with raw tables, calculation tools, and graph checks. Each completed question is saved locally.")
        st.caption("The raw baseline sends public snapshot tables to Google. A full run normally uses 56 requests, up to 108 with planner retries. Your project's quotas and billing apply.")
        saved=saved_progress()
        if saved:
            st.session_state["benchmark_report"]=saved
        count=saved["completed"] if saved else 0
        limits=[3,10,30]
        if 10 <= count < 29:
            limits.insert(2,count+1)
        limit=st.selectbox("Run through question",limits,index=next(
            (i for i,n in enumerate(limits) if n>count),len(limits)-1))
        if 0<count<30:
            st.caption(f"Next unsaved question: {count+1}. Choose 30 to continue through the end.")
        if st.button("Run or resume benchmark"):
            if not key:
                st.warning("Enter the Gemini key above.")
            else:
                progress=st.empty()
                try:
                    report=benchmark.run(GeminiClient(key),benchmark.ROOT/"reports/benchmark",limit,progress.caption)
                    st.session_state["benchmark_report"]=report
                except GeminiError as exc:
                    st.warning(f"{exc} Completed questions are saved. Resume when quota is available.")
                finally:
                    latest=saved_progress()
                    if latest:
                        st.session_state["benchmark_report"]=latest
        if "benchmark_report" in st.session_state:
            report=st.session_state["benchmark_report"]
            st.write(f"Saved results · {report['completed']} of 30 questions · {report['actual_calls']} requests across completed cases")
            display=[]
            for name,arm in report["arms"].items():
                row={"Mode":name}
                for k in ("correct","numeric_ok","measure_ok","abstention_ok","unsupported"):
                    row[k]=f"{arm[k]['count']}/{arm[k]['n']}" if arm[k]["n"] else "—"
                display.append(dict(row,seconds=arm["mean_seconds"],tokens=arm["tokens"]))
            st.dataframe(display,hide_index=True)
            st.caption("Lower unsupported counts are better. Tools and graph share planner tokens. The first three questions cover arithmetic only.")
            st.download_button("Download summary",json.dumps(report,indent=2),"benchmark-summary.json")
