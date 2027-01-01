# MuleTrace
A team of AI agents that turns one bank fraud complaint into an evidence report: where the money went, how much is left, who may be innocent, and the smallest fair hold. A person makes every decision.

Built for a hackathon by team Lanterns. It uses synthetic data only. It is not a bank product.

**Online demo:** https://muletrace-dun.vercel.app (demo bank with saved AI answers, and test results)

## Run it
Python 3.12 or newer. On a Mac, LightGBM also needs `brew install libomp`.

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    bash run.sh

Open http://localhost:8041. The demo bank works straight away.

13 IBM cases work straight away from a small extract (`models/ibm_sample.*`). They are the first three of each laundering pattern in the test days, and give the same results as the full data. To train, measure, or run live AI on IBM cases, you need the full data: put `HI-Small_Trans.csv` and `HI-Small_Patterns.txt` from [IBM's Kaggle dataset](https://www.kaggle.com/datasets/ealtman2019/ibm-transactions-for-anti-money-laundering-aml) in `data/ibm/`, then run:

    .venv/bin/python -c "from muletrace import ibm; ibm.build()"

Retrain the model: `.venv/bin/python -c "from muletrace import score; print(score.train())"`
Measure everything: `.venv/bin/python -m muletrace.evaluate`
Tests: `.venv/bin/pytest`

## The screen
- **Agents**: the first page. What each agent does, what it may not do and what runs behind it. "Watch them work" runs a demo case.
- **Cases**: cards for solved cases, money secured and decisions waiting, and the list of cases with search, filters and sorting.
- **Register complaint**: a form for a new case. Pick the disputed payments, check the summary, and let the agents investigate it.
- **Investigation**: the team board shows which agent is working and the model behind it. The decision panel sits under the team and opens when the agents finish. Click an agent, account or payment to see its details. The left and right arrow keys move between steps, and the space bar plays or pauses. The decision is made here.
- **Reports**: one report for each case, with PDF, CSV and JSON.
- **Audit trail**: who did what, when, and the hold before and after.
- **Guidelines** and **Models**.

The button at the top right switches between light and dark.

Registered cases, decisions and the audit trail are kept in the browser. The server stores none of them. There is no password: the name at the top right is only used in the audit trail.

## How the agents think
- **Saved AI** (the default): real answers from a large language model, saved in `models/saved_answers.json` and replayed only for exactly the same question. Save them again with `.venv/bin/python -m muletrace.record`.
- **Rules only**: no AI. Each agent follows its written rule.
- **Live AI**: asks a language model now. Code checks the answer in every mode.

Live AI appears on the screen when there is an executable script called `llm.local.sh` in this folder. It connects MuleTrace to the language model of your choice: it gets the instructions as the first argument, a JSON schema as the second and the question on standard input, and prints the answer as JSON. Git ignores the file, so never put a key anywhere else.

## Files
| File | Job |
| --- | --- |
| `muletrace/money.py` | The money rule: how much stolen money is in each account |
| `muletrace/agents.py` | Supervisor, five agents, claim checker, human decision |
| `muletrace/brain.py` | Asks the language model, replays its saved answers, or leaves the agent to its rule |
| `muletrace/record.py` | Saves the language model's answers for the demo cases |
| `muletrace/score.py` | LightGBM model and SHAP reasons |
| `muletrace/banks.py` | Demo bank and IBM bank |
| `muletrace/ibm.py` | Loads IBM's data and labelled patterns |
| `muletrace/sample.py` | Cuts the small extract of 13 IBM cases and checks it against the full data |
| `muletrace/evaluate.py` | Measures the results |
| `muletrace/api.py` | Backend |
| `web/app.js` | The investigation screen |
| `web/desk.js` | Cases, complaint form, reports, audit trail, guidelines |

## Deploy
`Dockerfile.vercel` runs the backend and the screen in one container on Vercel. Deploy with `npx vercel@latest deploy --prod`. The online copy has no live AI. An open case is described fully by its address, so any copy of the server can show it again.

## Limits
- All data is synthetic. Results on real accounts are unknown.
- The model is used only on IBM data. The demo bank uses simple point rules, because IBM's data has no UPI payments.
- The claim checker proves that evidence exists and that amounts came from code. It cannot prove that every sentence is a fair reading, so a person must still read the report.
- A real bank sees only its own accounts. Tracing across banks would need the national system, CFCFRMS.

## Data licence
`models/ibm_sample.parquet` and `models/ibm_sample.json` are an extract of [IBM's synthetic AML data](https://github.com/IBM/AML-Data) (HI-Small), which IBM shares under the [Community Data License Agreement, Sharing, Version 1.0](https://cdla.dev/sharing-1-0/). The extract is shared under the same licence. We changed it: only some payments are kept, and amounts are converted to US dollars.
