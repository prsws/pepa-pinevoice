#!/bin/bash
# Runs the kit against a simulated PineVoice (Linux; no hardware needed).
# Needs ./setup.sh done, and the stock model files from the SDK checkout:
#   test/run-tests.sh [folder with hey_jarvis.json and hey_jarvis.tflite]
set -uo pipefail
T="$(cd "$(dirname "$0")" && pwd)"; KIT="$(dirname "$T")"; ROOT="$(cd "$KIT/../.." && pwd)"
export STOCK="${1:-$ROOT/vendor/pinevoice_smartspeaker_sdk/solutions/pinevoice_fw_e907/data/mnt}"
W="$(mktemp -d)"; trap 'kill $(jobs -p) 2>/dev/null; rm -rf "$W"' EXIT
export PV_BACKUPS="$W/backups" PYTHONPATH="$T/site" FAKE_PORT="$W/tty"
PY="$KIT/.venv/bin/python"; FAIL=0
"$PY" - "$W" <<'P' || exit 1
import json, os, random, sys
from littlefs import LittleFS
w, s = sys.argv[1], os.environ["STOCK"]
model = open(s + "/hey_jarvis.tflite", "rb").read()
def full(arena):
    fs = LittleFS(block_size=4096, block_count=184); fs.mkdir("/mnt")
    j = json.load(open(s + "/hey_jarvis.json")); j["micro"]["tensor_arena_size"] = arena
    for n, b in (("json", json.dumps(j).encode()), ("tflite", model)):
        with fs.open("/mnt/hey_jarvis." + n, "wb") as f: f.write(b)
    d = bytearray(random.Random(1).randbytes(0x1000000)); d[0:4] = b"BFNP"
    d[0x20000:0x20011] = b"PineVoice Console"; d[0xEE8000:0xFA0000] = bytes(fs.context.buffer); return d
open(w + "/good.bin", "wb").write(full(22860)); open(w + "/bad.bin", "wb").write(full(9000))
P
cp "$W/bad.bin" "$W/unit.bin"
run() { # mode, answer, args...
  local mode=$1 answer=$2; shift 2
  [ "$mode" = console ] && export FAKE_NAME="PineVoice Console" || export FAKE_NAME="CherryUSB_CDC_DEMO"
  python3 "$T/fake_pv.py" "$mode" "$W/unit.bin" "$W/tty" "$W/journal" >/dev/null 2>&1 & local p=$!; sleep 0.7
  OUT="$(echo "$answer" | "$KIT/pv" "$@" 2>&1)"; kill $p 2>/dev/null; wait $p 2>/dev/null; }
check() { if eval "$2"; then echo "ok    $1"; else echo "FAIL  $1"; echo "$OUT" | tail -5; FAIL=1; fi; }
run boot FLASH flash-media "$W/good.bin";  check "no backup: refuses to write" '[[ $OUT == *"no full copy"* ]]'
run boot x dump;                           check "backup equals the flash" 'cmp -s "$W"/backups/pinevoice-full-*.bin "$W/unit.bin"'
run boot FLASH flash-media "$W/bad.bin";   check "model that cannot load: refuses" '[[ $OUT == *"Nothing was written"* ]]'
run boot no flash-media "$W/good.bin";     check "cancel: writes nothing" 'cmp -s "$W/unit.bin" "$W/bad.bin" && [[ $OUT == *Cancelled* ]]'
CORRUPT=1 run boot FLASH flash-media "$W/good.bin"; check "corrupted write: not confirmed" '[[ $OUT == *"NOT confirmed"* ]]'
cp "$W/bad.bin" "$W/unit.bin"
run boot FLASH flash-media "$W/good.bin";  check "good write: only the wake word changed" 'cmp -s "$W/unit.bin" "$W/good.bin" && [[ $OUT == *"checksum matches"* ]]'
run console x micgain 40;                  check "gain set and read back" '[[ $OUT == *"channel 1: +40.0 dB"* ]]'
DROP_FIRST=1 GARBLE=1 run console x micgain 18; check "gain: first command lost, reply garbled" '[[ $OUT == *"channel 1: +18.0 dB"* ]]'
NO_REPLY=1 run console x micgain;          check "gain: no reply is reported as unknown" '[[ $OUT == *"could NOT be read"* ]] && ls "$W"/backups/micgain-*.log >/dev/null'
run boot x micgain 40;                     check "gain refused in flashing mode" '[[ $OUT == *STOP* ]]'
check "no fuse writes in any run" '! grep -q FUSE "$W/journal"'
exit $FAIL
