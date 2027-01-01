"""Where the agents get facts. Two banks with the same five questions:
outgoing(), history(), profile(), scores(), complaints().

DemoBank: a small made-up Indian bank with names, bills and phones. Every person is fictional.
IbmBank:  IBM's synthetic data, 4.9 million transactions. No profiles, only transactions.
"""
import json
from collections import Counter
from datetime import datetime, timedelta

from . import ibm
from .money import Tx

HOLD_SCORE = 70          # below this, the Scorer does not call an account suspicious
SHOP_PAYERS = 20         # this many different payers looks like a real business
FAR_HOPS, SMALL_USD = 3, 5000   # chosen on the 1-6 September cases only


def t(text):
    return datetime.strptime("2027-01-01 " + text, "%Y-%m-%d %H:%M") if len(text) == 5 else datetime.strptime(text, "%Y-%m-%d %H:%M")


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
    # Case 4: an alert about a circle of accounts
    "50100281": ("Harish Gowda", "Savings", "2014-02-14", 88000, "PH-05", {}),
    "50100282": ("Nisha Paul", "Savings", "2016-09-21", 61000, "PH-06", {}),
    "50100283": ("Imran Sheikh", "Savings", "2019-05-30", 73000, "PH-07", {}),
    "50102011": ("Arjun Pillai", "Savings", "2026-11-30", 1200, "PH-71", {}),
    "50102047": ("Zen Traders", "Current", "2026-12-05", 5000, "PH-72", {}),
    "50102063": ("Kiran Bhatt", "Savings", "2026-12-07", 300, "PH-71", {}),
    # Case 5: a fake investment app
    "50100294": ("Lata Deshmukh", "Savings", "2009-07-08", 412000, "PH-08", {}),
    "50102105": ("Manoj Yadav", "Savings", "2026-11-11", 700, "PH-81", {}),
    "50102118": ("Pooja Saini", "Savings", "2026-12-01", 0, "PH-82", {}),
    "50102126": ("Tarun Gill", "Savings", "2026-12-18", 2500, "PH-83", {}),
    "50090861": ("Surya Travels", "Current", "2018-10-03", 93000, "PH-35", {"business": "Travel agency, GST registered"}),
    "50102139": ("Ajay Rana", "Savings", "2026-12-09", 400, "PH-82", {}),
    # Not reported yet: these can be registered on the screen
    "50100306": ("Sneha Kulkarni", "Savings", "2013-03-19", 156000, "PH-09", {}),
    "50102204": ("Gopal Das", "Savings", "2026-12-02", 600, "PH-91", {}),
    "50102217": ("Ritu Malik", "Savings", "2026-12-10", 1000, "PH-91", {}),
    "50100318": ("Joseph Mathew", "Savings", "2011-11-25", 67000, "PH-10", {}),
    "50100331": ("Divya Rao", "Savings", "2015-08-17", 54000, "PH-11", {}),
}
CUSTOMERS = [f"600000{n:02d}" for n in range(1, 31)]

DOCS = [
    {"id": "DOC-1", "account": "50090415", "tx": "T105", "kind": "bill",
     "text": "Shop bill for one phone, ₹30,000, paid by this exact transfer. Buyer's phone number and ID are on the bill."},
    {"id": "DOC-2", "account": "50090733", "tx": "T301", "kind": "bill",
     "text": "Laptop invoice for ₹45,000 in the complainant's own name, with a signed delivery slip from the same evening."},
    {"id": "DOC-3", "account": "50090861", "tx": "T626", "kind": "bill",
     "text": "Ticket invoice for ₹20,000, paid by this exact transfer. The passenger's name and ID are on the ticket."},
]

TYPES = {"fraud": "Fraud complaint", "alert": "AML alert", "referral": "Referral"}
SOURCES = {"customer": "Customer", "branch": "Branch", "cyber": "Cyber cell", "monitoring": "Monitoring"}
REASONS = {"app_fraud": "Tricked into paying", "unauthorised": "Unauthorised payment", "takeover": "Account takeover",
           "mule": "Suspected mule transfer", "other": "Disputed payment"}

COMPLAINTS = [
    {"id": "CASE-1", "type": "fraud", "source": "customer", "reason": "app_fraud", "title": "One lakh lost to a fake KYC call", "victims": ["T101"], "at": "14:30",
     "story": "A caller said the victim's KYC had expired and got the victim to approve a ₹1,00,000 transfer."},
    {"id": "CASE-2", "type": "fraud", "source": "cyber", "reason": "app_fraud", "title": "Two victims, one account", "victims": ["T201", "T202"], "at": "16:10",
     "story": "Two people paid the same account for a fake part-time job. One lost ₹60,000 and the other ₹30,000."},
    {"id": "CASE-3", "type": "fraud", "source": "branch", "reason": "other", "title": "A buyer says a laptop seller cheated them", "victims": ["T301"], "at": "18:45",
     "story": "The customer reported a ₹45,000 payment to a laptop seller as fraud."},
    {"id": "CASE-4", "type": "alert", "source": "monitoring", "reason": "mule", "title": "Three payments just under ₹50,000", "victims": ["T601", "T602", "T603"], "at": "12:20",
     "story": "Monitoring flagged a new account that received three payments of ₹49,000 in twelve minutes and sent the money on."},
    {"id": "CASE-5", "type": "referral", "source": "cyber", "reason": "app_fraud", "title": "Savings lost to a fake investment app", "victims": ["T621"], "at": "13:15",
     "story": "The cyber cell passed on a complaint. The victim paid ₹2,50,000 into an app that promised double returns."},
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
        # Case 4: three payments just under ₹50,000, and money that comes back to where it started
        ("T601", "10:02", "50100281", "50102011", 49000, "UPI"),
        ("T602", "10:07", "50100282", "50102011", 49000, "UPI"),
        ("T603", "10:14", "50100283", "50102011", 49000, "UPI"),
        ("T604", "10:31", "50102011", "50102047", 140000, "IMPS"),
        ("T605", "10:52", "50102047", "50102063", 90000, "IMPS"),
        ("T606", "11:15", "50102063", "50102011", 50000, "IMPS"),
        # Case 5: a fake investment app, with one honest travel agency on the way
        ("T621", "11:20", "50100294", "50102105", 250000, "RTGS"),
        ("T622", "11:26", "50102105", "50102118", 110000, "IMPS"),
        ("T623", "11:29", "50102105", "50102126", 80000, "IMPS"),
        ("T624", "11:48", "50102118", "50102139", 95000, "IMPS"),
        ("T625", "12:05", "50102105", "CASH:ATM-SEC-0092", 40000, "ATM"),
        ("T626", "12:12", "50102105", "50090861", 20000, "UPI"),
        ("T096", "2026-12-14 11:00", "60000027", "50090861", 2400, "UPI"),
        ("T097", "2026-12-22 16:30", "60000028", "50090861", 3100, "UPI"),
        # Not reported yet: a stolen phone, and an honest payment to a friend
        ("T701", "09:05", "50100306", "50102204", 75000, "UPI"),
        ("T702", "09:07", "50100306", "50102204", 45000, "UPI"),
        ("T703", "09:16", "50102204", "50102217", 100000, "IMPS"),
        ("T704", "09:40", "50102217", "CASH:ATM-HYD-0233", 20000, "ATM"),
        ("T711", "08:30", "50100318", "50100331", 18000, "UPI"),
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

    def complaints(self):
        out = []
        for c in COMPLAINTS:
            txs = [self.by_id[i] for i in c["victims"]]
            out.append({**c, "bank": "demo", "count": len(txs), "loss": sum(x.amount for x in txs), "first": min(x.time for x in txs), "now": t(c["at"])})
        return out

    def registered(self, cid, tx_ids, received, reason="other"):
        """A complaint registered on the screen. The bank keeps no copy: the case travels in the run's address."""
        if any(i not in self.by_id for i in tx_ids):
            raise ValueError("That payment is not in the demo bank.")
        txs = [self.by_id[i] for i in tx_ids]
        if max(x.time for x in txs) > received:
            raise ValueError("The complaint cannot be received before the payment was made.")
        return {"id": cid, "bank": "demo", "title": REASONS[reason], "story": "Registered on the screen.", "victims": list(tx_ids), "count": len(tx_ids),
                "loss": sum(x.amount for x in txs), "first": min(x.time for x in txs), "now": received, "victim_txs": txs}

    def case(self, cid):
        if isinstance(cid, dict):
            return cid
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
        return {"id": c["id"], "bank": "ibm", "type": "alert", "source": "monitoring", "reason": "mule", "count": len(c["victims"]), "title": f"{len(c['victims'])} reported payment{'s' if len(c['victims']) > 1 else ''}, route unknown",
                "story": "A case from IBM's labelled data. The agents are not told which accounts are laundering.",
                "loss": sum(x.amount for x in c["victims"]), "first": c["start"], "now": c["end"],
                "victims": [x.id for x in c["victims"]], "victim_txs": c["victims"]}

    def complaints(self):
        return [{k: v for k, v in self._view(c).items() if k != "victim_txs"} for c in self.all_cases()]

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
        ids = self.cur().execute("select id from tx where dst=? and src<>dst and ts<? order by ts desc, id desc limit 3", [account, before]).fetchall()
        return {"payers": payers, "payees": payees, "payments_in": n, "quick_pass": [], "sample": [f"T{i[0]}" for i in ids], "payer_counts": {}}

    def scores(self, accounts, trail, now):
        from .score import score_ibm
        got = score_ibm(self.cur(), accounts, datetime(2022, 9, 11))
        return {a: got.get(a, {"score": 0, "why": []}) for a in accounts}


class IbmSample(IbmBank):
    """The same bank, but from the small extract that comes with the code. The scores were calculated earlier by the same model."""

    def __init__(self):
        self.con = ibm.connect_sample()
        d = json.loads(ibm.SAMPLE.with_suffix(".json").read_text())
        self.saved = d["scores"]
        get = lambda i: ibm.tx(self.con.execute("select id,ts,src,dst,usd,mode from tx where id=?", [int(i[1:])]).fetchone())
        self._cases = [{"id": c["id"], "kind": c["kind"], "start": datetime.fromisoformat(c["start"]), "end": datetime.fromisoformat(c["end"]),
                        "victims": [get(i) for i in c["victims"]], "links": [get(i) for i in c["links"]]} for c in d["cases"]]

    def scores(self, accounts, trail, now):
        return {a: self.saved.get(a, {"score": 0, "why": []}) for a in accounts}
