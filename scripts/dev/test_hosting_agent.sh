#!/bin/bash
# Tests of the agent of «Проекты» (hosting/agent): the unit tests and the syntax of the VM scripts.
# The docker integration test is separate: bash hosting/agent/tests/integration.sh
#
#   bash scripts/dev/test_hosting_agent.sh
set -uo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$ROOT" || exit 1
fail=0
for script in scripts/server/projects/deploy.sh scripts/server/projects/autodeploy.sh hosting/agent/tests/integration.sh; do
    bash -n "$script" || { echo "syntax error: $script"; fail=1; }
done
sh -n hosting/netguard/guard.sh || { echo "syntax error: hosting/netguard/guard.sh"; fail=1; }
for script in hosting/templates/*/start.sh; do
    sh -n "$script" || { echo "syntax error: $script"; fail=1; }
done
python3 -W error::ResourceWarning -m unittest discover -s hosting/agent/tests -t hosting/agent/tests -p 'test_*.py' ||
    fail=1
[ "$fail" = 0 ] && echo "hosting agent: all tests passed"
exit "$fail"
