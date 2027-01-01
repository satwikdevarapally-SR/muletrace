"""Where the agents get facts. Two banks with the same five questions:
outgoing(), history(), profile(), scores(), complaints().

DemoBank: a small made-up Indian bank with names, bills and phones. Every person is fictional.
IbmBank:  IBM's synthetic data, 4.9 million transactions. No profiles, only transactions.
"""
from collections import Counter
from datetime import datetime, timedelta

from . import ibm
from .money import Tx

HOLD_SCORE = 70          # below this, the Scorer does not call an account suspicious
SHOP_PAYERS = 20         # this many different payers looks like a real business
FAR_HOPS, SMALL_USD = 3, 5000   # chosen on the 1-6 September cases only


def t(text):
    return datetime.strptime("2027-01-02 " + text, "%Y-%m-%d %H:%M") if len(text) == 5 else datetime.strptime(text, "%Y-%m-%d %H:%M")


PEOPLE = {
    # number: (name, type, opened, opening balance, phone code, extra)
    "50100211": ("Anil Verma", "Savings", "2015-04-11", 182000, "PH-01", {}),
    "50100877": ("Rohit Salve", "Savings", "2026-12-04", 400, "PH-77", {}),
    "50101342": ("Deepak Nair", "Savings", "2026-11-19", 900, "PH-42", {}),
    "50090415": ("Sai Mobiles", "Current", "2020-12-10", 64000, "PH-15", {"business": "Mobile phone shop, GST registered"}),
    "50101590": ("Karan Joshi", "Savings", "2026-10-28", 0, "PH-42", {}),
    "50100233": ("Meera Iyer", "Savings", "2012-08-02", 95000, "PH-02", {}),
    "50100245": ("Faisal Khan", "Savings", "2017-01-20", 51000, "PH-03", {}),
    "50101601": ("Nitin Rawat", "Savings", "2026-12-15", 10000, "PH-61", {}),
    "50101644": ("Vikas Thakur", "Savings", "2026-12-16", 0, "PH-61", {}),
    "50080120": ("Lakshmi Hostel", "Current", "2016-06-01", 210000, "PH-20", {"business": "Student hostel"}),
    "50100267": ("Priya Menon", "Savings", "2018-03-09", 76000, "PH-04", {}),
    "50090733": ("Blue Byte Computers", "Current", "2022-05-17", 120000, "PH-33", {"business": "Laptop seller, GST registered"}),
    "50070055": ("Metro IT Distributors", "Current", "2011-02-14", 900000, "PH-55", {"business": "Computer wholesaler"}),
    "40000001": ("Zenith Foods (employer)", "Current", "2009-01-01", 5000000, "PH-90", {}),
}
CUSTOMERS = [f"600000{n:02d}" for n in range(1, 31)]

DOCS = [
    {"id": "DOC-1", "account": "50090415", "tx": "T105", "kind": "bill",
     "text": "Shop bill for one phone, ₹30,000, paid by this exact transfer. Buyer's phone number and ID are on the bill."},
    {"id": "DOC-2", "account": "50090733", "tx": "T301", "kind": "bill",
     "text": "Laptop invoice for ₹45,000 in the complainant's own name, with a signed delivery slip from the same evening."},
]

COMPLAINTS = [
    {"id": "CASE-1", "title": "One lakh lost to a fake KYC call", "victims": ["T101"], "at": "14:30",
     "story": "A caller said the victim's KYC had expired and got the victim to approve a ₹1,00,000 transfer."},
    {"id": "CASE-2", "title": "Two victims, one account", "victims": ["T201", "T202"], "at": "16:10",
     "story": "Two people paid the same account for a fake part-time job. One lost ₹60,000 and the other ₹30,000."},
    {"id": "CASE-3", "title": "A buyer says a laptop seller cheated them", "victims": ["T301"], "at": "18:45",
     "story": "The customer reported a ₹45,000 payment to a laptop seller as fraud."},
]


def _ledger():
    rows = [
        # Case 1: the case in our abstract
        ("T101", "13:02", "50100211", "50100877", 100000, "IMPS"),
        ("T103", "13:04", "50100877", "50101342", 70000, "IMPS"),
        ("T105", "13:06", "50100877", "50090415", 30000, "UPI"),
        ("T107", "13:21", "50101342", "50101590", 60000, "IMPS"),
        ("T109", "13:40", "50101342", "CASH:ATM-HYD-0417", 10000, "ATM"),
        # Account D's own past: a salary of ₹22,000 and two quick pass-throughs
        ("T091", "2026-12-31 10:00", "40000001", "50101590", 22000, "Salary"),
        ("T092", "2026-12-12 15:10", "60000029", "50101590", 15000, "UPI"),
        ("T093", "2026-12-12 15:16", "50101590", "50101342", 15000, "UPI"),
        ("T094", "2026-12-20 19:30", "60000030", "50101590", 18000, "UPI"),
        ("T095", "2026-12-20 19:38", "50101590", "50101342", 18000, "UPI"),
        # Case 2: two victims' money mixed in one account
        ("T201", "15:05", "50100233", "50101601", 60000, "UPI"),
        ("T202", "15:12", "50100245", "50101601", 30000, "UPI"),
        ("T203", "15:31", "50101601", "50101644", 30000, "IMPS"),
        ("T204", "15:50", "50101644", "50080120", 12000, "UPI"),
        # Case 3: a genuine sale
        ("T301", "17:20", "50100267", "50090733", 45000, "UPI"),
        ("T302", "17:45", "50090733", "50070055", 40000, "NEFT"),
    ]
    out = [Tx(i, t(w), s, d, float(a), None, m) for i, w, s, d, a, m in rows]
    n = 400
    # Ordinary past customers of the three businesses, so that they have a real history.
    for k, c in enumerate(CUSTOMERS[:28]):
        for shop, base in (("50090415", 1500), ("50080120", 11000), ("50090733", 6000), ("50070055", 30000)):
            n += 1
            out.append(Tx(f"T{n}", datetime(2026, 12, 1, 10) + timedelta(hours=k * 23), c, shop, float(base + 70 * (k % 9)), None, "UPI"))
    for m in range(1, 7):   # the laptop seller pays its wholesaler regularly
        n += 1
        out.append(Tx(f"T{n}", datetime(2026, 12, 4 * m, 12), "50090733", "50070055", 38000.0 + 500 * m, None, "NEFT"))
    return sorted(out, key=lambda x: (x.time, x.id))


class DemoBank:
    name, currency = "Demo bank", "₹"

    def __init__(self):
        self.ledger = _ledger()
        self.by_id = {x.id: x for x in self.ledger}
        self.added = []

    def add_complaint(self, tx_ids, story):
        """A new complaint about any payment in the ledger. Used when a judge wants to pick one."""
        txs = [self.by_id[i] for i in tx_ids]
        now = max(max(x.time for x in txs) + timedelta(hours=2), t("18:45"))
        c = {"id": f"NEW-{len(self.added) + 1}", "title": "New complaint", "victims": list(tx_ids), "at": now.strftime("%Y-%m-%d %H:%M"), "story": story}
        self.added.append(c)
        return c["id"]

    def complaints(self):
        out = []
        for c in COMPLAINTS + self.added:
            txs = [self.by_id[i] for i in c["victims"]]
            out.append({**c, "bank": "demo", "loss": sum(x.amount for x in txs), "first": min(x.time for x in txs), "now": t(c["at"])})
        return out

    def case(self, cid):
        c = next(c for c in self.complaints() if c["id"] == cid)
        return {**c, "victim_txs": [self.by_id[i] for i in c["victims"]]}

    def outgoing(self, account, start, end):
        return [x for x in self.ledger if x.src == account and start <= x.time <= end]

    def balance(self, account, at):
        b = PEOPLE[account][3] if account in PEOPLE else 80000
        for x in self.ledger:
            if x.time <= at:
                b += (x.received if x.dst == account else 0) - (x.amount if x.src == account else 0)
        return b

    def profile(self, account):
        if account not in PEOPLE:
            return None
        name, kind, opened, _, phone, extra = PEOPLE[account]
        return {"name": name, "type": kind, "opened": opened, "phone": phone, **extra,
                "documents": [d for d in DOCS if d["account"] == account]}

    def history(self, account, before):
        """What the account did before stolen money reached it."""
        ins = [x for x in self.ledger if x.dst == account and x.time < before]
        outs = [x for x in self.ledger if x.src == account and x.time < before]
        quick = [(i.id, o.id) for i in ins for o in outs
                 if timedelta(0) <= o.time - i.time <= timedelta(minutes=60) and o.amount >= 0.8 * i.received]
        return {"payers": len({x.src for x in ins}), "payees": len({x.dst for x in outs}), "payments_in": len(ins),
                "quick_pass": quick, "sample": [x.id for x in ins[-3:]],
                "payer_counts": dict(Counter(x.src for x in ins))}

    def scores(self, accounts, trail, now):
        out = {}
        quick = {}
        for a in accounts:
            got = trail.received.get(a, 0)
            fast = sum(l["stolen"] for l in trail.links if l["tx"].src == a and l["tx"].time - trail.first_in[a] <= timedelta(minutes=60))
            quick[a] = got > 0 and fast >= 0.3 * got
        phones = Counter(PEOPLE[a][4] for a in accounts if a in PEOPLE)
        for a in accounts:
            pts, why = 0, []
            def add(p, w):
                nonlocal pts
                pts += p
                why.append(f"{w} (+{p})")
            if quick[a]:
                add(40, "sent on at least 30% of the stolen money within an hour")
            if any(quick.get(l["tx"].src) for l in trail.links if l["tx"].dst == a):
                add(40, "was paid directly by an account that did that")
            person = PEOPLE.get(a)
            if person and (now - datetime.strptime(person[2], "%Y-%m-%d")).days < 90:
                add(20, "account is less than 90 days old")
            if person and phones[person[4]] > 1:
                add(25, "shares a phone with another account in this trail")
            past = [x.received for x in self.ledger if x.dst == a and x.time < trail.first_in[a]]
            big = max((l["tx"].received for l in trail.links if l["tx"].dst == a), default=0)
            if not past or big >= 5 * (sum(past) / len(past)):
                add(30, "this payment is far larger than what it normally receives")
            out[a] = {"score": min(pts, 100), "why": why}
        return out


class IbmBank:
    name, currency = "IBM test data", "$"
    PICKS = None

    def __init__(self):
        self.con = ibm.connect()
        self._cases = None

    def cur(self):
        return self.con.cursor()      # one cursor per call keeps threads apart

    def all_cases(self):
        if self._cases is None:
            self._cases = ibm.cases(self.con, datetime(2022, 9, 7), datetime(2022, 9, 10, 23, 59))
        return self._cases

    def _view(self, c):
        return {"id": c["id"], "bank": "ibm", "title": f"{len(c['victims'])} reported payment{'s' if len(c['victims']) > 1 else ''}, route unknown",
                "story": "A case from IBM's labelled data. The agents are not told which accounts are laundering.",
                "loss": sum(x.amount for x in c["victims"]), "first": c["start"], "now": c["end"],
                "victims": [x.id for x in c["victims"]], "victim_txs": c["victims"]}

    def complaints(self):
        picks, kinds = [], set()
        for c in self.all_cases():          # the first case of each pattern type
            if c["kind"] not in kinds:
                kinds.add(c["kind"])
                picks.append({k: v for k, v in self._view(c).items() if k != "victim_txs"})
        return picks

    def case(self, cid):
        return self._view(next(c for c in self.all_cases() if c["id"] == cid))

    def answer(self, cid):
        """The true labels. Only the test page and the 'show the real answer' button use this."""
        c = next(c for c in self.all_cases() if c["id"] == cid)
        return {"kind": c["kind"], "links": [x.id for x in c["links"]]}

    def guilty(self, account):
        return bool(self.cur().execute("select coalesce(max(bad),0) from tx where src=? or dst=?", [account, account]).fetchone()[0])

    def outgoing(self, account, start, end):
        return ibm.outgoing(self.cur(), account, start, end)

    def balance(self, account, at):
        return None                          # IBM does not publish balances

    def profile(self, account):
        return None

    def history(self, account, before):
        payers, n = self.cur().execute("select count(distinct src), count(*) from tx where dst=? and src<>dst and ts<?", [account, before]).fetchone()
        payees = self.cur().execute("select count(distinct dst) from tx where src=? and src<>dst and ts<?", [account, before]).fetchone()[0]
        ids = self.cur().execute("select id from tx where dst=? and src<>dst and ts<? order by ts desc limit 3", [account, before]).fetchall()
        return {"payers": payers, "payees": payees, "payments_in": n, "quick_pass": [], "sample": [f"T{i[0]}" for i in ids], "payer_counts": {}}

    def scores(self, accounts, trail, now):
        from .score import score_ibm
        got = score_ibm(self.cur(), accounts, datetime(2022, 9, 11))
        return {a: got.get(a, {"score": 0, "why": []}) for a in accounts}
