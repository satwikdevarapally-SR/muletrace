"""The screen. Run with ./run.sh"""
import json
import os
from pathlib import Path

import httpx
import pandas as pd
import streamlit as st

API = os.environ.get("MULETRACE_API", "http://127.0.0.1:8040")
st.set_page_config(page_title="MuleTrace", layout="wide")
S = st.session_state
st.html("<style>.block-container{padding-top:4.2rem}h1{font-size:2rem!important}h3{font-size:1.25rem!important}</style>")


def call(method, path, **kw):
    r = httpx.request(method, API + path, timeout=120, **kw)
    if r.is_error:
        st.error(r.json().get("detail", r.text))
        st.stop()
    return r.json()


def money(x, cur):
    if cur == "$":
        return f"${x:,.0f}"
    s, head = f"{x:.0f}"[-3:], f"{x:.0f}"[:-3]
    while head:
        s, head = head[-2:] + "," + s, head[:-2]
    return "₹" + s


def picture(v):
    """Red = proposed hold, green = defended, grey = empty or cash, white = not suspicious or not decided yet."""
    held = {h["account"]: h["amount"] for h in v["holds"] or []}
    cur, out = v["currency"], ['digraph{rankdir=LR;bgcolor="transparent";nodesep=.35;ranksep=.9;node[shape=box,style="rounded,filled",fontname="Helvetica",fontsize=12,color="#8fa3c4",margin="0.16,0.09"];edge[fontname="Helvetica",fontsize=11,color="#5b6b85"]']
    for a in v["accounts"]:
        name = f"\\n{a['name']}" if a["name"] else ""
        if a["cash"]:
            fill, line, label = "#e6e8ec", "#8b93a1", f"Cash withdrawn\\n{a['code']}"
        elif a["account"] in held:
            fill, line, label = "#fbd9d6", "#b3261e", f"Account {a['code']}{name}\\nhold {money(held[a['account']], cur)}"
        elif a["verdict"] == "cleared":
            fill, line, label = "#d8f0dd", "#22763a", f"Account {a['code']}{name}\\ndefended, no hold"
        elif a["left"] <= 0.5:
            fill, line, label = "#e6e8ec", "#8b93a1", f"Account {a['code']}{name}\\nemptied"
        else:
            fill, line, label = "#ffffff", "#8fa3c4", f"Account {a['code']}{name}\\n{money(a['left'], cur)} traced here"
        out.append(f'"{a["account"]}"[label="{label}",fillcolor="{fill}",color="{line}"]')
    many, grouped = len(v["victims"]) > 3, {}
    for l in v["links"]:
        victim = l["id"] in v["victims"]
        if victim and many:          # nine separate victim boxes would hide the trail
            grouped.setdefault(l["dst"], []).append(l["stolen"])
            continue
        src = f"V{v['victims'].index(l['id']) + 1}" if victim else l["src"]
        if victim:
            n = f" {v['victims'].index(l['id']) + 1}" if len(v["victims"]) > 1 else ""
            out.append(f'"{src}"[label="Victim{n}",fillcolor="#17335f",fontcolor="white"]')
        out.append(f'"{src}"->"{l["dst"]}"[label=" {money(l["stolen"], cur)} "]')
    for dst, paid in grouped.items():
        out.append(f'"V-{dst}"[label="{len(paid)} reported payment{"s" if len(paid) > 1 else ""}",fillcolor="#17335f",fontcolor="white"]')
        out.append(f'"V-{dst}"->"{dst}"[label=" {money(sum(paid), cur)} "]')
    return "\n".join(out) + "}"


def begin(bank, case, challenger, live):
    S.run = call("POST", "/runs", json={"bank": bank, "case": case, "challenger": challenger, "live": live})["run"]
    S.open_evidence = None


def desk():
    st.title("Case desk")
    left, right = st.columns([1, 2.6], gap="large")
    with left:
        source = st.radio("Bank", ["demo", "ibm"], format_func={"demo": "Demo bank (rupees)", "ibm": "IBM test data (dollars)"}.get)
        queue = call("GET", "/cases", params={"source": source})
        st.subheader("Complaints, most urgent first")
        cur = "₹" if source == "demo" else "$"
        pick = st.radio("Complaints", [c["id"] for c in queue], label_visibility="collapsed",
                        format_func=lambda i: next(f"{c['title']}, {money(c['loss'], cur)}" for c in queue if c["id"] == i))
        st.caption(next(c["story"] for c in queue if c["id"] == pick))
        challenger = st.toggle("Challenger agent on", True, help="Turn it off to see who would be held without a defence.")
        live = st.toggle("Think with Claude", False, help="Off: written rules, free and instant. On: Claude chooses, argues and writes.")
        st.button("Investigate", type="primary", on_click=begin, args=(source, pick, challenger, live), width="stretch")
        if source == "demo":
            with st.expander("Report a different payment"):
                pays = {p["id"]: p for p in call("GET", "/payments")}
                ids = st.multiselect("Payments the victim reports", list(pays), format_func=lambda i: f"{i}: {money(pays[i]['amount'], '₹')} at {pays[i]['time'][11:16]}")
                if st.button("Add complaint", disabled=not ids):
                    call("POST", "/cases", json={"transactions": ids})
                    st.rerun()
    with right:
        if S.get("run"):
            watch()
        else:
            st.info("Choose a complaint and press Investigate. The agents' work appears here step by step.")


@st.fragment(run_every=1)
def live_view():
    v = call("GET", f"/runs/{S.run}")
    if v["status"] != "working":
        st.rerun()
    st.subheader("The team is working")
    steps(v["log"])


def steps(log):
    for l in log:
        if l["who"] == "Supervisor":
            st.caption(f"Supervisor: {l['did']}. {l['why']}".replace("$", "\\$"))
        else:
            by = {"Claude": " Decided by Claude.", "a person": " Decided by a person."}.get(l["by"], "")
            st.markdown(f"**{l['who']}:** {l['did']}. {l['why']}{by}".replace("$", "\\$"))


def watch():
    v = call("GET", f"/runs/{S.run}")
    if v["status"] == "working":
        live_view()
        return
    if v["status"] == "failed":
        st.error("The investigation stopped: " + str(v["error"]))
        return
    cur, rep, esc = v["currency"], v["report"], lambda s: s.replace("$", "\\$")
    st.subheader("Where the money went")
    st.graphviz_chart(picture(v), width="stretch")
    st.caption("Red: we propose a hold. Green: defended by the Challenger. Grey: emptied or cash. White: not suspicious enough to hold.")
    st.markdown(f"**{esc(rep['summary'])}**")
    a, b, c = st.tabs(["Evidence report", "Accounts", "How the agents worked"])
    with a:
        for n, cl in enumerate(rep["claims"]):
            x, y = st.columns([3, 1.3])
            x.markdown(esc(cl["text"]))
            with y.popover("Evidence: " + ", ".join(cl["evidence"][:3]) + (" and more" if len(cl["evidence"]) > 3 else ""), width="stretch"):
                for e in cl["evidence"][:8]:
                    d = call("GET", f"/runs/{S.run}/evidence/{e}")
                    st.markdown(f"**{d.pop('kind')} {e}**")
                    st.markdown(esc("  \n".join(f"{k}: {w}" for k, w in d.items())))
        for r in rep["removed"]:
            st.warning(esc(f"Removed by the claim checker: {r['text']} {r['why']}"))
    with b:
        rows = [{"Account": x["code"], "Name": x["name"], "Traced in": money(x["received"], cur), "Still there": money(x["left"], cur),
                 "Balance": money(x["balance"], cur) if x["balance"] is not None else "not published", "Score": int(x["score"]),
                 "Why": "; ".join(x["why"]), "Challenger": x["argument"] or ""} for x in v["accounts"] if not x["cash"]]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    with c:
        steps(v["log"])
        st.caption(f"Finished in {v['seconds']:.1f} seconds. Claude was asked {v['calls']} times" + (f", and {v['failures']} answers failed and were replaced by rules." if v["failures"] else "."))
    st.divider()
    if v["status"] == "waiting":
        st.subheader("Your decision")
        st.write("The agents have stopped. Nothing is held until you decide.")
        amounts = {h["account"]: st.number_input(f"Hold on account {h['code']} (at most {money(h['amount'], cur)})", 0.0, float(h["amount"]), float(h["amount"]),
                   key=f"{S.run}-{h['account']}-{len(v['log'])}") for h in v["holds"]}
        note = st.text_input("Note for the record", key=f"note-{S.run}-{len(v['log'])}")
        x, y, z = st.columns(3)
        edited = any(abs(amounts[h["account"]] - h["amount"]) > 0.005 for h in v["holds"])
        if x.button(("Approve edited hold" if edited else "Approve hold") if v["holds"] else "Agree: no hold", type="primary", width="stretch"):
            send({"action": "edit" if edited else "approve", "amounts": amounts, "note": note})
        if v["holds"] and y.button("Reject hold", width="stretch"):
            send({"action": "reject", "note": note})
        with z.popover("Ask for more evidence", width="stretch"):
            who = st.selectbox("Account", [q for q in v["accounts"] if not q["cash"]], format_func=lambda q: f"{q['code']} {q['name']}")
            if st.button("Send back to the Tracer"):
                send({"action": "more", "account": who["account"], "note": note})
    else:
        d = v["decision"]
        total = sum(h["amount"] for h in d["holds"])
        st.success(f"Decided by a person: {d['action']}. " + esc(f"Amount for the bank to hold: {money(total, cur)}." if total else "No hold."))
        if v["bank"] == "ibm" and st.button("Show the real answer"):
            t = call("GET", f"/runs/{S.run}/answer")
            bad = [q["code"] for q in t["accounts"] if q["laundering"]]
            st.write(f"The pattern was {t['kind'].lower()}. The Tracer found {t['found']} of {t['links']} hidden links. Accounts that took part in laundering: {', '.join(bad) or 'none'}.")


def send(d):
    call("POST", f"/runs/{S.run}/decide", json=d)
    st.rerun()


def results():
    st.title("Test results")
    here = Path(__file__).parent / "models"
    r, m = json.loads((here / "results.json").read_text())["summary"], json.loads((here / "scorer.json").read_text())
    st.write(f"{r['cases']} laundering cases from 7 to 10 September 2022 in IBM's synthetic data. The model learned only from 1 to 6 September. These are not real bank accounts.")
    st.subheader("Who would be held?")
    arms = [("Hold everyone the money reached", "hold_everyone"), ("Score of 70 or more, no Challenger", "without_challenger"), ("Score and Challenger", "with_challenger")]
    st.dataframe(pd.DataFrame([{"Method": n, "Innocent accounts held": r[k]["innocent_held"], "Laundering accounts held": r[k]["guilty_held"]} for n, k in arms]), hide_index=True, width="stretch")
    st.subheader("Our targets")
    st.dataframe(pd.DataFrame([
        {"Measure": "Hidden laundering links found", "Target": "80%", "Result": f"{r['link_recall']:.0%} ({r['links_found']} of {r['links']})"},
        {"Measure": "Ranking suspicious accounts (PR-AUC)", "Target": f"better than rules ({m['pr_auc_rules']:.2f})", "Result": f"{m['pr_auc_model']:.2f}"},
        {"Measure": "Holds above the traced amount", "Target": "0", "Result": str(r["holds_above_traced"])},
        {"Measure": "Slowest case, without Claude", "Target": "under 2 minutes", "Result": f"{r['max_seconds']:.0f} seconds"}]), hide_index=True, width="stretch")
    st.caption("An account counts as laundering if any of its payments carries IBM's laundering label.")


st.navigation([st.Page(desk, title="Case desk", default=True), st.Page(results, title="Test results")], position="top").run()
