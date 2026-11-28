#!/usr/bin/env bash
set -euo pipefail
consumer_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec "$consumer_root/../../build.sh" --consumer-root "$consumer_root" "$@"
