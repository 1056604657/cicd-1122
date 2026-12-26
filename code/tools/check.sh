#!/bin/sh
# Usage: sh tools/check.sh /path/to/gitops/code
set -eu
gitops=$(cd "${1:?pass the matching gitops/code directory}" && pwd)
cd "$(dirname "$0")/.."
python3 -m unittest discover -s tests -v
(cd "$gitops" && python3 tests/check.py && python3 tests/stage.py && python3 tests/observe_test.py && python3 tests/registration_test.py && python3 tests/scope_test.py)
python3 release-management/rehearse.py "$gitops"
python3 release-management/rehearse.py "$gitops" --service go-api --special --failure --sql
python3 tests/bridge_flow.py "$gitops" -v
