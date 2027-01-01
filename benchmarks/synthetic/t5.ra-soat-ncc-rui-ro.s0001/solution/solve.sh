#!/bin/bash
set -euo pipefail
python3 "$(dirname "$0")/solve.py"
mkdir -p /app/output
cp "$(dirname "$0")/answer.json" /app/output/answer.json
