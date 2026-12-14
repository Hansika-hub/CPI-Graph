"""Offline explorer for the historical edition."""
import json
import os
import sqlite3
from pathlib import Path
import pandas as pd
import streamlit as st

folder=Path(__file__).resolve().parents[3]/'history'
st.set_page_config(page_title="CPI Graph · Semantic workspace", layout="wide", initial_sidebar_state="collapsed")
st.html("""<style>
[data-testid=stHeader], [data-testid=stToolbar], #MainMenu, footer {display:none !important}
[data-testid=stAppViewContainer]{background:#f6f7fb}
[data-testid=stMainBlockContainer]{max-width:1440px;padding:0 clamp(16px,4.2vw,66px) 3rem}
[data-testid=stExpander] details{background:#fff;color:#192238;border:1px solid #dfe4ef;border-radius:12px}
/* Keep controls legible even in sessions opened with a dark Streamlit theme. */
[data-testid=stExpander] details{overflow:clip}
[data-testid=stExpander] details > summary,
[data-testid=stExpander] details > summary:hover{
    background:#eef1fa !important;
    color:#192238 !important;
}
[data-testid=stExpander] summary p,
[data-testid=stExpander] [data-testid=stWidgetLabel],
[data-testid=stExpander] [data-testid=stWidgetLabel] p,
[data-testid=stExpander] [data-testid=stCaptionContainer] p{
    color:#263550 !important;
    font-size:15px;
}
[data-testid=stExpander] summary p{font-weight:600}
[data-testid=stExpander] button[kind^="secondary"]{
    background:#f1f3fc !important;
    color:#302886 !important;
    border:1px solid #b9c1e0;
}
[data-testid=stExpander] button[kind^="secondary"] p{color:inherit !important}
[data-testid=stExpander] button[kind^="secondary"]:hover{background:#e3e6ff !important}
[data-testid=stExpander] button[kind^="secondary"]:disabled{color:#53617b !important;opacity:1}
@media(max-width:650px){[data-testid=stMainBlockContainer]{padding:0 12px 2rem}}
</style>""")
if not (folder/'history.sqlite').exists():
    st.info("Build the historical edition first. See the project README.")
    st.stop()
conn=sqlite3.connect((folder/'history.sqlite').as_uri()+'?mode=ro',uri=True)
from cpigraph.history_publication import check_hierarchy, load
publication = load(folder / "history.sqlite")
from cpigraph.pipeline.verify_release import verify
from cpigraph.ui.history_demo import render as show_workspace

checks=verify()
main = st.container()
with st.expander("Gemini settings", icon=":material/tune:"):
    from cpigraph.gemini import GeminiClient, GeminiError

    st.caption("Live runs send your question and the series catalogue to Google. Replay runs locally.")
    entered_key = st.text_input("Gemini API key", type="password")
    key = entered_key.strip() or os.getenv("GEMINI_API_KEY", "").strip()
    if entered_key.strip():
        st.caption("Using the key entered in this session.")
    elif key:
        st.caption("Using the server's GEMINI_API_KEY environment variable.")
    else:
        st.caption("Optional. Add a key to enable Gemini questions and source comparisons.")
    from cpigraph.gemini import MODEL
    import re
    st.caption(f"Primary planner · {MODEL}")
    second_model = st.text_input("Comparison model ID (optional)",
        value=os.getenv("CPIGRAPH_COMPARISON_MODEL", ""), max_chars=95,
        help="Use another Gemini model available to this key. Compare sends a second request only when you select Run second model.").strip()
    if second_model and (second_model == MODEL or not re.fullmatch(r"gemini-[A-Za-z0-9.-]+", second_model)):
        st.warning("Use a different Gemini model ID starting with gemini-.")
        second_model = ""
    if st.button("Check Gemini connection", disabled=not key):
        try:
            with st.spinner("Sending a small request to Gemini…"):
                gemini = GeminiClient(key)
                gemini.check_connection()
        except GeminiError as error:
            st.error(str(error))
        else:
            st.success(f"Google returned a response from {gemini.model}.")
with main:
    show_workspace(key, publication, checks, second_model)
with st.expander("Data explorer & review tools", icon=":material/database:"):
    st.dataframe(checks,hide_index=True)
    st.caption("01 means Food and beverages. Rates calculated from rounded indices may differ by 0.01 percentage point. The October gate includes the Tamil Nadu headline.")
    st.download_button("MoSPI October 2026 release · pages 1, 6 and 10", (folder.parent/"data/real/october-release.pdf").read_bytes(),"CPI-October-2026.pdf")
    audit=json.loads(conn.execute('SELECT report FROM build_audit').fetchone()[0])
    def query(sql,*args):
        return pd.read_sql_query(sql,conn,params=args)
    def plot(frame,title):
        st.subheader(title)
        data=frame.copy()
        data['index']=pd.to_numeric(data['idx'])
        data['month']=pd.to_datetime(data['month'])
        st.line_chart(data.set_index('month')['index'],color='#087968',height=270)
        st.download_button("Download series",frame.to_csv(index=False),title.split()[0]+'.csv',key=title)
        with st.expander("Monthly values and source files"):
            st.dataframe(frame.iloc[::-1],hide_index=True,use_container_width=True)
    # Long-running Streamlit sessions can retain the pre-holdout API.
    from importlib import reload
    from inspect import signature
    from cpigraph.evaluation import history_benchmark
    from cpigraph.evaluation import holdout

    if "extra" not in signature(history_benchmark.context).parameters:
        reload(history_benchmark)
    if any(getattr(holdout, name) is not getattr(history_benchmark, name)
           for name in ("context", "run", "score")):
        reload(holdout)
    if "extra" not in signature(holdout.context).parameters:
        st.error("The historical benchmark files are from different versions. Restore the complete CPI-Holdout project and restart Streamlit.")
        conn.close()
        st.stop()
    with st.expander("Run model evaluations"):
        history_benchmark.panel(key)
        holdout.panel(key)
    a,b,c,d,e=st.tabs(["Consumer basket","Wholesale prices","Integrity checks","Oil pathways","Ontology review"])
    with a:
        cats=query('SELECT * FROM category ORDER BY code').set_index('code')
        parents = publication.get("hierarchy", {}).get("parents")
        if parents is not None:
            check_hierarchy(conn, parents)
            cats["parent"] = cats.index.map(parents)
        st.caption('CPI · 2024 = 100. Search by name or official code.')
        choices=['GENERAL']+[k for k in cats.index if k!='GENERAL']
        code=st.selectbox('Measure',choices,format_func=lambda k:f"{cats.loc[k,'name']} · {k} · {cats.loc[k,'level']}")
        path=[]
        k=code
        while pd.notna(k) and k:
            path.append(k)
            k=cats.loc[k,'parent']
        st.write(' → '.join(cats.loc[k,'name']+' ('+k+')' for k in path[::-1]))
        if code=='GENERAL':
            st.info('January 2013–December 2024 is a linked headline back series. Detailed observations begin in January 2025.')
        elif len(path)>2:
            st.info('The classification follows official category codes. Scoped contribution weights come from Annexure 5.3d.')
        else:
            st.write('Division weight',cats.loc[code,'weight_pct']+'%')
        from cpigraph.scoped import calculate, division_bridge
        scope=st.selectbox("Basket for attribution",list(conn.execute("SELECT DISTINCT geography,sector FROM basket_weight ORDER BY geography,sector")),format_func=lambda s:" · ".join(s))
        periods=[r[0] for r in conn.execute("SELECT month FROM all_cpi WHERE geography=? AND sector=? AND code='GENERAL' ORDER BY month DESC",scope)]
        if periods:
            end=st.selectbox("Attribution month",periods)
            try:
                if code!="GENERAL":
                    value,unit,refs=calculate(conn,*scope,code,end,"contribution")
                    st.write(f"{cats.loc[code,'name']} · {value:+.4f} {unit} of {scope[0]} {scope[1]} headline YoY")
                    st.caption(" | ".join(refs))
                else:
                    net,residual,rows=division_bridge(conn,*scope,end)
                    st.write(f"Headline YoY change {net:+.4f} pp · unallocated residual {residual:+.4f} pp")
                    st.dataframe(rows,hide_index=True)
            except ValueError as exc:
                st.info(str(exc))
        st.caption("National Combined index history")
        plot(query("SELECT month,idx,inflation,imputation,series,file FROM cpi WHERE code=? ORDER BY month",code),'CPI · '+cats.loc[code,'name'])
        children = cats.loc[cats['parent'].eq(code), ['name', 'level', 'weight_pct']].reset_index()
        if len(children):
            st.subheader("Direct children")
            st.dataframe(children,hide_index=True,use_container_width=True)
    with b:
        st.caption("WPI · 2022–23 = 100. Compare changes within each series.")
        names=dict(conn.execute('SELECT DISTINCT code,name FROM wpi ORDER BY code'))
        chosen=st.selectbox("Wholesale measure",list(names),format_func=names.get)
        plot(query("SELECT month,idx,sheet_row,file FROM wpi WHERE code=? ORDER BY month",chosen),'WPI · '+names[chosen])
        st.subheader('Monthly change correlations')
        st.caption("Positive lag means the first series leads the second. Intervals use an approximate Fisher transformation with Bonferroni adjustment for 24 comparisons. Standard errors include a three-month serial-dependence adjustment. Short series limit coverage. Values are hidden below 24 pairs. These exploratory correlations do not establish causation.")
        st.dataframe([dict(route=k,**v) for k,vs in audit['diagnostics'].items() for v in vs],hide_index=True,use_container_width=True)
    with c:
        from cpigraph.decomposition import explain
        periods=[r["month"] for r in audit["months"] if r["residual_pp"] is not None]
        if periods:
            period=st.selectbox("Explain the monthly change in headline YoY",periods,index=len(periods)-1)
            try:
                bridge=explain(conn,period)
            except ValueError as exc:
                st.info(str(exc))
            else:
                st.write(f"Headline YoY change {bridge['net_pp']:+.4f} pp. Current monthly change {bridge['current_mom_pct']:+.2f}%, year-ago monthly change {bridge['year_ago_mom_pct']:+.2f}%. Unallocated rounding residual {bridge['residual_pp']:+.4f} pp.")
                st.dataframe(pd.DataFrame(bridge["rows"]).set_index("division"),use_container_width=True)
                st.caption("Base effect updates last year's division index and headline denominator first. Momentum then updates this year's division index. Gross shares use the sum of positive changes.")
        st.write("CPI hierarchy",audit['levels'])
        st.dataframe(audit['months'],hide_index=True,use_container_width=True)
        st.caption("Index error = rebuilt minus published. Residual is the sum of division contributions minus index-based inflation. Blank means no prior-year basket.")
        st.dataframe(query('SELECT * FROM source ORDER BY file'),hide_index=True,use_container_width=True)
    with d:
        from cpigraph.history_paths import render
        render(conn, key, database=folder / "history.sqlite", publication=publication)
    with e:
        from cpigraph.ui.history_ontology import render as render_ontology
        render_ontology(folder / "history.sqlite", conn, key)
conn.close()
