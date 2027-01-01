"""Backend. The screen talks only to this file, and this file talks to the agents."""
import os
import threading
import time
import uuid

from fastapi import FastAPI, HTTPException
from langgraph.types import Command
from pydantic import BaseModel

from . import ibm
from .agents import start, urgency
from .banks import DemoBank, IbmBank
from .brain import Brain

app = FastAPI(title="MuleTrace")
RUNS, LOCK = {}, threading.Lock()
BANKS = {"demo": DemoBank()}
LIVE = os.environ.get("MULETRACE_BRAIN") or ("api" if os.environ.get("ANTHROPIC_API_KEY") else "login")


def bank(name):
    with LOCK:
        if name not in BANKS:
            if not ibm.DB.exists():
                raise HTTPException(404, "The IBM data is not on this computer yet. README.md explains how to add it. The demo bank works without it.")
            BANKS[name] = IbmBank()
    return BANKS[name]


class NewRun(BaseModel):
    bank: str = "demo"
    case: str
    challenger: bool = True
    live: bool = False

class NewCase(BaseModel):
    transactions: list[str]
    story: str = "Added on the screen."

class Decide(BaseModel):
    action: str                       # approve, edit, reject or more
    amounts: dict[str, float] = {}
    account: str | None = None
    note: str = ""


@app.get("/cases")
def cases(source: str = "demo"):
    """Triage in action: the most urgent complaint comes first."""
    rows = [{**c, "urgency": urgency(c)} for c in bank(source).complaints()]
    return sorted(rows, key=lambda c: -c["urgency"]["points"])


@app.get("/payments")
def payments():
    d = bank("demo")
    return [vars(x) for x in d.ledger if x.time.year == 2027 and not x.dst.startswith("CASH:")]


@app.post("/cases")
def add_case(c: NewCase):
    if not c.transactions or any(i not in bank("demo").by_id for i in c.transactions):
        raise HTTPException(404, "That payment is not in the demo bank.")
    return {"id": bank("demo").add_complaint(c.transactions, c.story)}


def work(run, feed):
    began = time.time()
    try:
        for state in run["graph"].stream(feed, run["cfg"], stream_mode="values"):
            if "complaint" in state:
                run["state"] = state
        waiting = run["graph"].get_state(run["cfg"]).next
        run["status"] = "waiting" if waiting else "done"
    except Exception as e:
        run["status"], run["error"] = "failed", f"{type(e).__name__}: {e}"
    run["seconds"] += time.time() - began


@app.post("/runs")
def new_run(r: NewRun):
    brain = Brain(LIVE if r.live else "offline")
    try:
        team, graph, first, cfg = start(bank(r.bank), brain, r.case, r.challenger)
    except StopIteration:
        raise HTTPException(404, "No such case.")
    rid = uuid.uuid4().hex[:8]
    RUNS[rid] = run = {"team": team, "graph": graph, "cfg": cfg, "bank": r.bank, "brain": brain, "state": first, "status": "working", "seconds": 0.0}
    threading.Thread(target=work, args=(run, first), daemon=True).start()
    return {"run": rid}


def get(rid):
    if rid not in RUNS:
        raise HTTPException(404, "This investigation is not in memory. Start it again.")
    return RUNS[rid]


@app.get("/runs/{rid}")
def view(rid: str):
    run = get(rid)
    s, team = run["state"], run["team"]
    out = {"status": run["status"], "error": run.get("error"), "seconds": run["seconds"], "log": s.get("log", []), "live": run["brain"].mode != "offline",
           "calls": run["brain"].calls, "failures": run["brain"].failures, "currency": team.bank.currency, "bank": run["bank"],
           "report": s.get("report"), "holds": s.get("holds"), "decision": s.get("decision"), "accounts": [], "links": []}
    if not s.get("txs"):
        return out
    tr = team.trail(s)
    codes = s.get("codes") or team.code_new(s, tr)
    for a in tr.held:
        cash = a.startswith("CASH:")
        p = team.bank.profile(a) or {}
        sc, v = s.get("scores", {}).get(a, {}), s.get("verdicts", {}).get(a)
        out["accounts"].append({"account": a, "code": a[5:] if cash else codes.get(a, "?"), "cash": cash, "name": p.get("name", ""), "left": round(tr.stolen_in(a), 2),
                                "received": round(tr.received[a], 2), "score": sc.get("score"), "why": sc.get("why", []), "verdict": v and v["verdict"],
                                "argument": v and v["argument"], "balance": None if cash else team.bank.balance(a, s["complaint"]["now"]), "hop": tr.hops[a]})
    out["links"] = [{"id": l["tx"].id, "src": l["tx"].src, "dst": l["tx"].dst, "stolen": round(l["stolen"], 2), "time": l["tx"].time} for l in tr.links]
    out["victims"] = s["complaint"]["victims"]
    return out


@app.post("/runs/{rid}/decide")
def decide(rid: str, d: Decide):
    run = get(rid)
    if run["status"] != "waiting":
        raise HTTPException(409, "This case is not waiting for a decision.")
    if d.action not in ("approve", "edit", "reject", "more") or d.action == "more" and d.account not in run["state"]["codes"]:
        raise HTTPException(422, "Unknown decision or account.")
    run["status"] = "working"
    work(run, Command(resume=d.model_dump())) if d.action != "more" else threading.Thread(target=work, args=(run, Command(resume=d.model_dump())), daemon=True).start()
    return {"status": run["status"]}


@app.get("/runs/{rid}/evidence/{eid}")
def evidence(rid: str, eid: str):
    """What stands behind one line of the report."""
    run = get(rid)
    s, team = run["state"], run["team"]
    name = lambda a: f"{s['codes'].get(a, '')} {(team.bank.profile(a) or {}).get('name', '')} ({a})".strip()
    if eid in s["txs"]:
        x = s["txs"][eid]
    else:
        x = getattr(team.bank, "by_id", {}).get(eid)
    if x:
        return {"kind": "Payment", "From": name(x.src), "To": name(x.dst), "Amount": team.money(x.amount), "Time": x.time.strftime("%d %b %Y, %H:%M"), "Type": x.mode}
    for a, k in s["codes"].items():
        p = team.bank.profile(a)
        if p and eid == f"PRF-{k}":
            return {"kind": "Account profile", **{q.title(): v for q, v in p.items() if q != "documents"}, "Account": a}
        for d in (p or {}).get("documents", []):
            if d["id"] == eid:
                return {"kind": "Document", "Text": d["text"], "Payment": d["tx"]}
    if run["bank"] == "ibm" and eid.startswith("T") and eid[1:].isdigit():
        r = team.bank.cur().execute("select src,dst,usd,ts,mode from tx where id=?", [int(eid[1:])]).fetchone()
        if r:
            return {"kind": "Payment", "From": name(r[0]), "To": name(r[1]), "Amount": team.money(r[2]), "Time": r[3].strftime("%d %b %Y, %H:%M"), "Type": r[4]}
    raise HTTPException(404, "Not found.")


@app.get("/runs/{rid}/answer")
def answer(rid: str):
    """Only for IBM cases, and only after a person has decided."""
    run = get(rid)
    if run["bank"] != "ibm" or run["status"] != "done":
        raise HTTPException(409, "The answer is shown only for a decided IBM case.")
    b, s = run["team"].bank, run["state"]
    truth, tr = b.answer(s["complaint"]["id"]), run["team"].trail(s)
    seen = {l["tx"].id for l in tr.links}
    return {"kind": truth["kind"], "links": len(truth["links"]), "found": sum(i in seen for i in truth["links"]),
            "accounts": [{"code": k, "laundering": b.guilty(a)} for a, k in s["codes"].items()]}
