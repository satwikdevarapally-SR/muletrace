#!/bin/zsh
# Starts MuleTrace. Open http://localhost:8041
cd "$(dirname "$0")"
exec .venv/bin/uvicorn muletrace.api:app --host 127.0.0.1 --port 8041 --log-level warning
