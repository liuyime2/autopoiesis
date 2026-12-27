#!/bin/bash
# Usage: run.sh SCENARIO...   Broker keys are replaced and every network call raises.
#   SIM_ENV      settings file of the deployment      SIM_RUNTIME  its runtime directory (read only)
#   SIM_MARKET   file written by capture.py           SRC          source tree to test, default ../../../src
set -eu; cd "$(dirname "$0")"; set -a; . "$SIM_ENV"; set +a
exec env -u AUTOPOIESIS_SEC_CONTACT PYTHONPATH="${SRC:-$(cd ../../.. && pwd)/src}:." PYTHONDONTWRITEBYTECODE=1 python run.py "$@"
