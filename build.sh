#!/usr/bin/env bash
set -euo pipefail
dutchman_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
dutchman_python="${DUTCHMAN_PYTHON:-$dutchman_root/.venv/bin/python}"
if [[ ! -x "$dutchman_python" ]]; then
    echo "Dutchman host Python is unavailable. Follow README provisioning or set DUTCHMAN_PYTHON." >&2
    exit 3
fi
exec "$dutchman_python" -m dutchman "$@"
