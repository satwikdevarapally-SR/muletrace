"""Measures MuleTrace on every test case from 7-10 September 2022. Run: python -m muletrace.evaluate

The agents run in offline mode here, so the numbers are free to repeat and always the same.
The real labels are read only after an investigation has finished.
"""
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "models" / "results.json"


def one(part):
    from .agents import start
    from .banks import IbmBank
    from .brain import Brain
    bank, rows = IbmBank(), []
    for c in bank.all_cases()[part[0]::part[1]]:
        row = {"case": c["id"], "kind": c["kind"]}
        for arm, defend in (("with", True), ("without", False)):
            t = time.time()
            team, g, first, cfg = start(bank, Brain("offline"), c["id"], defend)
            s = g.invoke(first, cfg)
            tr, secs = team.trail(s), time.time() - t
            row[arm] = [(h["account"], h["amount"]) for h in s["holds"]]
            if defend:
                found = {l["tx"].id for l in tr.links}
                row.update(seconds=secs, links=len(c["links"]), found=sum(x.id in found for x in c["links"]), opened=len(s["opened"]), loops=s["loops"],
                           all_accounts=[(a, round(tr.stolen_in(a), 2)) for a in tr.held if tr.stolen_in(a) > 0.5],
                           over=sum(h["amount"] > tr.stolen_in(h["account"]) + 0.01 for h in s["holds"]),
                           claims=len(s["report"]["claims"]), removed=len(s["report"]["removed"]))
        row["guilty"] = {a: bank.guilty(a) for a, _ in row["all_accounts"]}
        rows.append(row)
    return rows


def summary(rows):
    def arm(key):
        h = [(r["guilty"].get(a, False), x) for r in rows for a, x in r[key]]
        return {"innocent_held": sum(not g for g, _ in h), "guilty_held": sum(g for g, _ in h),
                "innocent_usd": round(sum(x for g, x in h if not g)), "guilty_usd": round(sum(x for g, x in h if g))}
    return {"cases": len(rows), "links": sum(r["links"] for r in rows), "links_found": sum(r["found"] for r in rows),
            "link_recall": sum(r["found"] for r in rows) / sum(r["links"] for r in rows),
            "hold_everyone": arm("all_accounts"), "without_challenger": arm("without"), "with_challenger": arm("with"),
            "holds_above_traced": sum(r["over"] for r in rows), "median_seconds": sorted(r["seconds"] for r in rows)[len(rows) // 2],
            "max_seconds": max(r["seconds"] for r in rows), "sent_back": sum(r["loops"] > 0 for r in rows),
            "claims": sum(r["claims"] for r in rows), "claims_removed": sum(r["removed"] for r in rows)}


if __name__ == "__main__":
    n = 4
    with ProcessPoolExecutor(n) as ex:
        rows = sorted((r for part in ex.map(one, [(i, n) for i in range(n)]) for r in part), key=lambda r: r["case"])
    s = summary(rows)
    OUT.write_text(json.dumps({"summary": s, "cases": [{k: v for k, v in r.items() if k not in ("guilty", "all_accounts")} for r in rows]}, indent=1))
    print(json.dumps(s, indent=1))
