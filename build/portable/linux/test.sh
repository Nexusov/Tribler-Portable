#!/usr/bin/env bash
# Invoked after creating a network namespace that contains only the loopback interface.
set -euo pipefail

python=$1
lib="dist/Tribler Portable/lib"
PYTHONPATH=src:pyipv8:build/portable "$python" -B -m unittest -v test_startup test_transcode test_portable_update test_release test_tor_bundle test_update_tor
"$python" -B build/portable/smoke.py output/*.tar.gz --update
"$python" -B build/portable/transfer_check.py "$lib"
"$python" -B build/portable/check_tunnels.py "$lib"
