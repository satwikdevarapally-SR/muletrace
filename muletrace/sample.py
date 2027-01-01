"""Cuts a small extract out of IBM's data, so the IBM cases also work without the full 1.2 GB. Run: python -m muletrace.sample

Cases: the first three of each laundering pattern in the test days, whatever their result.
Payments: every payment to or from an account that the agents reach in those cases.
Scores: calculated here by the trained LightGBM model and SHAP, then saved.
"""
import json
import warnings
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from functools import cache

import duckdb

from .agents import start
from .banks import IbmBank, IbmSample
from .brain import Brain
from .ibm import SAMPLE
from .score import score_ibm

EACH = 3
KEEP = ("holds", "codes", "opened", "report", "txs", "log", "scores")
warnings.filterwarnings("ignore", module="shap")


def investigate(bank, cid, defend):
    team, graph, first, cfg = start(bank, Brain("offline"), cid, defend)
    return graph.invoke(first, cfg)


@cache
def whole():
    return IbmBank()                          # opened once in each process


def full(job):
    """One investigation on the full data."""
    s = investigate(whole(), *job)
    return {**{k: s[k] for k in KEEP}, "scores": {a: {"score": x["score"], "why": x["why"]} for a, x in s["scores"].items()}}


def build():
    bank, picks, kinds = IbmBank(), [], {}
    for c in bank.all_cases():
        kinds[c["kind"]] = kinds.get(c["kind"], 0) + 1
        if kinds[c["kind"]] <= EACH:
            picks.append(c)
    jobs = [(c["id"], d) for c in picks for d in (True, False)]
    with ProcessPoolExecutor(4) as ex:
        runs = dict(zip(jobs, ex.map(full, jobs, chunksize=3)))
    accounts = sorted({a for s in runs.values() for a in s["codes"]})
    con = bank.cur()
    con.execute("create or replace temp table wanted as select unnest(?) as acc", [accounts])
    con.execute(f"""copy (select * from tx where src in (select acc from wanted) or dst in (select acc from wanted) order by id)
        to '{SAMPLE}.parquet' (format parquet, compression zstd)""")
    got = score_ibm(bank.cur(), accounts, datetime(2022, 9, 11))
    SAMPLE.with_suffix(".json").write_text(json.dumps({
        "source": "Extract of IBM's synthetic HI-Small data, https://github.com/IBM/AML-Data, shared under CDLA-Sharing-1.0. Amounts converted to US dollars.",
        "cases": [{**{k: c[k] for k in ("id", "kind")}, "start": c["start"].isoformat(), "end": c["end"].isoformat(),
                   "victims": [x.id for x in c["victims"]], "links": [x.id for x in c["links"]]} for c in picks],
        "scores": {a: {"score": s["score"], "why": s["why"]} for a, s in got.items()}}, indent=0))
    small = IbmSample()
    for (cid, d), s in runs.items():         # the extract must give exactly the same investigation as the full data
        t = investigate(small, cid, d)
        assert all(t[k] == s[k] for k in KEEP), (cid, d, [k for k in KEEP if t[k] != s[k]])
    rows = duckdb.sql(f"select count(*) from '{SAMPLE}.parquet'").fetchall()[0][0]
    print(f"{len(picks)} cases, {len(accounts)} accounts, {rows} payments. Same results as the full data in {len(runs)} investigations.")


if __name__ == "__main__":
    build()
