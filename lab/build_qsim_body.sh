#!/usr/bin/env bash
# Build an isolated, opt-in experimental engine from the licensed upstream.
set -euo pipefail
if [[ $# -ne 2 ]]; then echo "Usage: $0 /path/to/pinned-upstream /path/to/output/libqsim-body.so" >&2; exit 2; fi
src="$(realpath "$1")"; out="$(realpath -m "$2")"; here="$(cd "$(dirname "$0")" && pwd)"
expected=8570ca0b70bcbd8385ae6b6924a1b420d55edb6fa64114adbf0f42db3cf90481
actual="$(sha256sum "$src/game/engine/sim_api.c" | cut -d' ' -f1)"
[[ "$expected" == "$actual" ]] || { echo "Expected unmodified upstream b736ae017... sim_api.c." >&2; exit 2; }
temp="$(mktemp -d)"; trap 'rm -rf "$temp"' EXIT
mkdir -p "$temp/game" "$(dirname "$out")"
cp -a "$src/game/engine" "$temp/game/"
(cd "$temp" && patch --batch --forward -p1 < "$here/qsim_body_collision.patch")
(cd "$temp/game/engine" && gcc -O2 -shared -fPIC -w -DNDEBUG -fvisibility=hidden -Wl,-Bsymbolic -o "$out" \
 sim_api.c q3/bg_pmove.c q3/bg_slidemove.c q3/bg_misc.c q3/q_math.c q3/q_shared.c \
 q3/cm_load.c q3/cm_patch.c q3/cm_polylib.c q3/cm_test.c q3/cm_trace.c -lm)
python "$here/tests/collision_engine_fixture.py" "$out"
