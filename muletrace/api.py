"""Backend. The screen (the web folder) talks only to this file, and this file talks to the agents."""
import base64
import hashlib
import json
import os
import threading
import time
import uuid
from datetime import datetime
from typing import Literal

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langgraph.types import Command
from pydantic import BaseModel, Field, ValidationError

from . import ibm
from .agents import start, urgency, victim_names
from .banks import COMPLAINTS, HOLD_SCORE, REASONS, SOURCES, TYPES, DemoBank, IbmBank, IbmSample
from .brain import CONNECTOR, Brain, saved
from .money import follow

app = FastAPI(title="MuleTrace")
RUNS, LOCK = {}, threading.Lock()
BANKS = {"demo": DemoBank()}
PUBLIC = os.environ.get("MULETRACE_PUBLIC") == "1"      # the online demo: shared by all visitors, no AI account behind it
LIVE = not PUBLIC and CONNECTOR.exists()                # live answers need the private connector script


def bank(name, live=False):
    """IBM cases use the small extract. Only live AI needs the full data, because it may open accounts the extract does not have."""
    if name == "ibm" and live:
        if not ibm.DB.exists():
            raise HTTPException(404, "Live AI on an IBM case needs the full IBM data. README.md explains how to add it. Rules only works without it.")
        name = "ibm-full"
    with LOCK:
        if name not in BANKS:
            BANKS[name] = {"ibm": IbmSample, "ibm-full": IbmBank}[name]()
    return BANKS[name]


class Complaint(BaseModel):
    """What the agents need from a complaint registered on the screen. No names and no free text, because it travels in the run's address."""
    payments: list[str] = Field(min_length=1, max_length=10)
    received: datetime
    reason: Literal["app_fraud", "unauthorised", "takeover", "mule", "other"] = "other"

class NewRun(BaseModel):
    bank: Literal["demo", "ibm"] = "demo"
    case: str = Field(pattern=r"^[A-Za-z0-9-]{1,40}$")
    complaint: Complaint | None = None
    challenger: bool = True
    brain: Literal["recorded", "live", "rules"] = "rules"

class Decide(BaseModel):
    action: Literal["approve", "edit", "reject", "more"]
    amounts: dict[str, float] = {}
    account: str | None = None
    note: str = Field("", max_length=300)

class Recipe(NewRun):
    """Everything needed to build the same investigation again. It is the run's address, so any copy of the server can show it."""
    acts: list[Decide] = Field([], max_length=8)


@app.get("/about")
def about():
    """What this copy of MuleTrace can offer, so the screen shows only what works."""
    s = saved()
    return {"live": LIVE, "ibm_live": LIVE and ibm.DB.exists(), "types": TYPES, "sources": SOURCES, "reasons": REASONS, "public": PUBLIC, "recorded": s["date"], "hold_score": HOLD_SCORE}


@app.get("/results")
def results():
    """The measured results, written by evaluate.py and score.py."""
    m = Path(__file__).resolve().parent.parent / "models"
    return {"cases": json.loads((m / "results.json").read_text())["summary"], "model": json.loads((m / "scorer.json").read_text())}


@app.get("/cases")
def cases(source: Literal["demo", "ibm"] = "demo"):
    """Triage in action: the most urgent complaint comes first."""
    rows = [{**c, "urgency": urgency(c)} for c in bank(source).complaints()]
    return sorted(rows, key=lambda c: -c["urgency"]["points"])


@app.get("/payments")
def payments():
    d = bank("demo")
    used = {i: c["id"] for c in COMPLAINTS for i in c["victims"]}
    return [{"id": x.id, "time": x.time, "from": x.src[-4:], "to": x.dst[-4:], "amount": x.amount, "mode": x.mode, "case": used.get(x.id)}
            for x in d.ledger if x.time.year == 2027 and not x.dst.startswith("CASH:")]


@app.post("/check")
def check(r: NewRun):
    """Checks a complaint before it is registered. Nothing is stored here."""
    c = complaint(r)
    return {k: c[k] for k in ("id", "title", "loss", "count", "first", "now", "victims")} | {"urgency": urgency(c)}


def complaint(r):
    """The case to investigate: one from the bank's list, or one registered on the screen."""
    if not r.complaint:
        return r.case
    if r.bank != "demo":
        raise HTTPException(422, "A complaint can only be registered for the demo bank.")
    c = r.complaint
    try:
        return bank("demo").registered(r.case, list(dict.fromkeys(c.payments)), c.received.replace(tzinfo=None), c.reason)
    except ValueError as e:
        raise HTTPException(422, str(e))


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


def launch(r, rid, wait):
    brain = Brain({"recorded": "recorded" if r.bank == "demo" else "offline", "live": "offline" if PUBLIC or not LIVE else "live", "rules": "offline"}[r.brain])
    try:
        team, graph, first, cfg = start(bank(r.bank, brain.mode == "live"), brain, complaint(r), r.challenger)
    except StopIteration:
        raise HTTPException(404, "No such case.")
    run = {"team": team, "graph": graph, "cfg": cfg, "bank": r.bank, "brain": brain, "state": first, "status": "working", "seconds": 0.0, "ask": r}
    if wait:
        work(run, first)
        for d in getattr(r, "acts", []):
            act(run, d)
    with LOCK:
        if len(RUNS) >= (300 if PUBLIC else 1000):          # keep memory small on a shared server
            RUNS.pop(next(iter(RUNS)))
        RUNS[rid] = run
    if not wait:
        threading.Thread(target=work, args=(run, first), daemon=True).start()
    return run


def act(run, d):
    if run["status"] != "waiting":
        raise HTTPException(409, "This case is not waiting for a decision.")
    if d.action == "more" and d.account not in run["state"]["codes"]:
        raise HTTPException(422, "Unknown account.")
    run["status"] = "working"
    work(run, Command(resume=d.model_dump()))


def address(r):
    return "r-" + base64.urlsafe_b64encode(r.model_dump_json(exclude_defaults=True).encode()).decode().rstrip("=")


def version(rid, run):
    """A short name for this exact investigation. It stays the same after the decision, so reports and the audit trail agree."""
    base = address(run["ask"].model_copy(update={"acts": []})) if rid.startswith("r-") else rid
    return hashlib.sha256(base.encode()).hexdigest()[:8]


def same_every_time(r):
    """Rules and saved answers give the same result each time. A live model does not."""
    return r.brain != "live" and (r.complaint is not None or any(c["id"] == r.case for c in bank(r.bank).complaints()))


@app.post("/runs")
def new_run(r: NewRun):
    fixed = same_every_time(r)
    rid = address(Recipe(**r.model_dump())) if fixed else uuid.uuid4().hex[:8]
    launch(Recipe(**r.model_dump()), rid, wait=fixed)
    return {"run": rid}


def get(rid):
    if rid in RUNS:
        return RUNS[rid]
    if rid.startswith("r-") and len(rid) < 4000:
        try:
            r = Recipe.model_validate_json(base64.urlsafe_b64decode(rid[2:] + "=" * (-len(rid[2:]) % 4)))
        except (ValueError, ValidationError):
            r = None
        if r and same_every_time(r):
            return launch(r, rid, wait=True)
    raise HTTPException(404, "This investigation is not in memory. Start it again.")


@app.get("/runs/{rid}")
def view(rid: str):
    run = get(rid)
    s, team = run["state"], run["team"]
    out = {"status": run["status"], "error": run.get("error"), "seconds": run["seconds"], "log": s.get("log", []), "brain": {"offline": "rules", "recorded": "recorded"}.get(run["brain"].mode, "live"),
           "case": run["ask"].case, "version": version(rid, run), "received": s["complaint"]["now"], "first": s["complaint"]["first"], "urgency": urgency(s["complaint"]),
           "complaint": run["ask"].complaint, "title": s["complaint"]["title"], "loss": s["complaint"]["loss"], "challenger": run["ask"].challenger,
           "calls": run["brain"].calls, "failures": run["brain"].failures, "currency": team.bank.currency, "bank": run["bank"],
           "report": s.get("report"), "holds": s.get("holds"), "decision": s.get("decision"), "accounts": [], "links": []}
    out["victims"] = s["complaint"]["victims"]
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
    out["frames"] = frames(s)
    return out


def frames(s):
    """The money trail as the team knew it after each set of opened accounts, so the screen can show it growing step by step."""
    comp, out = victim_names(s["complaint"]), {}
    for opened in [[]] + [l["opened"] for l in s["log"] if "opened" in l]:
        if len(opened) not in out:
            tr = follow(s["txs"].values(), comp, set(opened))
            out[len(opened)] = {"links": {l["tx"].id: round(l["stolen"], 2) for l in tr.links}, "left": {a: round(tr.stolen_in(a), 2) for a in tr.held}}
    return out


@app.post("/runs/{rid}/decide")
def decide(rid: str, d: Decide):
    run = get(rid)
    if run["status"] != "waiting":
        raise HTTPException(409, "This case is not waiting for a decision.")
    if same_every_time(run["ask"]):                     # the decision becomes part of the address
        r = run["ask"].model_copy(update={"acts": [*run["ask"].acts, d]})
        if len(r.acts) > 8:
            raise HTTPException(422, "This case was sent back too many times. Start it again.")
        rid = address(r)
        launch(r, rid, wait=True)
        return {"run": rid}
    if d.action == "more" and d.account not in run["state"]["codes"]:
        raise HTTPException(422, "Unknown account.")
    threading.Thread(target=act, args=(run, d), daemon=True).start()
    while run["status"] == "waiting":
        time.sleep(0.01)
    return {"run": rid}


def hide(a):
    return a if a.startswith("CASH:") else "ending " + a[-4:]


def masked(s, team, a):
    """Holders on the trail are named for the investigator. Everyone else, the victims included, is only an account ending."""
    name = (team.bank.profile(a) or {}).get("name", "") if a in s["codes"] else ""
    return f"{name} ({hide(a)})" if name else ("Cash at " + a[5:] if a.startswith("CASH:") else "Account " + hide(a))


@app.get("/runs/{rid}/evidence/{eid}")
def evidence(rid: str, eid: str):
    """What stands behind one line of the report."""
    run = get(rid)
    s, team = run["state"], run["team"]
    name = lambda a: f"{s['codes'].get(a, '')} {masked(s, team, a)}".strip()
    if eid in s["txs"]:
        x = s["txs"][eid]
    else:
        x = getattr(team.bank, "by_id", {}).get(eid)
    if x:
        return {"kind": "Payment", "From": name(x.src), "To": name(x.dst), "Amount": team.money(x.amount), "Time": x.time.strftime("%d %b %Y, %H:%M"), "Type": x.mode}
    for a, k in s["codes"].items():
        p = team.bank.profile(a)
        if p and eid == f"PRF-{k}":
            return {"kind": "Account profile", **{q.title(): v for q, v in p.items() if q != "documents"}, "Account": hide(a)}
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


WEB = Path(__file__).resolve().parent.parent / "web"


class Fresh(StaticFiles):
    """Browsers must ask for a newer file each time, so a page never runs with an old script after an update."""
    def file_response(self, *args, **kwargs):
        r = super().file_response(*args, **kwargs)
        r.headers["Cache-Control"] = "no-cache"
        return r


app.mount("/web", Fresh(directory=WEB), name="web")


@app.get("/")
def screen():
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})
