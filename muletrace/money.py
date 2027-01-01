"""The money engine. Plain arithmetic, no AI.

Rule (from the MHA SOP of 2 January 2026, Annexure V):
  1. Money leaving an account is counted as stolen money first.
  2. If several victims' money is mixed, it is divided in proportion.
  3. The holder's own money is never counted as stolen.
"""
from dataclasses import dataclass, field


@dataclass
class Tx:
    id: str
    time: object          # datetime
    src: str
    dst: str              # "CASH:<place>" means cash was withdrawn there
    amount: float         # what the sender paid
    received: float = None  # what the receiver got (differs only if currency changed)
    mode: str = ""

    def __post_init__(self):
        if self.received is None:
            self.received = self.amount


def split_outflow(held, amount):
    """held = {victim: stolen rupees in the account}. Returns (left, moved) per victim."""
    total = sum(held.values())
    if total <= 0:
        return dict(held), {}
    share_moved = min(amount, total) / total
    moved = {v: a * share_moved for v, a in held.items() if a * share_moved > 1e-9}
    left = {v: a - moved.get(v, 0) for v, a in held.items()}
    return left, moved


@dataclass
class Trail:
    held: dict = field(default_factory=dict)      # account -> {victim: stolen money still there}
    links: list = field(default_factory=list)     # every transfer that carried stolen money
    received: dict = field(default_factory=dict)  # account -> stolen money that ever came in
    first_in: dict = field(default_factory=dict)  # account -> time stolen money first arrived
    hops: dict = field(default_factory=dict)      # account -> steps from the victim

    def stolen_in(self, account):
        return sum(self.held.get(account, {}).values())


def follow(transactions, complaints, opened):
    """Replay transactions in time order and carry the stolen money along.

    complaints: {transaction id: victim code}. These transactions are stolen money.
    opened: accounts whose outgoing payments we have looked at. Stolen money that
            reaches an account we have not opened stays there, marked as "not checked yet".
    """
    t = Trail()
    for tx in sorted({x.id: x for x in transactions}.values(), key=lambda x: (x.time, str(x.id))):
        if tx.src == tx.dst:
            continue
        if tx.id in complaints:
            moved = {complaints[tx.id]: tx.amount}
            hop = 1
        else:
            if tx.src not in opened or t.stolen_in(tx.src) <= 0.005:
                continue
            t.held[tx.src], moved = split_outflow(t.held[tx.src], tx.amount)
            hop = t.hops.get(tx.src, 0) + 1
        if not moved:
            continue
        rate = tx.received / tx.amount if tx.amount else 1
        arrived = {v: a * rate for v, a in moved.items()}
        box = t.held.setdefault(tx.dst, {})
        for v, a in arrived.items():
            box[v] = box.get(v, 0) + a
        t.received[tx.dst] = t.received.get(tx.dst, 0) + sum(arrived.values())
        t.first_in.setdefault(tx.dst, tx.time)
        t.hops[tx.dst] = min(t.hops.get(tx.dst, hop), hop)
        t.links.append({"tx": tx, "stolen": sum(moved.values()), "by_victim": moved})
    return t
