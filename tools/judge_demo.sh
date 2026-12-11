#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/.."

stamp=$(date -u +%Y%m%dT%H%M%SZ)
out="evidence/p5/judge_demo/$stamp"
mkdir -p "$out/logs" "$out/status" || exit 1
started=$(date +%s)

run_step() {
    local name=$1
    shift
    if "$@" > "$out/logs/$name.log" 2>&1; then
        printf 'PASS\n' > "$out/status/$name"
    else
        printf 'FAIL\n' > "$out/status/$name"
    fi
}

run_v1_uart() {
    python3 - "$out/v1_1_uart" <<'PY'
import pathlib
import sys
import host.gen_scenarios as module

base = pathlib.Path(sys.argv[1])
module.EVID = base / "evidence"
module.SCEN_DIR = base / "scenarios"
module.all_main()
PY
}

run_v1_spi() {
    python3 - "$out/v1_1_spi" <<'PY'
import pathlib
import sys
import host.gen_spi_scenarios as module

base = pathlib.Path(sys.argv[1])
module.EVID = base / "evidence"
module.SCEN_DIR = base / "scenarios"
module.all_main()
PY
}

run_v1_mutation() {
    local base="$out/v1_1_mutation"
    mkdir -p "$base"
    local generated="sw/aegis_spi_mut_len/aegis_spi_mut_len.rs"
    local backup="$base/aegis_spi_mut_len.rs.before-build"
    if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
        git diff HEAD --quiet -- "$generated" || return 1
    fi
    cp "$generated" "$backup" || return 1
    local build_status=0
    (cd sw && python3 -m ziglang build "-Dmodule=aegis_spi_mut_len") \
        > "$base/build.log" 2>&1 || build_status=$?
    cp "$backup" "$generated" || return 1
    [[ "$build_status" -eq 0 ]] || return "$build_status"
    ./tools/run_sim.sh configs/aegis_mut_spi_reject_len17.jsonc \
        "$base/simulator.log" > "$base/run.log" 2>&1 || return 1
    python3 - "$base" <<'PY'
import json
import pathlib
import sys
import host.gen_spi_scenarios as module

base = pathlib.Path(sys.argv[1])
scenario = json.loads((module.SCEN_DIR / "spi_reject_len17.expected.json").read_text())
verifier = module.verify(scenario, (base / "simulator.log").read_text())
result = {
    "scenario": scenario["name"],
    "mutant_detected": not verifier["pass"],
    "verifier": verifier,
    "verdict": "PASS" if not verifier["pass"] else "FAIL",
}
(base / "verdict.json").write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result, indent=2))
raise SystemExit(0 if result["mutant_detected"] else 1)
PY
}

run_v1_mc() {
    python3 - "$out/v1_1_mc" <<'PY'
import pathlib
import sys
import host.gen_mc_scenarios as module

base = pathlib.Path(sys.argv[1])
module.OUT = str(base / "evidence")
module.CONFIGS = str(base / "configs")
base.joinpath("evidence").mkdir(parents=True, exist_ok=True)
base.joinpath("configs").mkdir(parents=True, exist_ok=True)
raise SystemExit(module.main())
PY
}

run_v12() {
    python3 host/v12/run_v12.py --only T1 T3 T4 T5 T5b T7 T9 \
        --output-root "$out/v12"
}

run_sentinel() {
    python3 host/v12/run_sentinel.py --output-root "$out/sentinel"
}

run_differential() {
    python3 - "$out/differential" <<'PY'
import pathlib
import sys
import host.diff_policy as module

module.OUT_DIR = str(pathlib.Path(sys.argv[1]))
raise SystemExit(module.main())
PY
}

run_lean_frozen() {
    PATH="$HOME/.elan/bin:$PATH" lean formal/AEGIS_Policy.lean
}

run_lean_p5() {
    PATH="$HOME/.elan/bin:$PATH" ./tools/lean_p5.sh
}

run_rtl_formal() {
    local policy="$out/rtl_formal/policy_fsm"
    local hardcaml="$out/rtl_formal/hardcaml"
    ./tools/rtl_formal.sh rtl-ref/policy_fsm.v "$policy" || return 1
    ./tools/rtl_formal.sh rtl-ref/aegis_policy_hardcaml.v "$hardcaml" aegis_policy || return 1
    for directory in "$policy" "$hardcaml"; do
        local count=0
        local file
        for file in "$directory"/*.log; do
            [[ -f "$file" ]] || return 1
            rg -q 'SAT proof finished - no model found: SUCCESS!' "$file" || return 1
            count=$((count + 1))
        done
        [[ "$count" -eq 12 ]] || return 1
    done
}

run_waves() {
    python3 tools/render_waves.py "$out/v12/T5b/transcript.log" \
        --kind uart --output "$out/waves/uart-v1.2.svg" || return 1
    python3 tools/render_waves.py "$out/v12/T5b/transcript.log" \
        --kind spi --output "$out/waves/spi-v1.2.svg" || return 1
    python3 tools/render_waves.py "$out/v12/T5/transcript.log" \
        --kind cancel --output "$out/waves/cancel-v1.2.svg" || return 1
    python3 tools/render_waves.py "$out/sentinel/S2/transcript.log" \
        --kind sentinel --output "$out/waves/sentinel-alarm.svg" || return 1
}

run_step v1_1_uart run_v1_uart
run_step v1_1_spi run_v1_spi
run_step v1_1_mutation run_v1_mutation
run_step v1_1_multicore run_v1_mc
run_step v1_2_selected run_v12
run_step sentinel run_sentinel
run_step differential run_differential
run_step lean_frozen run_lean_frozen
run_step lean_p5 run_lean_p5
run_step rtl_formal run_rtl_formal
run_step wave_render run_waves

elapsed=$(( $(date +%s) - started ))
printf '%s\n' "$elapsed" > "$out/elapsed_seconds.txt"
if (( elapsed <= 900 )); then
    printf 'PASS\n' > "$out/status/time_budget"
else
    printf 'FAIL\n' > "$out/status/time_budget"
fi

python3 - "$out" <<'PY'
import json
import pathlib
import sys

root = pathlib.Path.cwd()
out = pathlib.Path(sys.argv[1])


def status(name):
    path = out / "status" / name
    return path.read_text().strip() if path.exists() else "FAIL"


def verdict(path):
    try:
        return json.loads(path.read_text()).get("verdict") == "PASS"
    except (OSError, json.JSONDecodeError):
        return False


rows = []


def add(name, mode, passed, detail, evidence):
    rows.append((name, mode, "PASS" if passed else "FAIL", detail, evidence))


add("v1.1 UART normal + reject", "EXECUTED_NOW",
    status("v1_1_uart") == "PASS",
    "P1 suite: 7 scenarios (normal + reject)",
    f"{out}/logs/v1_1_uart.log")
add("v1.1 SPI normal + reject", "EXECUTED_NOW",
    status("v1_1_spi") == "PASS",
    "P2 suite: 8 scenarios (normal + reject)",
    f"{out}/logs/v1_1_spi.log")
mutation_path = out / "v1_1_mutation" / "verdict.json"
try:
    mutation = json.loads(mutation_path.read_text())
except (OSError, json.JSONDecodeError):
    mutation = {}
add("v1.1 length mutation rejected", "EXECUTED_NOW",
    status("v1_1_mutation") == "PASS" and mutation.get("mutant_detected") is True,
    "SPI length-check mutant; expected verifier rejection",
    f"{out}/v1_1_mutation/verdict.json")
add("v1.1 multicore", "EXECUTED_NOW",
    status("v1_1_multicore") == "PASS",
    "10 multicore checks", f"{out}/logs/v1_1_multicore.log")

selected = ("T1", "T3", "T4", "T5", "T5b", "T7", "T9")
for name in selected:
    path = out / "v12" / name / "verdict.json"
    passed = status("v1_2_selected") == "PASS" and verdict(path)
    add(f"v1.2 {name}", "EXECUTED_NOW", passed,
        "simulated and checked by model/independent decoder",
        f"{out}/v12/{name}/verdict.json")

sentinel_path = out / "sentinel" / "SUMMARY.json"
try:
    sentinel = json.loads(sentinel_path.read_text())
except (OSError, json.JSONDecodeError):
    sentinel = {}
sentinel_run = status("sentinel") == "PASS"
for name in ("S1", "S2", "S5"):
    result = sentinel.get(name, {})
    if name == "S1":
        passed = result.get("verdict") == "PASS" and result.get(
            "non_interference_byte_identical") is True
        detail = (
            f"alarm={result.get('alarm')}; counts={result.get('transactions')}; "
            f"non-interference hash={result.get('signature_sha256')}"
        )
    elif name == "S2":
        workers = result if isinstance(result, dict) else {}
        passed = bool(workers) and all(
            item.get("code") == (1 if worker == "UART" else 2)
            and item.get("latency_cycles", 0) > 0
            for worker, item in workers.items()
        )
        detail = ", ".join(
            f"{worker} code={item.get('code')} "
            f"latency={item.get('latency_cycles')} cycles"
            for worker, item in sorted(workers.items())
        )
    else:
        passed = result.get("alarm") == 0 and result.get(
            "normal_s2_alarm_code") == 1
        detail = (
            f"mutant alarm={result.get('alarm')} after "
            f"{result.get('observed_cycles')} cycles; "
            f"normal code={result.get('normal_s2_alarm_code')}"
        )
    evidence = (
        f"{out}/sentinel/S1/sentinel/transcript.log"
        if name == "S1"
        else f"{out}/sentinel/{name}/transcript.log"
    )
    add(f"Sentinel {name}", "EXECUTED_NOW",
        sentinel_run and passed, detail, evidence)
recovery = sentinel.get("S3_S4", {})
recovery_passed = bool(recovery) and all(
    item.get("code") == (3 if worker == "UART" else 4)
    and item.get("result_level", 0) >= 8
    and item.get("recovery_status") == 0
    and item.get("alarm_low_cycles", 0) >= 800000
    for worker, item in recovery.items()
)
add("Sentinel S3/S4", "EXECUTED_NOW",
    sentinel_run and recovery_passed,
    "backpressure codes, restart recovery, alarm low after restart",
    f"{out}/sentinel/S3_S4/transcript.log")

diff_path = out / "differential" / "verdict.json"
add("differential policy", "EXECUTED_NOW",
    status("differential") == "PASS" and verdict(diff_path),
    "Hardcaml vs Python (23 directed + 2,000 seeded vectors)",
    f"{out}/differential/verdict.json")
add("Lean frozen (16)", "EXECUTED_NOW", status("lean_frozen") == "PASS",
    "frozen Lean policy file", f"{out}/logs/lean_frozen.log")
add("Lean P5 (15)", "EXECUTED_NOW", status("lean_p5") == "PASS",
    "frozen definitions + P5 theorem body", f"{out}/logs/lean_p5.log")
add("RTL bounded formal", "EXECUTED_NOW", status("rtl_formal") == "PASS",
    "12 checks each for policy_fsm and Hardcaml RTL (24 total)",
    f"{out}/rtl_formal/")

try:
    import hashlib
    t8 = json.loads((root / "evidence/p5_14/t8_candidate/record.json").read_text())
    differing = [
        path for path, digest in sorted(t8["inputs_sha256"].items())
        if not (root / path).is_file()
        or hashlib.sha256((root / path).read_bytes()).hexdigest() != digest
    ]
    hashes = t8["transcript_sha256"]
    t8_passed = t8["verdict"] == "PASS" and len(set(hashes)) == 1 and not differing
    if differing:
        t8_detail = "NOT RERUN; stored T8 not applicable, inputs differ: " + ", ".join(differing)
    else:
        t8_detail = (
            f"NOT RERUN; {len(t8['inputs_sha256'])} input files match the stored run; "
            f"transcript sha256={hashes[0]} (both runs; {t8['transcript_bytes']} bytes each)"
        )
except (OSError, KeyError, IndexError, json.JSONDecodeError):
    t8_passed, t8_detail = False, "NOT RERUN; stored T8 evidence unavailable"
add("v1.2 T8", "REUSED", t8_passed, t8_detail,
    "evidence/p5_14/t8_candidate/record.json")

for name in (
    "uart-v1.2.svg", "spi-v1.2.svg", "cancel-v1.2.svg",
    "sentinel-alarm.svg",
):
    path = out / "waves" / name
    add(f"waveform {name}", "EXECUTED_NOW", path.is_file(),
        "SVG rendered from captured GPIO transcript",
        f"{out}/waves/{name}")

elapsed = int((out / "elapsed_seconds.txt").read_text())
add("judge-demo time budget", "EXECUTED_NOW",
    status("time_budget") == "PASS",
    f"wall time {elapsed}s (limit 900s)", f"{out}/elapsed_seconds.txt")

headers = ("TEST", "MODE", "RESULT", "DETAIL", "EVIDENCE")
widths = [
    max(len(headers[i]), *(len(row[i]) for row in rows))
    for i in range(len(headers))
]
table = [
    "| " + " | ".join(headers[i].ljust(widths[i]) for i in range(len(headers))) + " |",
    "| " + " | ".join("-" * widths[i] for i in range(len(headers))) + " |",
]
table.extend(
    "| " + " | ".join(value.ljust(widths[i]) for i, value in enumerate(row)) + " |"
    for row in rows
)
table_text = "\n".join(table) + "\n"
(out / "FINAL_TABLE.md").write_text(table_text)
print(f"Evidence root: {out}")
print(table_text, end="")
raise SystemExit(0 if all(row[2] == "PASS" for row in rows) else 1)
PY
result=$?

python3 - "$out" <<'PY'
import hashlib
from pathlib import Path
import sys

root = Path.cwd()
out = root / sys.argv[1]
inputs = [
    "tools/judge_demo.sh", "tools/render_waves.py",
    "host/v12/run_v12.py", "host/v12/run_sentinel.py",
    "host/v12/driver.py", "host/v12/model.py",
    "host/gen_scenarios.py", "host/gen_spi_scenarios.py",
    "host/gen_mc_scenarios.py", "host/diff_policy.py",
    "configs/aegis_mut_spi_reject_len17.jsonc",
    "sw/aegis_spi_mut_len/main.c",
    "formal/AEGIS_Policy.lean", "formal/AEGIS_P5_body.lean",
    "rtl-ref/policy_fsm.v", "rtl-ref/aegis_policy_hardcaml.v",
]
paths = {path for path in out.rglob("*") if path.is_file()}
paths.update(root / value for value in inputs)
manifest = out / "MANIFEST.sha256"
manifest.write_text("".join(
    f"{hashlib.sha256(path.read_bytes()).hexdigest()}  "
    f"{path.relative_to(root).as_posix()}\n"
    for path in sorted(paths)
))
PY
if ! sha256sum -c "$out/MANIFEST.sha256" >/dev/null; then
    printf 'FAIL: evidence manifest verification\n' >&2
    exit 1
fi

exit "$result"
