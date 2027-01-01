"""Five specialist agents and one supervisor, joined with LangGraph.

Code calculates every amount and score. The brain (an LLM, or written rules when offline) only chooses,
argues and writes. Code then checks what it said.
"""
import re
from typing import Literal, TypedDict

import networkx as nx
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel

from .banks import FAR_HOPS, HOLD_SCORE, SHOP_PAYERS, SMALL_USD
from .money import follow

MAX_OPEN = 40        # the Tracer may open at most this many accounts in one case
TRACER_STEPS = 3     # then the Tracer reports back, and the supervisor decides if it should continue
MAX_LOOPS = 2        # the Challenger may send the case back at most this many times


# ---------- the shapes the brain must answer in ----------
class NextWorker(BaseModel):
    next: str
    reason: str

class OpenAccounts(BaseModel):
    open: list[str]
    reason: str

class Verdict(BaseModel):
    account: str
    verdict: Literal["cleared", "not_cleared", "need_history"]
    argument: str
    evidence: list[str]

class Verdicts(BaseModel):
    verdicts: list[Verdict]

class Claim(BaseModel):
    text: str
    evidence: list[str]

class Draft(BaseModel):
    summary: str
    claims: list[Claim]


class Case(TypedDict, total=False):
    """The shared case file. Every agent reads it and returns only what it changed."""
    complaint: dict
    use_challenger: bool
    urgency: dict
    opened: list
    txs: dict
    codes: dict           # real account -> code such as "D". Only codes reach the LLM.
    scores: dict
    verdicts: dict
    history: dict
    wanted: list          # accounts the Challenger or the investigator wants looked into
    loops: int
    stopped: bool         # the Tracer decided that the rest is too small to follow
    holds: list
    report: dict
    decision: dict
    next: str
    log: list


def victim_names(complaint):
    """{payment: victim}. Two payments from the same customer belong to one victim."""
    seen, out = {}, {}
    sender = {x.id: x.src for x in complaint.get("victim_txs", [])}
    for i in complaint["victims"]:
        out[i] = seen.setdefault(sender.get(i, i), f"Victim {len(seen) + 1}")
    return out


def letters(n):
    return chr(65 + n) if n < 26 else letters(n // 26 - 1) + chr(65 + n % 26)


class Team:
    def __init__(self, bank, brain):
        self.bank, self.brain = bank, brain

    # ---------- helpers ----------
    def money(self, x):
        if self.bank.currency == "$":
            return f"${x:,.2f}"
        whole, s = f"{x:.2f}".rstrip("0").rstrip("."), ""
        part, _, dec = whole.partition(".")
        head, tail = part[:-3], part[-3:]
        while head:
            s, head = head[-2:] + "," + s, head[:-2]
        return "₹" + s + tail + ("." + dec if dec else "")

    def trail(self, c):
        comp = victim_names(c["complaint"])
        return follow(c["txs"].values(), comp, set(c.get("opened", [])))

    def code_new(self, c, trail):
        codes = dict(c.get("codes", {}))
        for l in trail.links:
            a = l["tx"].dst
            if a not in codes and not a.startswith("CASH:"):
                codes[a] = letters(len(codes))
        return codes

    def say(self, c, who, did, why, by=None, **extra):
        return c.get("log", []) + [{"who": who, "did": did, "why": why, "by": by or "code", **extra}]

    def who_thought(self, answer):
        if answer is not None:
            return "AI"
        return {"offline": "rule", "recorded": "rule (no recorded answer)"}.get(self.brain.mode, "rule (the AI did not answer)")

    def asked(self, ans):
        """What the language model was told and what it answered, kept for the screen's inspector."""
        return {"asked": self.brain.last} if ans is not None and getattr(self.brain, "last", None) else {}

    def suspicious(self, c, trail):
        return [a for a, s in c.get("scores", {}).items() if s["score"] >= HOLD_SCORE and trail.stolen_in(a) > 0.5]

    def frontier(self, c, trail):
        return [a for a in trail.held if a not in c.get("opened", []) and not a.startswith("CASH:") and trail.stolen_in(a) > 0.01]

    # ---------- Supervisor: who works next? ----------
    def options(self, c):
        """Code lists the sensible next steps. The brain may only choose from this list."""
        if "urgency" not in c:
            return ["triage"]
        if "txs" not in c or c.get("wanted"):
            return ["tracer"]
        tr = self.trail(c)
        more = bool(self.frontier(c, tr)) and len(c["opened"]) < MAX_OPEN and not c.get("stopped")
        if any(a not in c.get("scores", {}) for a in c["codes"]):
            return ["tracer", "scorer"] if more else ["scorer"]
        todo = [a for a in self.suspicious(c, tr) if a not in c.get("verdicts", {})]
        if c["use_challenger"] and todo:
            return ["challenger"]          # a hold can never be proposed before the defence has spoken
        return ["tracer", "action"] if more else ["action"]

    def supervisor(self, c):
        opts = self.options(c)
        ans, show = None, {"options": opts}
        if len(opts) > 1:
            tr = self.trail(c)
            ans = self.brain.ask(
                "You are the team lead. Choose who works next: 'tracer' follows the money into more accounts, 'scorer' scores the accounts "
                "found so far, 'action' finishes the report. "
                "Choose tracer while a meaningful part of the stolen money sits in accounts nobody has checked.",
                {"options": opts, "not_checked": [{"account": c["codes"][a], "stolen": self.money(tr.stolen_in(a))} for a in self.frontier(c, tr)],
                 "loss": self.money(c["complaint"]["loss"])}, NextWorker)
        if ans and ans.next in opts:
            return {"next": ans.next, "log": self.say(c, "Supervisor", f"Sends the case to {ans.next.title()}", ans.reason, "AI", to=ans.next, **show, **self.asked(ans))}
        reasons = {"triage": "A new case always starts with its urgency.", "tracer": "Some of the money has not been followed yet.",
                   "scorer": "New accounts were found and need a score.", "challenger": "Suspicious accounts must be defended before any hold.",
                   "action": "The evidence is complete, so the report can be written."}
        if c.get("wanted") and opts == ["tracer"]:
            reasons["tracer"] = "The evidence is weak, so the Tracer must look further back."
        return {"next": opts[0], "log": self.say(c, "Supervisor", f"Sends the case to {opts[0].title()}", reasons[opts[0]],
                                                 "only one possible step" if len(opts) == 1 else self.who_thought(ans), to=opts[0], **show)}

    # ---------- Triage: which case first? ----------
    def triage(self, c):
        x = c["complaint"]
        u = urgency(x)
        return {"urgency": u, "log": self.say(c, "Triage", f"Urgency {u['points']:,.0f}",
                f"{self.money(x['loss'])} was lost and {u['hours']:.1f} hours have passed. The value halves every 6 hours because money moves fast.",
                loss=x["loss"], hours=u["hours"], points=u["points"])}

    # ---------- Tracer: where did the money go? ----------
    def tracer(self, c):
        txs = dict(c.get("txs") or {x.id: x for x in c["complaint"]["victim_txs"]})
        opened, hist = list(c.get("opened", [])), dict(c.get("history", {}))
        log, now = c, c["complaint"]["now"]
        if c.get("wanted"):
            tr = self.trail(c)
            for a in c["wanted"]:
                hist[a] = self.bank.history(a, tr.first_in[a])
            names = ", ".join(c["codes"][a] for a in c["wanted"])
            return {"history": hist, "wanted": [], "loops": c.get("loops", 0) + 1,
                    "verdicts": {a: v for a, v in c.get("verdicts", {}).items() if a not in c["wanted"]},
                    "log": self.say(c, "Tracer", f"Looked back at the past of {names}", "More was needed on what these accounts did before the stolen money came.",
                                    opened=list(opened), past=[{"code": c["codes"][a], "payers": hist[a]["payers"], "payments": hist[a]["payments_in"],
                                                                "quick": hist[a]["quick_pass"]} for a in c["wanted"]])}
        work = {**c, "txs": txs, "opened": opened}
        stopped = False
        for _ in range(TRACER_STEPS):
            tr = self.trail(work)
            work["codes"] = self.code_new(work, tr)
            front = self.frontier(work, tr)
            if not front or len(opened) >= MAX_OPEN:
                break
            by_code = {work["codes"][a]: a for a in front}
            choices = [{"code": k, "stolen": tr.stolen_in(a), "hop": tr.hops[a]} for k, a in by_code.items()]
            ans = None
            if len(front) > 1:       # one branch is no choice, so no need to ask
                ans = self.brain.ask(
                    "You are the detective. Each account below received stolen money and has not been opened yet. Choose which to open "
                    "next. You may choose several. Choose none only if what is left is too small to matter.",
                    {"loss": self.money(c["complaint"]["loss"]), "accounts": [
                        {"account": k, "stolen_received": self.money(tr.stolen_in(a)), "steps_from_victim": tr.hops[a],
                         "arrived": tr.first_in[a]} for k, a in by_code.items()]}, OpenAccounts)
            if ans is not None:
                pick = [by_code[k] for k in ans.open if k in by_code]
                if not pick:
                    log = {**log, "log": self.say(log, "Tracer", "Stopped tracing", ans.reason, "AI", choices=choices, picked=[], opened=list(opened), **self.asked(ans))}
                    stopped = True
                    break
                why, by = ans.reason, "AI"
            else:
                pick = [max(front, key=tr.stolen_in)]
                why, by = "It holds the largest unchecked amount.", "only one branch" if len(front) == 1 else self.who_thought(None)
            for a in pick[:MAX_OPEN - len(opened)]:
                opened.append(a)
                new = self.bank.outgoing(a, tr.first_in[a], now)
                txs.update({x.id: x for x in new})
            work["opened"] = opened
            log = {**log, "log": self.say(log, "Tracer", "Opened account " + ", ".join(work["codes"][a] for a in pick), why, by,
                                           choices=choices, picked=[work["codes"][a] for a in pick], opened=list(opened), **self.asked(ans))}
        return {"txs": txs, "opened": opened, "codes": self.code_new(work, self.trail(work)), "stopped": stopped, "log": log["log"]}

    # ---------- Scorer: how suspicious? ----------
    def scorer(self, c):
        tr = self.trail(c)
        s = self.bank.scores(list(c["codes"]), tr, c["complaint"]["now"])
        high = [c["codes"][a] for a in s if s[a]["score"] >= HOLD_SCORE]
        return {"scores": s, "log": self.say(c, "Scorer", f"Scored {len(s)} accounts, {len(high)} at {HOLD_SCORE} or above",
                                            ("High: " + ", ".join(high[:12])) if high else "No account looks suspicious.",
                                            scores=[{"code": c["codes"][a], "score": x["score"], "why": x["why"]} for a, x in s.items()])}

    # ---------- Challenger: could this person be innocent? ----------
    def evidence(self, c, tr, a):
        """Code collects facts for and against. The brain can only use these."""
        good, bad, p, h = [], [], self.bank.profile(a), c.get("history", {}).get(a)
        inn = [l["tx"].id for l in tr.links if l["tx"].dst == a]
        if p:
            pid = f"PRF-{c['codes'][a]}"
            for d in p["documents"]:
                if d["tx"] in inn:
                    good.append({"id": d["id"], "fact": d["text"], "strong": True})
            if p.get("business"):
                good.append({"id": pid, "fact": f"{p['business']}, account open since {p['opened'][:4]}", "strong": False})
            twins = [c["codes"][b] for b in c["codes"] if b != a and (self.bank.profile(b) or {}).get("phone") == p["phone"]]
            if twins:
                bad.append({"id": pid, "fact": f"It uses the same phone as account {', '.join(twins)}"})
        if h:
            if h["payers"] >= SHOP_PAYERS:
                good.append({"id": h["sample"][0], "fact": f"{h['payers']} different people paid this account before, like a real business", "strong": True})
            for i, o in h["quick_pass"]:
                bad.append({"id": i, "also": o, "fact": f"Earlier payment {i} was sent on within an hour in {o}"})
            if self.bank.currency == "$" and tr.hops[a] >= FAR_HOPS and tr.stolen_in(a) < SMALL_USD and c["scores"][a]["score"] < 99:
                good.append({"id": inn[0], "fact": f"{tr.hops[a]} steps from the victim with only a small amount, which fits an ordinary payment", "strong": True})
        return good, bad

    def challenger(self, c):
        tr = self.trail(c)
        todo = [a for a in self.suspicious(c, tr) if a not in c.get("verdicts", {})]
        ev = {a: self.evidence(c, tr, a) for a in todo}
        can_ask = c.get("loops", 0) < MAX_LOOPS
        ans = self.brain.ask(
            "You are the defence lawyer for these account holders. For each account, look for an innocent explanation. Verdicts: "
            "'cleared' if the facts for innocence are convincing, and you must cite their ids. 'need_history' if the facts are too weak "
            "to decide and history_seen is false. 'not_cleared' if the history was seen and no good defence exists. "
            "Be fair: do not clear someone without a real fact. Keep each argument to two short sentences.",
            {"accounts": [{"account": c["codes"][a], "suspicion_score": c["scores"][a]["score"], "score_reasons": c["scores"][a]["why"],
                           "facts_for_innocence": ev[a][0], "facts_against": ev[a][1],
                           "history_seen": a in c.get("history", {}) or not can_ask} for a in todo]}, Verdicts)
        said = {v.account: v for v in ans.verdicts} if ans else {}
        verdicts, wanted, log = dict(c.get("verdicts", {})), [], c
        for a in todo:
            code, (good, bad) = c["codes"][a], ev[a]
            seen = a in c.get("history", {}) or not can_ask
            v, by = said.get(code), "AI"
            ids = {g["id"] for g in good}
            # Code checks the lawyer: no clearing without a real fact, no second request for the same history.
            if v and (v.verdict == "cleared" and not (set(v.evidence) & ids) or v.verdict == "need_history" and seen):
                v = None
                by = "rule (the AI's answer failed the check)"
            if not v:
                by = by if by.startswith("rule") else self.who_thought(None)
                strong = [g for g in good if g["strong"]]
                if strong and not bad:
                    v = Verdict(account=code, verdict="cleared", argument=sentence(strong[:1]), evidence=[g["id"] for g in good])
                elif not seen:
                    v = Verdict(account=code, verdict="need_history", argument="There is not enough evidence on either side.", evidence=[])
                else:
                    v = Verdict(account=code, verdict="not_cleared", argument=sentence(bad) or "No innocent explanation was found.",
                                evidence=[i for b in bad for i in (b["id"], b.get("also")) if i])
            word = {"cleared": "has a good defence", "not_cleared": "has no good defence", "need_history": "needs more evidence"}[v.verdict]
            log = {**log, "log": self.say(log, "Challenger", f"Account {code} {word}", v.argument, by, code=code, verdict=v.verdict, cited=v.evidence,
                                           good=good, bad=bad, **(self.asked(ans) if by == "AI" else {}))}
            if v.verdict == "need_history":
                wanted.append(a)
            else:
                verdicts[a] = {**v.model_dump(), "by": by}
        return {"verdicts": verdicts, "wanted": wanted, "log": log["log"]}

    # ---------- Action: the smallest fair hold, and the report ----------
    def action(self, c):
        tr, codes = self.trail(c), c["codes"]
        holds = []
        for a in self.suspicious(c, tr):
            if c.get("verdicts", {}).get(a, {}).get("verdict") == "cleared":
                continue
            amt, bal = round(tr.stolen_in(a), 2), self.bank.balance(a, c["complaint"]["now"])
            holds.append({"account": a, "code": codes[a], "amount": amt, "balance": bal,
                          "by_victim": {v: round(x, 2) for v, x in tr.held[a].items() if x > 0.005}})
        facts = self.report_facts(c, tr, holds)
        ans = self.brain.ask(
            "You write the evidence report for a bank investigator. Write a two-sentence summary and one claim for each fact that matters. "
            "Each claim must list the evidence ids it rests on, copied exactly. Copy amounts exactly as written. The bank decides, so "
            "say 'we propose', never 'we will freeze'. Each claim is at most two short sentences and covers only what its evidence shows.", {"facts": facts}, Draft)
        d = ans or Draft(summary=self.plain_summary(c, holds), claims=[Claim(text=f["fact"], evidence=f["ids"]) for f in facts])
        kept, removed = check_claims([x.model_dump() for x in d.claims], self.valid_ids(c, tr), " ".join(f["fact"] for f in facts))
        if check_amounts(d.summary, " ".join(f["fact"] for f in facts) + self.plain_summary(c, holds)):
            d.summary = self.plain_summary(c, holds)
        total = sum(h["amount"] for h in holds)
        return {"holds": holds, "report": {"summary": d.summary, "claims": kept, "removed": removed, "by": self.who_thought(ans)},
                "log": self.say(c, "Action", f"Proposes {self.money(total)} on {len(holds)} account{'s' if len(holds) != 1 else ''}" if holds else "Proposes no hold",
                                f"Report written. {len(kept)} claims kept, {len(removed)} removed because their evidence did not match.", self.who_thought(ans),
                                holds=[{"code": h["code"], "amount": h["amount"]} for h in holds], kept=len(kept), removed=len(removed), **self.asked(ans))}

    def plain_summary(self, c, holds):
        loss = self.money(c["complaint"]["loss"])
        if not holds:
            return f"We followed {loss} and propose no hold."
        return f"We followed {loss} and propose holding {self.money(sum(h['amount'] for h in holds))} in {len(holds)} account{'s' if len(holds) > 1 else ''}."

    def report_facts(self, c, tr, holds):
        codes, m, out = c["codes"], self.money, []
        held = {h["account"]: h for h in holds}
        show = sorted(codes, key=lambda a: (-tr.stolen_in(a) * (a in held), tr.hops[a]))[:max(14, len(holds) + 3)]
        if len(show) < len(codes):
            out.append({"fact": f"Disputed money reached {len(codes)} accounts in total. This report lists the {len(show)} that matter most.", "ids": c["complaint"]["victims"]})
        for a in show:
            ins = [l["tx"].id for l in tr.links if l["tx"].dst == a]
            outs = [l["tx"].id for l in tr.links if l["tx"].src == a]
            left, k = tr.stolen_in(a), codes[a]
            base = f"Account {k} received {m(tr.received[a])} of disputed money"
            if a in held:
                h = held[a]
                split = "" if len(h["by_victim"]) < 2 else " (" + ", ".join(f"{v}: {m(x)}" for v, x in h["by_victim"].items()) + ")"
                own = f" The other {m(h['balance'] - h['amount'])} in the account stays usable." if h["balance"] and h["balance"] - h["amount"] > 0.5 else ""
                out.append({"fact": f"{base} and {m(left)} is still there{split}. We propose holding {m(left)}.{own}", "ids": ins + outs})
                v = c.get("verdicts", {}).get(a)
                if v and v["evidence"]:
                    out.append({"fact": f"Account {k}: {v['argument']}", "ids": list(dict.fromkeys(v["evidence"] + ins + outs))})
            elif c.get("verdicts", {}).get(a, {}).get("verdict") == "cleared":
                v = c["verdicts"][a]
                out.append({"fact": f"{base}, but we propose no hold. {v['argument']}", "ids": ins + v["evidence"]})
            elif left <= 0.5:
                out.append({"fact": f"{base} and sent all of it on, so nothing is left to hold.", "ids": ins + outs})
            else:
                out.append({"fact": f"{base}. Its suspicion score is {int(c['scores'][a]['score'])}, below {HOLD_SCORE}, so we propose no hold.", "ids": ins})
        ring = find_circle(tr, codes)
        if ring:
            out.append({"fact": f"The money went round in a circle: {' to '.join(codes[a] for a in ring)} and back to {codes[ring[0]]}.",
                        "ids": [l["tx"].id for l in tr.links if (l["tx"].src, l["tx"].dst) in set(zip(ring, ring[1:] + ring[:1]))]})
        for l in tr.links:
            if l["tx"].dst.startswith("CASH:"):
                out.append({"fact": f"{m(l['stolen'])} was withdrawn in cash at {l['tx'].dst[5:]} from account {codes.get(l['tx'].src, '?')}.", "ids": [l["tx"].id]})
        return out

    def valid_ids(self, c, tr):
        ids = {l["tx"].id for l in tr.links} | {f"PRF-{k}" for k in c["codes"].values()}
        for a in c["codes"]:
            ids |= {d["id"] for d in (self.bank.profile(a) or {}).get("documents", [])}
        for h in c.get("history", {}).values():
            ids |= set(h["sample"]) | {i for pair in h["quick_pass"] for i in pair}
        return ids

    # ---------- Investigator: a person decides ----------
    def investigator(self, c):
        d = interrupt({"holds": c["holds"], "report": c["report"]})      # the graph stops here until a person answers
        if d["action"] == "more":
            return {"wanted": [d["account"]], "next": "supervisor",
                    "log": self.say(c, "Investigator", f"Asked for more evidence on account {c['codes'][d['account']]}", d.get("note") or "No note.", "a person")}
        tr, final = self.trail(c), []
        if d["action"] != "reject":
            for h in c["holds"]:
                want = float(d.get("amounts", {}).get(h["account"], h["amount"]))
                # Even a person cannot hold more than the stolen money that is in the account.
                want = round(max(0, min(want, tr.stolen_in(h["account"]))), 2)
                if want:
                    final.append({**h, "amount": want})
        word = {"approve": "Approved the hold", "edit": "Edited the hold", "reject": "Rejected the hold"}[d["action"]]
        return {"decision": {"action": d["action"], "holds": final, "note": d.get("note", "")}, "next": "end",
                "log": self.say(c, "Investigator", word, d.get("note") or "No note.", "a person")}


def find_circle(tr, codes):
    """Money that returns to an earlier account is a classic laundering shape. NetworkX finds it."""
    g = nx.DiGraph((l["tx"].src, l["tx"].dst) for l in tr.links if l["tx"].src in codes and l["tx"].dst in codes)
    rings = []
    for ring in nx.simple_cycles(g, length_bound=8):        # written from its first account, so the report is the same every time
        i = min(range(len(ring)), key=lambda n: (len(codes[ring[n]]), codes[ring[n]]))
        rings.append(ring[i:] + ring[:i])
    return min(rings, key=lambda r: (len(r), [codes[a] for a in r]), default=None)


def sentence(facts):
    return " ".join(f["fact"].rstrip(".") + "." for f in facts)


def urgency(x):
    hours = max((x["now"] - x["first"]).total_seconds() / 3600, 0)
    return {"hours": hours, "points": x["loss"] * 0.5 ** (hours / 6)}


AMOUNT = re.compile(r"(?:₹|\$|Rs\.?\s?)\s?([\d,]+(?:\.\d+)?)")


def check_amounts(text, source):
    """Amounts written in `text` that code never calculated."""
    n = lambda s: {round(float(x.replace(",", "").rstrip(".") or 0), 2) for x in AMOUNT.findall(s)}
    return n(text) - n(source)


def check_claims(claims, valid, source):
    """The claim checker. A claim stays only if its evidence exists and its amounts came from code."""
    kept, removed = [], []
    for c in claims:
        bad_ids = [i for i in c["evidence"] if i not in valid]
        if not c["evidence"]:
            removed.append({**c, "why": "It cites no evidence."})
        elif bad_ids:
            removed.append({**c, "why": f"{', '.join(bad_ids)} is not in this case."})
        elif check_amounts(c["text"], source):
            removed.append({**c, "why": "It contains an amount that our code did not calculate."})
        else:
            kept.append(c)
    return kept, removed


def build(bank, brain):
    """Joins the team into one LangGraph graph. Every worker reports back to the supervisor."""
    team, g = Team(bank, brain), StateGraph(Case)
    workers = ["triage", "tracer", "scorer", "challenger", "action"]
    for name in ["supervisor", *workers, "investigator"]:
        g.add_node(name, getattr(team, name))
    g.add_edge(START, "supervisor")
    g.add_conditional_edges("supervisor", lambda c: c["next"], workers)
    for w in workers[:-1]:
        g.add_edge(w, "supervisor")
    g.add_edge("action", "investigator")
    g.add_conditional_edges("investigator", lambda c: c["next"], {"supervisor": "supervisor", "end": END})
    return team, g.compile(checkpointer=MemorySaver(serde=JsonPlusSerializer(allowed_msgpack_modules=[("muletrace.money", "Tx")])))


def start(bank, brain, case_id, use_challenger=True):
    team, graph = build(bank, brain)
    first = {"complaint": bank.case(case_id), "use_challenger": use_challenger, "log": [], "loops": 0}
    return team, graph, first, {"configurable": {"thread_id": first["complaint"]["id"]}, "recursion_limit": 60}
