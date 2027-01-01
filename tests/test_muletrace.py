from datetime import datetime, timedelta

import pytest
from langgraph.types import Command

from muletrace.agents import NextWorker, OpenAccounts, Verdict, Verdicts, check_claims, start
from muletrace.banks import DemoBank
from muletrace.brain import Brain
from muletrace.money import Tx, follow

T0 = datetime(2027, 1, 1)


def box(opening, entries):
    """Runs one account's entries through the engine, as in the MHA worked examples."""
    txs, comp = [], {}
    for n, e in enumerate(entries):
        if e[0] == "in":
            txs.append(Tx(f"i{n}", T0 + timedelta(minutes=n), f"s{n}", "ACC", e[1])); comp[f"i{n}"] = e[2]
        else:
            txs.append(Tx(f"o{n}", T0 + timedelta(minutes=n), "ACC", f"d{n}", e[1]))
    return follow(txs, comp, {"ACC"}).held["ACC"]


def test_mha_example_1():
    h = box(873, [("in", 97000, "A"), ("out", 97000), ("in", 58000, "B"), ("out", 50000), ("in", 150000, "C")])
    assert h == pytest.approx({"A": 0, "B": 8000, "C": 150000})


def test_mha_example_2():
    h = box(0, [("in", 85326, "V"), ("in", 38443, "W"), ("in", 50000, "X"), ("in", 50000, "Y"), ("in", 30000, "Z"), ("out", 47226)])
    assert h == pytest.approx({"X": 40695.08, "V": 69446.97, "Y": 40695.08, "Z": 24417.05, "W": 31288.82}, abs=0.011)


def run(case, challenger=True, brain=None):
    team, g, first, cfg = start(DemoBank(), brain or Brain("offline"), case, challenger)
    return team, g, cfg, g.invoke(first, cfg)


def test_abstract_case():
    team, g, cfg, s = run("CASE-1")
    assert [(h["code"], h["amount"], h["balance"]) for h in s["holds"]] == [("D", 60000, 82000)]
    tr = team.trail(s)
    assert sum(tr.stolen_in(a) for a in tr.held) == pytest.approx(100000)      # every rupee is accounted for
    assert s["loops"] == 1 and not s["report"]["removed"]


def test_without_challenger_the_shop_is_held():
    *_, s = run("CASE-1", challenger=False)
    assert {h["code"]: h["amount"] for h in s["holds"]} == {"C": 30000, "D": 60000}


def test_two_victims_and_genuine_sale():
    *_, s = run("CASE-2")
    assert s["holds"][0]["by_victim"] == {"Victim 1": 40000, "Victim 2": 20000}
    assert run("CASE-3")[3]["holds"] == []


def test_nothing_is_decided_without_a_person_and_edits_are_capped():
    _, g, cfg, s = run("CASE-1")
    assert "decision" not in s and g.get_state(cfg).next == ("investigator",)
    acc = s["holds"][0]["account"]
    s = g.invoke(Command(resume={"action": "edit", "amounts": {acc: 999999}}), cfg)
    assert s["decision"]["holds"][0]["amount"] == 60000


def test_reject_and_more_evidence():
    _, g, cfg, s = run("CASE-1")
    acc = s["holds"][0]["account"]
    s = g.invoke(Command(resume={"action": "more", "account": acc}), cfg)
    assert g.get_state(cfg).next == ("investigator",) and s["holds"][0]["amount"] == 60000
    s = g.invoke(Command(resume={"action": "reject"}), cfg)
    assert s["decision"]["holds"] == []


def test_claim_checker():
    src = "Account D holds ₹60,000."
    ok = {"text": "₹60,000 is in D.", "evidence": ["T107"]}
    bad = [{"text": "₹60,000 is in D.", "evidence": ["T999"]}, {"text": "₹75,000 is in D.", "evidence": ["T107"]}, {"text": "D is guilty.", "evidence": []}]
    kept, removed = check_claims([ok, *bad], {"T107"}, src)
    assert kept == [ok] and len(removed) == 3


class Liar(Brain):
    """A badly behaved AI: wrong workers, unknown accounts, clears everyone without a fact."""
    def __init__(self): super().__init__("live"); self.seen = []
    def ask(self, role, facts, shape):
        self.seen.append(str(facts))
        if shape is NextWorker: return NextWorker(next="freeze_everyone", reason="x")
        if shape is OpenAccounts: return OpenAccounts(open=["ZZ", "B", "C"], reason="x")
        if shape is Verdicts: return Verdicts(verdicts=[Verdict(account=k, verdict="cleared", argument="Trust me.", evidence=["DOC-9"]) for k in "CD"])
        return None


def test_a_bad_ai_cannot_break_the_result_and_sees_no_names():
    b = Liar()
    *_, s = run("CASE-1", brain=b)
    assert [(h["code"], h["amount"]) for h in s["holds"]] == [("D", 60000)]
    text = " ".join(b.seen)
    assert not any(x in text for x in ("Karan", "Sai Mobiles", "50101590", "50090415", "PH-42"))


def test_ai_that_stops_early_does_not_loop():
    class Lazy(Brain):
        def __init__(self): super().__init__("live")
        def ask(self, role, facts, shape):
            return OpenAccounts(open=[], reason="small") if shape is OpenAccounts else None
    *_, s = run("CASE-1", brain=Lazy())
    assert s["stopped"] and s["report"]


def test_report_says_when_it_lists_only_some_accounts_and_never_rounds_a_score_up_to_70():
    from muletrace.agents import Team
    bank = DemoBank()
    txs = [Tx("T1", T0, "V", "X0", 1000.0)] + [Tx(f"T{n + 2}", T0 + timedelta(minutes=n + 1), f"X{n}", f"X{n + 1}", 950.0 - n) for n in range(20)]
    c = {"complaint": {"victims": ["T1"]}, "txs": {x.id: x for x in txs}, "opened": [f"X{n}" for n in range(20)],
         "codes": {f"X{n}": f"C{n}" for n in range(21)}, "scores": {f"X{n}": {"score": 69.6, "why": []} for n in range(21)}}
    team = Team(bank, Brain("offline"))
    facts = [f["fact"] for f in team.report_facts(c, team.trail(c), [])]
    assert facts[0].startswith("Disputed money reached 21 accounts in total")
    assert any("score is 69, below 70" in f for f in facts)


def test_networkx_finds_money_that_comes_back():
    from muletrace.agents import find_circle
    hops = [("V", "A"), ("A", "B"), ("B", "C"), ("C", "A")]
    txs = [Tx(f"T{n}", T0 + timedelta(minutes=n), a, b, 100.0) for n, (a, b) in enumerate(hops)]
    assert set(find_circle(follow(txs, {"T0": "Victim 1"}, {"A", "B", "C"}), {"A": "A", "B": "B", "C": "C"})) == {"A", "B", "C"}
    assert find_circle(follow(txs[:3], {"T0": "Victim 1"}, {"A", "B", "C"}), {"A": "A", "B": "B", "C": "C"}) is None


def test_saved_answers_cover_every_demo_case_and_change_no_amount():
    for case in ("CASE-1", "CASE-2", "CASE-3", "CASE-4", "CASE-5"):
        for challenger in (True, False):
            b = Brain("recorded")
            team, *_, s = run(case, challenger, b)
            assert b.calls and not b.failures and s["report"]["by"] == "AI" and not s["report"]["removed"]
            plain = run(case, challenger)[3]
            assert [(h["code"], h["amount"]) for h in s["holds"]] == [(h["code"], h["amount"]) for h in plain["holds"]]


def test_an_open_case_survives_a_new_server():
    from fastapi.testclient import TestClient
    from muletrace import api
    c = TestClient(api.app)
    rid = c.post("/runs", json={"case": "CASE-1", "brain": "recorded"}).json()["run"]
    api.RUNS.clear()
    v = c.get(f"/runs/{rid}").json()
    assert v["status"] == "waiting" and v["brain"] == "recorded" and v["holds"][0]["amount"] == 60000
    last = v["frames"][str(max(int(k) for k in v["frames"]))]
    assert last["left"] == {a["account"]: a["left"] for a in v["accounts"]}
    api.RUNS.clear()
    done = c.post(f"/runs/{rid}/decide", json={"action": "edit", "amounts": {v["holds"][0]["account"]: 5000}, "note": "x"}).json()["run"]
    api.RUNS.clear()
    d = c.get(f"/runs/{done}").json()
    assert d["status"] == "done" and d["decision"]["holds"][0]["amount"] == 5000
    assert c.get(f"/runs/{rid}").json()["status"] == "waiting"
    assert c.post(f"/runs/{done}/decide", json={"action": "approve"}).status_code == 409
    assert [c.get(f"/runs/{x}").status_code for x in ("r-abc", "r-%%%", "nope")] == [404] * 3
    assert c.post("/runs", json={"case": "NOPE"}).status_code == 404


def test_online_visitors_store_nothing_and_cannot_use_live_ai(monkeypatch):
    from fastapi.testclient import TestClient
    from muletrace import api
    monkeypatch.setattr(api, "PUBLIC", True)
    c = TestClient(api.app)
    before = c.get("/cases").json()
    assert c.post("/check", json={"case": "REG-1", "complaint": {"payments": ["T701"], "received": "2027-01-01T12:00"}}).status_code == 200
    assert c.post("/cases", json={}).status_code == 405 and c.get("/cases").json() == before
    rid = c.post("/runs", json={"case": "CASE-1", "brain": "live"}).json()["run"]
    assert api.RUNS[rid]["brain"].mode == "offline"


def test_a_registered_complaint_is_investigated_and_survives_a_new_server():
    from fastapi.testclient import TestClient
    from muletrace import api
    c = TestClient(api.app)
    new = {"case": "REG-1", "brain": "recorded", "complaint": {"payments": ["T701", "T702"], "received": "2027-01-01T11:30", "reason": "takeover"}}
    seen = c.post("/check", json=new).json()
    assert seen["loss"] == 120000 and seen["title"] == "Account takeover"
    rid = c.post("/runs", json=new).json()["run"]
    v = c.get(f"/runs/{rid}").json()
    assert sum(h["amount"] for h in v["holds"]) == 100000 and v["failures"] == 0 and v["calls"]
    api.RUNS.clear()
    done = c.post(f"/runs/{rid}/decide", json={"action": "approve"}).json()["run"]
    api.RUNS.clear()
    d = c.get(f"/runs/{done}").json()
    assert d["status"] == "done" and d["version"] == v["version"] and d["case"] == "REG-1"


@pytest.mark.parametrize("bad", [{"payments": [], "received": "2027-01-01T12:00"}, {"payments": ["T999"], "received": "2027-01-01T12:00"},
                                 {"payments": ["T701"], "received": "2027-01-01T08:00"}, {"payments": ["T701"], "received": "soon"}])
def test_a_wrong_complaint_is_refused(bad):
    from fastapi.testclient import TestClient
    from muletrace import api
    c = TestClient(api.app)
    for path in ("/check", "/runs"):
        assert c.post(path, json={"case": "REG-1", "complaint": bad}).status_code == 422
    assert c.post("/runs", json={"case": "<b>", "complaint": {"payments": ["T701"], "received": "2027-01-01T12:00"}}).status_code == 422


def test_an_alert_finds_the_circle_and_a_referral_defends_the_travel_agency():
    *_, s = run("CASE-4")
    assert sum(h["amount"] for h in s["holds"]) == 147000
    assert any("round in a circle: A to B to C and back to A" in x["text"] for x in s["report"]["claims"])
    *_, s = run("CASE-5")
    assert {h["code"]: h["amount"] for h in s["holds"]} == {"B": 15000, "C": 80000, "E": 95000}
    assert "D" in {h["code"] for h in run("CASE-5", challenger=False)[3]["holds"]}


def test_two_payments_from_one_customer_are_one_victim():
    bank = DemoBank()
    team, g, first, cfg = start(bank, Brain("offline"), bank.registered("REG-1", ["T701", "T702"], datetime(2027, 1, 1, 18)))
    assert {v for h in g.invoke(first, cfg)["holds"] for v in h["by_victim"]} == {"Victim 1"}


def test_evidence_hides_account_numbers_and_victims():
    from fastapi.testclient import TestClient
    from muletrace import api
    c = TestClient(api.app)
    rid = c.post("/runs", json={"case": "CASE-1", "brain": "rules"}).json()["run"]
    text = c.get(f"/runs/{rid}/evidence/T101").text + c.get(f"/runs/{rid}/evidence/PRF-D").text
    assert "Anil" not in text and "50101590" not in text and "ending 1590" in text and "Karan Joshi" in text


def test_ibm_cases_work_from_the_small_extract_and_can_be_rebuilt():
    from fastapi.testclient import TestClient
    from muletrace import api
    c = TestClient(api.app)
    rows = c.get("/cases?source=ibm").json()
    assert len(rows) == 13 and all(r["id"].startswith("IBM-") for r in rows)
    for r in rows:
        rid = c.post("/runs", json={"bank": "ibm", "case": r["id"]}).json()["run"]
        v = c.get(f"/runs/{rid}").json()
        assert v["status"] == "waiting" and v["accounts"] and all(a["score"] is not None for a in v["accounts"] if not a["cash"])
        done = c.post(f"/runs/{rid}/decide", json={"action": "approve", "amounts": {h["account"]: h["amount"] for h in v["holds"]}}).json()["run"]
        api.RUNS.clear()                                    # another server, which has never seen this case
        again = c.get(f"/runs/{done}").json()
        assert again["decision"]["holds"] == v["holds"] and again["version"] == v["version"]
        a = c.get(f"/runs/{done}/answer").json()
        assert 0 <= a["found"] <= a["links"] and a["links"] >= 2
    assert c.get("/cases?source=other").status_code == 422


def test_browsers_always_check_for_newer_files():
    from fastapi.testclient import TestClient
    from muletrace import api
    c = TestClient(api.app)
    first = c.get("/web/app.js")
    assert first.headers["cache-control"] == c.get("/").headers["cache-control"] == "no-cache"
    assert c.get("/web/app.js", headers={"If-None-Match": first.headers["etag"]}).status_code == 304
