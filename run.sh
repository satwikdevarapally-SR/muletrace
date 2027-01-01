#!/bin/zsh
# Starts MuleTrace. Open http://localhost:8041
cd "$(dirname "$0")"
trap 'kill 0' EXIT
.venv/bin/uvicorn muletrace.api:app --host 127.0.0.1 --port 8040 --log-level warning &
.venv/bin/streamlit run ui.py --server.port 8041 --server.address 127.0.0.1 --server.headless true
