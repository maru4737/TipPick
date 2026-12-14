#!/usr/bin/env bash
set -euo pipefail
python3 -m compileall -q src tests
echo "build: PASS (python bytecode compilation)"
