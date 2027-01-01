# MuleTrace
A team of AI agents that turns one bank fraud complaint into an evidence report: where the money went, how much is left, who may be innocent, and the smallest fair hold. A person makes every decision.

Built for a hackathon by team Lanterns. It uses synthetic data only. It is not a bank product.

**Online demo:** https://muletrace-dun.vercel.app (demo bank with saved Claude answers, and test results)

## Run it
Python 3.12 or newer. On a Mac, LightGBM also needs `brew install libomp`.

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    bash run.sh

Open http://localhost:8041. The demo bank works straight away.

For the IBM cases, put `HI-Small_Trans.csv` and `HI-Small_Patterns.txt` from [IBM's Kaggle dataset](https://www.kaggle.com/datasets/ealtman2019/ibm-transactions-for-anti-money-laundering-aml) in `data/ibm/`, then run:

    .venv/bin/python -c "from muletrace import ibm; ibm.build()"

Retrain the model: `.venv/bin/python -c "from muletrace import score; print(score.train())"`
Measure everything: `.venv/bin/python -m muletrace.evaluate`
Tests: `.venv/bin/pytest`

## The screen
Choose a complaint and press Investigate. The team board shows which agent is working and the model behind it. Click an agent, account or payment to inspect it. Use the left and right arrow keys to move between steps, and the space bar to play or pause.

## How the agents think
- **Recorded** (the default): real answers from Claude Opus 5.6, saved in `models/claude_answers.json` and replayed only for exactly the same question. Save them again with `.venv/bin/python -m muletrace.record`.
- **Rules**: no AI. Each agent follows its written rule.
- **Live Claude**: asks Claude now. Code checks the answer in every mode.

To use live Claude:
- `ant auth login   # or set ANTHROPIC_API_KEY`, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart, then start with `MULETRACE_BRAIN=api bash run.sh`
- or, on a computer already signed in to Claude Code, `MULETRACE_BRAIN=login bash run.sh` (the default)

## Files
| File | Job |
| --- | --- |
| `muletrace/money.py` | The money rule: how much stolen money is in each account |
| `muletrace/agents.py` | Supervisor, five agents, claim checker, human decision |
| `muletrace/brain.py` | Asks Claude, replays its saved answers, or leaves the agent to its rule |
| `muletrace/record.py` | Saves Claude's answers for the demo cases |
| `muletrace/score.py` | LightGBM model and SHAP reasons |
| `muletrace/banks.py` | Demo bank and IBM bank |
| `muletrace/ibm.py` | Loads IBM's data and labelled patterns |
| `muletrace/evaluate.py` | Measures the results |
| `muletrace/api.py` | Backend |
| `web/` | The screen: plain HTML, CSS and JavaScript |

## Deploy
`Dockerfile.vercel` runs the backend and the screen in one container on Vercel. Deploy with `npx vercel@latest deploy --prod`. The online copy has no IBM data and no live Claude. An open case is described fully by its address, so any copy of the server can show it again.

## Limits
- All data is synthetic. Results on real accounts are unknown.
- The model is used only on IBM data. The demo bank uses simple point rules, because IBM's data has no UPI payments.
- The claim checker proves that evidence exists and that amounts came from code. It cannot prove that every sentence is a fair reading, so a person must still read the report.
- A real bank sees only its own accounts. Tracing across banks would need the national system, CFCFRMS.
