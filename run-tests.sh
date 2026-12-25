#!/bin/bash
# Runs every test. The browser suite runs last, alone, because it is the heaviest.
cd "$(dirname "$0")" || exit 1
.venv/bin/pytest -q -n 3 & python=$!
npm test --silent > /tmp/zdm-js.$$ 2>&1; js=$?
wait $python; py=$?
npm run test:e2e --silent > /tmp/zdm-e2e.$$ 2>&1; e2e=$?
grep -hE '^(✖|ℹ (pass|fail))|^ +✖' /tmp/zdm-js.$$ /tmp/zdm-e2e.$$
rm -f /tmp/zdm-js.$$ /tmp/zdm-e2e.$$
[ $py = 0 ] && [ $js = 0 ] && [ $e2e = 0 ] && echo "all suites passed"
