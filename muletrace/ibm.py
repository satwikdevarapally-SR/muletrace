"""Loads IBM's synthetic HI-Small bank data and its labelled laundering patterns."""
import re
from datetime import datetime
from pathlib import Path

import duckdb

from .money import Tx

DATA = Path(__file__).resolve().parent.parent / "data" / "ibm"
DB = DATA / "tx.duckdb"
SAMPLE = Path(__file__).resolve().parent.parent / "models" / "ibm_sample"      # the small extract made by sample.py
# IBM's main period is 1-10 September 2022. Later rows are mostly laundering (655 of 1,108),
# so keeping them would make any model look better than it is.
LAST_DAY = "2022-09-11"


def build():
    """CSV -> DuckDB. Every amount is also converted to US dollars using the file's own rates."""
    con = duckdb.connect(str(DB))
    names = ["ts", "fb", "fa", "tb", "ta", "recv", "rcur", "paid", "pcur", "mode", "bad"]
    con.execute(f"""create or replace table raw as select row_number() over () as id,
        strptime(ts,'%Y/%m/%d %H:%M') as ts, fb||'-'||fa as src, tb||'-'||ta as dst,
        recv::double as recv, rcur, paid::double as paid, pcur, mode, bad::int as bad
        from read_csv('{DATA / "HI-Small_Trans.csv"}', header=false, skip=1, all_varchar=true, names={names})""")
    con.execute("""create or replace table fx as
        select pcur as cur, median(recv/paid) as usd from raw
        where rcur='US Dollar' and paid>1 and recv>1 group by 1""")
    con.execute("insert into fx select 'US Dollar',1.0 where not exists (select 1 from fx where cur='US Dollar')")
    con.execute(f"""create or replace table tx as select id, ts, src, dst, paid*p.usd as usd,
        paid, pcur as cur, mode, bad from raw join fx p on p.cur=pcur where ts < '{LAST_DAY}' order by id""")
    con.execute("drop table raw; create index s on tx(src); create index d on tx(dst)")
    con.close()


def connect():
    return duckdb.connect(str(DB), read_only=True)


def connect_sample():
    con = duckdb.connect()
    con.execute(f"create table tx as select * from '{SAMPLE}.parquet' order by id")
    return con


def patterns():
    out, cur = [], None
    for line in open(DATA / "HI-Small_Patterns.txt"):
        line = line.strip()
        if line.startswith("BEGIN"):
            cur = (re.sub(r":.*", "", line.split(" - ")[1]), [])
        elif line.startswith("END"):
            out.append(cur)
        elif line:
            p = line.split(",")
            cur[1].append((datetime.strptime(p[0], "%Y/%m/%d %H:%M"), f"{p[1]}-{p[2]}", f"{p[3]}-{p[4]}", float(p[7]), p[8]))
    return out


def tx(r):
    """(id, time, from, to, usd, mode) -> Tx"""
    return Tx(f"T{r[0]}", *r[1:5], None, r[5])


def outgoing(con, account, start, end):
    rows = con.execute("""select id,ts,src,dst,usd,mode from tx where src=? and dst<>src and ts>=? and ts<=?
        order by ts,id""", [account, start, end]).fetchall()
    return [tx(r) for r in rows]


def cases(con, start, end, min_links=2):
    """Each laundering pattern that starts and can be followed inside [start, end] becomes one case.

    Victim payments = pattern payments whose sender had not yet received laundered money.
    Links to find   = the later pattern payments, which the tracer is never told about.
    """
    out = []
    for n, (kind, edges) in enumerate(patterns()):
        edges = sorted(e for e in edges if e[1] != e[2])
        if not edges or edges[0][0] < start:
            continue
        edges = [e for e in edges if e[0] <= end]
        seen, victims, links = set(), [], []
        for e in edges:
            (links if e[1] in seen else victims).append(e)
            seen.add(e[2])
        if len(links) < min_links:
            continue
        def ids(es):
            r = []
            for ts, s, d, paid, cur in es:
                hit = con.execute("""select id,ts,src,dst,usd,mode from tx where src=? and dst=? and ts=? and cur=?
                    and abs(paid-?)<0.006 and bad=1""", [s, d, ts, cur, paid]).fetchone()
                if hit:
                    r.append(tx(hit))
            return r
        v, l = ids(victims), ids(links)
        if v and len(l) >= min_links:
            out.append({"id": f"IBM-{n:03d}", "kind": kind, "victims": v, "links": l, "start": edges[0][0], "end": end})
    return out
