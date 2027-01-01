"""Asks Claude every question the three demo cases can raise, once, and saves the real answers.

The online demo has no AI account behind it, so it replays these answers. Code still checks each one, exactly as in a live run.
Run again only when the questions change:  .venv/bin/python -m muletrace.record
"""
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from langgraph.types import Command

from .agents import start
from .banks import COMPLAINTS, DemoBank
from .brain import MODEL, SAVED, Brain, key, saved

LOCK, BOOK = threading.Lock(), saved()["answers"]
USED = set()


class Recorder(Brain):
    def _login(self, system, text, shape):
        k = key(system, text, shape)
        USED.add(k)
        if k not in BOOK:
            ans = super()._login(system, text, shape)
            with LOCK:
                BOOK.setdefault(k, ans.model_dump())
        return shape.model_validate(BOOK[k])


def play(case, challenger, more=None):
    team, graph, first, cfg = start(DemoBank(), Recorder("login"), case, challenger)
    s = graph.invoke(first, cfg)
    if more:
        account = next(a for a, k in s["codes"].items() if k == more)
        s = graph.invoke(Command(resume={"action": "more", "account": account}), cfg)
    print(case, "challenger", challenger, "more", more, {h["code"]: h["amount"] for h in s["holds"]},
          "removed", len(s["report"]["removed"]), "failures", team.brain.failures, flush=True)
    return list(s["codes"].values())


if __name__ == "__main__":
    with ThreadPoolExecutor(6) as pool:
        codes = list(pool.map(lambda c: play(c["id"], True), COMPLAINTS))
        jobs = [(c["id"], False, None) for c in COMPLAINTS] + [(c["id"], True, k) for c, ks in zip(COMPLAINTS, codes) for k in ks]
        list(pool.map(lambda j: play(*j), jobs))
    answers = {k: BOOK[k] for k in sorted(USED) if k in BOOK}
    SAVED.write_text(json.dumps({"model": MODEL, "date": date.today().isoformat(), "answers": answers}, ensure_ascii=False, indent=1))
    print(len(answers), "answers saved")
