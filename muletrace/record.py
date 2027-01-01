"""Asks the language model every question the demo cases can raise, once, and saves the real answers.

The online demo has no AI account behind it, so it replays these answers. Code still checks each one, exactly as in a live run.
Run again only when the questions change:  .venv/bin/python -m muletrace.record
"""
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

from langgraph.types import Command

from .agents import start
from .banks import COMPLAINTS, DemoBank
from .brain import SAVED, Brain, key, saved

# Complaints that a visitor can register on the screen, with the payments nobody has reported yet.
RECEIVED = datetime(2027, 1, 1, 18, 0)
READY = [DemoBank().registered("NEW-1", ["T701", "T702"], RECEIVED), DemoBank().registered("NEW-2", ["T711"], RECEIVED)]
ALL = [c["id"] for c in COMPLAINTS] + READY

LOCK, BOOK = threading.Lock(), saved()["answers"]
USED = set()


class Recorder(Brain):
    def _live(self, system, text, shape):
        k = key(system, text, shape)
        USED.add(k)
        if k not in BOOK:
            ans = super()._live(system, text, shape)
            with LOCK:
                BOOK.setdefault(k, ans.model_dump())
        return shape.model_validate(BOOK[k])


def play(case, challenger, more=None):
    team, graph, first, cfg = start(DemoBank(), Recorder("live"), case, challenger)
    s = graph.invoke(first, cfg)
    if more:
        account = next(a for a, k in s["codes"].items() if k == more)
        s = graph.invoke(Command(resume={"action": "more", "account": account}), cfg)
    print(case if isinstance(case, str) else case["id"], "challenger", challenger, "more", more, {h["code"]: h["amount"] for h in s["holds"]},
          "removed", len(s["report"]["removed"]), "failures", team.brain.failures, flush=True)
    return list(s["codes"].values())


if __name__ == "__main__":
    with ThreadPoolExecutor(6) as pool:
        codes = list(pool.map(lambda c: play(c, True), ALL))
        jobs = [(c, False, None) for c in ALL] + [(c, True, k) for c, ks in zip(ALL, codes) for k in ks]
        list(pool.map(lambda j: play(*j), jobs))
    answers = {k: BOOK[k] for k in sorted(USED) if k in BOOK}
    SAVED.write_text(json.dumps({"date": date.today().isoformat(), "answers": answers}, ensure_ascii=False, indent=1))
    print(len(answers), "answers saved")
