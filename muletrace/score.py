"""Scorer: how suspicious is each account?

IBM data  -> LightGBM model, explained with SHAP.
Demo bank -> simple point rules (the model learned IBM's payment types, not UPI, so using it there would be dishonest).
"""
import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from . import ibm

MODELS = Path(__file__).resolve().parent.parent / "models"
WINDOW_DAYS = 4
TRAIN_ENDS = [datetime(2022, 9, d) for d in (5, 6, 7)]   # windows 1-4, 2-5, 3-6 September
TEST_END = datetime(2022, 9, 11)                         # window 7-10 September

MEANING = {
    "n_in": "number of payments received", "n_out": "number of payments sent",
    "payers": "number of different payers", "payees": "number of different payees",
    "in_usd": "total received", "out_usd": "total sent", "avg_in": "average payment received",
    "avg_out": "average payment sent", "max_in": "largest payment received", "max_out": "largest payment sent",
    "pass_ratio": "share of received money that was sent on", "ach_in": "share received by bank transfer (ACH)",
    "ach_out": "share sent by bank transfer (ACH)", "cheque_out": "share sent by cheque",
    "card_out": "share sent by credit card", "cash_out": "share sent in cash",
    "other_bank_in": "share received from other banks", "other_bank_out": "share sent to other banks",
    "span_h": "hours between first and last payment", "currencies": "number of currencies used",
    "self_n": "payments to itself", "repeat_payee": "payments per payee", "repeat_payer": "payments per payer",
}
FEATURES = list(MEANING)


def features(con, end, accounts=None):
    """One row per account from the 4 days before `end`. Never reads the laundering label as a feature."""
    a, b = end - timedelta(days=WINDOW_DAYS), end
    pick = ""
    if accounts is not None:
        con.execute("create or replace temp table wanted as select unnest(?) as acc", [list(accounts)])
        pick = "join wanted on acc="
    return con.execute(f"""
      with w as (select * from tx where ts>=? and ts<?),
      o as (select src acc, count(*) n_out, count(distinct dst) payees, sum(usd) out_usd, avg(usd) avg_out, max(usd) max_out,
              avg((mode='ACH')::int) ach_out, avg((mode='Cheque')::int) cheque_out, avg((mode='Credit Card')::int) card_out,
              avg((mode='Cash')::int) cash_out, avg((split_part(src,'-',1)<>split_part(dst,'-',1))::int) other_bank_out,
              min(ts) a1, max(ts) b1, count(distinct cur) cur1, max(bad) bad1
            from w {pick + 'src' if pick else ''} where src<>dst group by 1),
      i as (select dst acc, count(*) n_in, count(distinct src) payers, sum(usd) in_usd, avg(usd) avg_in, max(usd) max_in,
              avg((mode='ACH')::int) ach_in, avg((split_part(src,'-',1)<>split_part(dst,'-',1))::int) other_bank_in,
              min(ts) a2, max(ts) b2, count(distinct cur) cur2, max(bad) bad2
            from w {pick + 'dst' if pick else ''} where src<>dst group by 1),
      s as (select src acc, count(*) self_n from w {pick + 'src' if pick else ''} where src=dst group by 1)
      select coalesce(o.acc,i.acc) account, coalesce(n_in,0) n_in, coalesce(n_out,0) n_out, coalesce(payers,0) payers,
        coalesce(payees,0) payees, coalesce(in_usd,0) in_usd, coalesce(out_usd,0) out_usd, avg_in, avg_out, max_in, max_out,
        least(coalesce(out_usd,0)/nullif(in_usd,0),100) pass_ratio, ach_in, ach_out, cheque_out, card_out, cash_out,
        other_bank_in, other_bank_out,
        date_diff('minute', least(coalesce(a1,a2),coalesce(a2,a1)), greatest(coalesce(b1,b2),coalesce(b2,b1)))/60.0 span_h,
        greatest(coalesce(cur1,0),coalesce(cur2,0)) currencies, coalesce(self_n,0) self_n,
        n_out*1.0/nullif(payees,0) repeat_payee, n_in*1.0/nullif(payers,0) repeat_payer,
        greatest(coalesce(bad1,0),coalesce(bad2,0)) bad
      from o full join i on o.acc=i.acc left join s on s.acc=coalesce(o.acc,i.acc) order by 1""", [a, b]).df()


def rule_points(f):
    """A simple hand-written baseline: the kind of red flags an analyst would list."""
    r = f["pass_ratio"].fillna(0)
    return ((f.n_in > 0) & (f.n_out > 0) & r.between(0.8, 1.2)).astype(int) * 2 + (f.payers >= 4).astype(int) \
        + (f.payees >= 4).astype(int) + (f.max_in.fillna(0) > 10000).astype(int) \
        + ((f.ach_in.fillna(0) > 0.5) | (f.ach_out.fillna(0) > 0.5)).astype(int) * 2


def train():
    import lightgbm as lgb
    import pandas as pd
    from sklearn.metrics import average_precision_score
    con = ibm.connect()
    tr = pd.concat([features(con, e) for e in TRAIN_ENDS])
    te = features(con, TEST_END)
    # Validation = 20% of the accounts, kept fully out of training, used only to decide when to stop.
    part = pd.util.hash_pandas_object(tr.account, index=False) % 5
    fit, val = tr[part != 0], tr[part == 0]
    m = lgb.LGBMClassifier(n_estimators=1500, learning_rate=0.03, num_leaves=31, min_child_samples=80, subsample=0.8,
                           subsample_freq=1, colsample_bytree=0.7, reg_lambda=5, random_state=7, verbose=-1)
    m.fit(fit[FEATURES], fit.bad, eval_set=[(val[FEATURES], val.bad)], eval_metric="average_precision",
          callbacks=[lgb.early_stopping(80, first_metric_only=False, verbose=False)])
    p = m.predict_proba(te[FEATURES])[:, 1]
    MODELS.mkdir(exist_ok=True)
    m.booster_.save_model(str(MODELS / "scorer.txt"))
    # A raw probability is tiny because laundering is rare, so we show a rank: 99 = riskier than 99% of accounts.
    grid = np.quantile(m.predict_proba(val[FEATURES])[:, 1], np.linspace(0, 1, 10001))
    np.save(MODELS / "rank.npy", grid)
    top = np.argsort(-p)[:500]
    res = {"train_accounts": int(len(fit)), "test_accounts": int(len(te)), "test_bad_accounts": int(te.bad.sum()),
           "base_rate": float(te.bad.mean()), "pr_auc_model": float(average_precision_score(te.bad, p)),
           "pr_auc_rules": float(average_precision_score(te.bad, rule_points(te))),
           "bad_in_top_500": int(te.bad.values[top].sum()), "trees": int(m.best_iteration_ or 0),
           "top_features": [[n, round(float(g / sum(m.booster_.feature_importance("gain"))), 4)] for g, n in
                            sorted(zip(m.booster_.feature_importance("gain"), m.booster_.feature_name()), reverse=True)[:6]]}
    (MODELS / "scorer.json").write_text(json.dumps(res, indent=1))
    return res


_cache = {}


def score_ibm(con, accounts, end):
    """{account: {"score": 0-100, "why": [...]}} using the trained model and SHAP."""
    import lightgbm as lgb
    import shap
    if "m" not in _cache:
        _cache["m"] = lgb.Booster(model_file=str(MODELS / "scorer.txt"))
        _cache["rank"] = np.load(MODELS / "rank.npy")
        _cache["shap"] = shap.TreeExplainer(_cache["m"])
    f = features(con, end, accounts)
    if f.empty:
        return {}
    p = _cache["m"].predict(f[FEATURES])
    rank = np.searchsorted(_cache["rank"], p, side="right") / len(_cache["rank"]) * 100
    sv = _cache["shap"].shap_values(f[FEATURES])
    sv = sv[1] if isinstance(sv, list) else sv
    out = {}
    for k, acc in enumerate(f.account):
        order = np.argsort(-sv[k])[:3]
        why = [f"{MEANING[FEATURES[j]]}: {f.iloc[k][FEATURES[j]]:,.2f}".replace(".00", "") for j in order if sv[k][j] > 0]
        out[acc] = {"score": round(float(rank[k]), 1), "why": why, "facts": {c: float(f.iloc[k][c] or 0) for c in
                    ("n_in", "n_out", "payers", "payees", "in_usd", "out_usd")}}
    return out
