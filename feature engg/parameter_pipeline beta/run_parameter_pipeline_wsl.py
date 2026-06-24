import csv
import json
import re
import shutil
import subprocess
import glob
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple


ROOT = Path("/mnt/d/Docs/Project/ocaml/parameter_pipeline")
OUTPUT = ROOT / "output"
RAW = OUTPUT / "raw"
JSON_DIR = OUTPUT / "json"
MASTER_CSV = OUTPUT / "master_metrics.csv"
SUMMARY_JSON = OUTPUT / "summary.json"
AVAILABILITY_JSON = OUTPUT / "availability_report.json"

MACRO_BENCH_ROOT = Path("/mnt/d/Docs/Project/macro-benches")
BUILD_DIR = MACRO_BENCH_ROOT / "_build-cdf_pipeline" / "default"
SAMPLE_RATE = "0.01"


@dataclass
class BenchmarkSpec:
    name: str
    normal_exe: Path
    memprof_exe: Path
    args: List[str] = field(default_factory=list)
    env: Dict[str, str] = field(default_factory=dict)


SPECS = [
    BenchmarkSpec("decompress", BUILD_DIR / "benchmarks/decompress/test_decompress.exe", BUILD_DIR / "benchmarks/decompress/test_decompress_memprof.exe", ["64", "524288"]),
    BenchmarkSpec("eio", BUILD_DIR / "benchmarks/eio/eio_bench.exe", BUILD_DIR / "benchmarks/eio/eio_bench_memprof.exe"),
    BenchmarkSpec("irmin", BUILD_DIR / "benchmarks/irmin/irmin_mem_rw.exe", BUILD_DIR / "benchmarks/irmin/irmin_mem_rw_memprof.exe", ["3000", "3000", "80", "20000"]),
    BenchmarkSpec("liq-video-frames", BUILD_DIR / "benchmarks/liq-video-frames/liq_video_frames.exe", BUILD_DIR / "benchmarks/liq-video-frames/liq_video_frames_memprof.exe", ["30000"], {"LIQ_POOL": "1", "LIQ_TOUCH": "full"}),
    BenchmarkSpec("liquidsoap-lang", BUILD_DIR / "benchmarks/liquidsoap-lang/liq_bench.exe", BUILD_DIR / "benchmarks/liquidsoap-lang/liq_bench_memprof.exe", ["50000"]),
    BenchmarkSpec("owl", BUILD_DIR / "benchmarks/owl/owl_gc.exe", BUILD_DIR / "benchmarks/owl/owl_gc_memprof.exe", ["1"]),
    BenchmarkSpec("sedlex", BUILD_DIR / "benchmarks/sedlex/sedlex_bench.exe", BUILD_DIR / "benchmarks/sedlex/sedlex_bench_memprof.exe", ["100000"]),
    BenchmarkSpec("yojson", BUILD_DIR / "benchmarks/yojson/ydump_repeat.exe", BUILD_DIR / "benchmarks/yojson/ydump_repeat_memprof.exe", ["1000", "benchmarks/yojson/sample.json"]),
    BenchmarkSpec("zarith", BUILD_DIR / "benchmarks/zarith/zarith_pi.exe", BUILD_DIR / "benchmarks/zarith/zarith_pi_memprof.exe", ["15000"]),
]


CSV_COLUMNS = [
    "benchmark", "run_status", "sample_rate",
    "wall_time_seconds", "user_time_seconds", "system_time_seconds", "cpu_time_seconds",
    "cpu_utilization_percent", "max_rss_kbytes", "average_memory_kbytes",
    "major_page_faults", "minor_page_faults", "page_faults_total",
    "voluntary_context_switches", "involuntary_context_switches", "context_switches_total",
    "cpu_migrations", "task_clock", "cycles", "instructions", "branches", "branch_misses",
    "cache_references", "cache_misses", "L1_dcache_loads", "L1_dcache_load_misses",
    "LLC_loads", "LLC_load_misses", "dTLB_loads", "dTLB_load_misses",
    "ipc", "cpi", "branch_miss_rate", "cache_miss_rate", "L1_miss_rate", "LLC_miss_rate", "dTLB_miss_rate",
    "faults_per_second", "cycles_per_second", "instructions_per_second",
    "allocation_cdf", "allocation_pdf_or_histogram", "mean_allocation_size", "median_allocation_size",
    "p90_allocation_size", "p95_allocation_size", "p99_allocation_size",
    "fraction_le_16B", "fraction_le_32B", "fraction_le_64B", "fraction_gt_4KB", "fraction_gt_64KB",
    "memtrace_profile_scope", "perf_status", "perf_reason", "memtrace_reason",
]


MEMTRACE_UNAVAILABLE_REASONS = {
    "allocation_size_per_event": "current benchmark wrappers print only cumulative bucket percentages, not per-allocation events",
    "allocation_timestamp": "current benchmark wrappers do not print event timestamps",
    "allocation_source_minor_or_major": "current benchmark wrappers print only one merged sampled major-allocation CDF",
    "promotion_events": "promotions are merged into the sampled bucket counts and not emitted separately",
    "collection_events": "no GC collection event stream is printed by the benchmark wrappers",
    "object_identity": "object ids are not emitted by the current wrappers",
    "thread_or_domain_identity": "domain ids are not emitted by the current wrappers",
    "backtrace_or_callsite": "wrappers start Memprof with callstack_size:0, so callsites are discarded at collection time",
    "total_allocated_objects": "only normalized cumulative percentages are printed; sampled object count is not emitted",
    "allocation_rate_objects_per_second": "sampled object count is not emitted",
    "allocation_volume_over_time": "no temporal event stream is emitted",
    "minor_vs_major_allocation_ratio": "alloc_minor is not recorded into the printed output",
    "promotion_rate": "promote callbacks are merged into bucket totals and not counted separately",
    "live_objects_over_time": "requires object lifetimes or collection timestamps, which are not emitted",
    "live_bytes_over_time": "requires object lifetimes or collection timestamps, which are not emitted",
    "peak_live_objects": "requires live-set reconstruction, which is impossible from the printed CDF summary alone",
    "peak_live_bytes": "requires live-set reconstruction, which is impossible from the printed CDF summary alone",
    "survival_rate_after_gc": "requires tracking objects across collection events, which is not emitted",
    "object_lifetime_distribution": "requires alloc and collection timestamps per object, which are not emitted",
    "mean_object_lifetime": "requires alloc and collection timestamps per object, which are not emitted",
    "median_object_lifetime": "requires alloc and collection timestamps per object, which are not emitted",
    "short_lived_vs_long_lived_ratio": "requires object lifetime tracking, which is not emitted",
    "top_allocating_functions_by_bytes": "callstacks are disabled with callstack_size:0",
    "top_allocating_functions_by_count": "callstacks are disabled with callstack_size:0",
    "allocation_hotspot_concentration": "callstacks are disabled with callstack_size:0",
    "allocation_call_depth_distribution": "callstacks are disabled with callstack_size:0",
    "number_of_active_domains": "domain-level attribution is not printed by the wrappers",
    "per_domain_allocation_share": "domain-level attribution is not printed by the wrappers",
    "per_domain_allocated_bytes": "domain-level attribution is not printed by the wrappers",
    "per_domain_allocated_objects": "domain-level attribution is not printed by the wrappers",
}


PERF_METRICS = {
    "cpu_migrations", "task_clock", "cycles", "instructions", "branches", "branch_misses",
    "cache_references", "cache_misses", "L1_dcache_loads", "L1_dcache_load_misses",
    "LLC_loads", "LLC_load_misses", "dTLB_loads", "dTLB_load_misses",
    "ipc", "cpi", "branch_miss_rate", "cache_miss_rate", "L1_miss_rate",
    "LLC_miss_rate", "dTLB_miss_rate", "cycles_per_second", "instructions_per_second",
}

PERF_EVENT_TO_COLUMN = {
    "cpu-migrations": "cpu_migrations",
    "task-clock": "task_clock",
    "cycles": "cycles",
    "instructions": "instructions",
    "branches": "branches",
    "branch-misses": "branch_misses",
    "cache-references": "cache_references",
    "cache-misses": "cache_misses",
    "L1-dcache-loads": "L1_dcache_loads",
    "L1-dcache-load-misses": "L1_dcache_load_misses",
    "LLC-loads": "LLC_loads",
    "LLC-load-misses": "LLC_load_misses",
    "dTLB-loads": "dTLB_loads",
    "dTLB-load-misses": "dTLB_load_misses",
}

PERF_GROUPS = {
    "core": [
        "task-clock", "cpu-migrations", "context-switches", "page-faults",
        "cycles", "instructions", "branches", "branch-misses",
        "cache-references", "cache-misses",
    ],
    "l1": ["L1-dcache-loads", "L1-dcache-load-misses"],
    "dtlb": ["dTLB-loads", "dTLB-load-misses"],
    "llc": ["LLC-loads", "LLC-load-misses"],
}


def reset_output_dirs() -> None:
    if OUTPUT.exists():
        shutil.rmtree(OUTPUT)
    RAW.mkdir(parents=True, exist_ok=True)
    JSON_DIR.mkdir(parents=True, exist_ok=True)


def parse_elapsed(value: str) -> Optional[float]:
    parts = value.strip().split(":")
    try:
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except ValueError:
        return None
    return None


def parse_time_v(path: Path) -> Dict[str, object]:
    mapping = {
        "User time (seconds)": ("user_time_seconds", float),
        "System time (seconds)": ("system_time_seconds", float),
        "Percent of CPU this job got": ("cpu_utilization_percent", lambda s: float(s.rstrip("%"))),
        "Elapsed (wall clock) time (h:mm:ss or m:ss)": ("wall_time_seconds", parse_elapsed),
        "Average resident set size (kbytes)": ("average_memory_kbytes", int),
        "Maximum resident set size (kbytes)": ("max_rss_kbytes", int),
        "Major (requiring I/O) page faults": ("major_page_faults", int),
        "Minor (reclaiming a frame) page faults": ("minor_page_faults", int),
        "Voluntary context switches": ("voluntary_context_switches", int),
        "Involuntary context switches": ("involuntary_context_switches", int),
    }
    stats: Dict[str, object] = {}
    if not path.exists():
        return stats
    for raw_line in path.read_text(errors="replace").splitlines():
        line = raw_line.strip()
        if ": " not in line:
            continue
        key, value = line.split(": ", 1)
        if key not in mapping:
            continue
        field, parser = mapping[key]
        try:
            stats[field] = parser(value.strip())
        except Exception:
            stats[field] = None
    if isinstance(stats.get("user_time_seconds"), (int, float)) and isinstance(stats.get("system_time_seconds"), (int, float)):
        stats["cpu_time_seconds"] = stats["user_time_seconds"] + stats["system_time_seconds"]
    if isinstance(stats.get("major_page_faults"), int) and isinstance(stats.get("minor_page_faults"), int):
        stats["page_faults_total"] = stats["major_page_faults"] + stats["minor_page_faults"]
    if isinstance(stats.get("voluntary_context_switches"), int) and isinstance(stats.get("involuntary_context_switches"), int):
        stats["context_switches_total"] = stats["voluntary_context_switches"] + stats["involuntary_context_switches"]
    return stats


def parse_perf_number(value: str):
    value = value.replace(",", "").strip()
    if value in {"", "<not counted>", "<not supported>"}:
        return None
    try:
        if "." in value:
            return float(value)
        return int(value)
    except ValueError:
        return None


def normalize_perf_event(event: str) -> str:
    return event.split(":")[0].strip()


def find_perf_binary() -> Tuple[Optional[str], str]:
    candidates = []
    candidates.extend(sorted(glob.glob("/usr/lib/linux-tools*/perf"), reverse=True))
    candidates.append("perf")
    for candidate in candidates:
        try:
            proc = subprocess.run(
                [candidate, "stat", "-x,", "-e", "task-clock", "--", "true"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                timeout=10,
            )
        except Exception:
            continue
        text = proc.stderr or ""
        if "perf not found for kernel" in text:
            continue
        if "No permission to enable" in text:
            return None, "perf exists but lacks permission to enable events"
        if proc.returncode == 0 or "task-clock" in text:
            return candidate, ""
    return None, "no usable perf binary found; /usr/bin/perf wrapper cannot run for this WSL kernel"


def parse_perf_output(out_path: Path, stderr_path: Path) -> Tuple[str, str, Dict[str, object], Dict[str, str]]:
    stats: Dict[str, object] = {}
    missing: Dict[str, str] = {}
    stderr_text = stderr_path.read_text(errors="replace") if stderr_path.exists() else ""
    out_text = out_path.read_text(errors="replace") if out_path.exists() else ""
    combined = "\n".join([out_text, stderr_text]).strip()
    if "perf not found for kernel" in combined:
        return ("unavailable", "WSL kernel-specific perf userspace package is missing; install linux-tools matching the running WSL kernel", stats, missing)
    if "No permission to enable" in combined:
        return ("unavailable", "perf lacks permission to enable the requested events in this environment", stats, missing)
    if not out_text.strip():
        return ("unavailable", "perf produced no parsable counter output", stats, missing)
    for line in out_text.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 3:
            continue
        value, _, event = parts[:3]
        event = normalize_perf_event(event)
        numeric = parse_perf_number(value)
        if numeric is not None:
            stats[event] = numeric
        elif value == "<not supported>":
            missing[event] = "perf reports this event is not supported on this machine"
        elif value == "<not counted>":
            missing[event] = "perf reports this event was not counted in this run"
    if stats:
        reason = ""
        if missing:
            reason = "partial perf data collected; some events were unavailable"
        return ("ok", reason, stats, missing)
    return ("unavailable", "perf output existed but contained no usable counters", stats, missing)


def parse_memtrace_cdf(path: Path) -> Dict[int, float]:
    cdf: Dict[int, float] = {}
    if not path.exists():
        return cdf
    pattern = re.compile(r"max_bytes=([0-9]+)\s+percent=([0-9.]+)")
    for line in path.read_text(errors="replace").splitlines():
        match = pattern.search(line)
        if match:
            cdf[int(match.group(1))] = float(match.group(2))
    return dict(sorted(cdf.items()))


def histogram_from_cdf(cdf: Dict[int, float]) -> Dict[int, float]:
    hist: Dict[int, float] = {}
    prev = 0.0
    for bound, pct in cdf.items():
        hist[bound] = max(0.0, pct - prev)
        prev = pct
    return hist


def percentile_from_cdf(cdf: Dict[int, float], threshold: float) -> Optional[int]:
    for bound, pct in cdf.items():
        if pct >= threshold:
            return bound
    return None


def cdf_at_or_before(cdf: Dict[int, float], bound: int):
    last = None
    for size, pct in cdf.items():
        if size > bound:
            break
        last = pct
    return last


def approx_mean_from_hist(hist: Dict[int, float]) -> Optional[float]:
    total = sum(hist.values())
    if not total:
        return None
    weighted = sum(bound * mass for bound, mass in hist.items())
    return weighted / total


def safe_div(a, b):
    if a in (None, "") or b in (None, "", 0):
        return ""
    return a / b


def subtract_from_100(value):
    if value in (None, ""):
        return ""
    return 100.0 - value


def run_command(command: List[str], *, cwd: Path, env: Dict[str, str], stdout_path: Path, stderr_path: Path, timeout: int = 3600) -> int:
    with stdout_path.open("w", encoding="utf-8") as stdout_handle, stderr_path.open("w", encoding="utf-8") as stderr_handle:
        proc = subprocess.run(command, cwd=str(cwd), env=env, stdout=stdout_handle, stderr=stderr_handle, timeout=timeout)
    return proc.returncode


def run_benchmark(spec: BenchmarkSpec) -> Dict[str, Path]:
    bench_dir = RAW / spec.name
    bench_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "normal_stdout": bench_dir / "normal.stdout.txt",
        "normal_stderr": bench_dir / "normal.stderr.txt",
        "memprof_stdout": bench_dir / "memprof.stdout.txt",
        "memprof_stderr": bench_dir / "memprof.stderr.txt",
        "time_v": bench_dir / "time_v.txt",
        "perf_out": bench_dir / "perf_stat.txt",
        "perf_stderr": bench_dir / "perf_stat.stderr.txt",
    }

    base_env = dict(**subprocess.os.environ)
    base_env.update(spec.env)

    normal_env = dict(base_env)
    normal_env["OCAMLRUNPARAM"] = "v=1024"
    normal_cmd = ["/usr/bin/time", "-v", "-o", str(paths["time_v"]), str(spec.normal_exe), *spec.args]
    normal_code = run_command(normal_cmd, cwd=MACRO_BENCH_ROOT, env=normal_env, stdout_path=paths["normal_stdout"], stderr_path=paths["normal_stderr"])

    memprof_env = dict(base_env)
    memprof_env["MEMTRACE_CDF_RATE"] = SAMPLE_RATE
    memprof_cmd = [str(spec.memprof_exe), *spec.args]
    memprof_code = run_command(memprof_cmd, cwd=MACRO_BENCH_ROOT, env=memprof_env, stdout_path=paths["memprof_stdout"], stderr_path=paths["memprof_stderr"])

    perf_binary, perf_binary_reason = find_perf_binary()
    perf_codes: Dict[str, object] = {}
    if perf_binary is None:
        paths["perf_stderr"].write_text(perf_binary_reason)
        paths["perf_out"].write_text("")
        (bench_dir / "perf.stdout.txt").write_text("")
        perf_codes["perf"] = "unavailable"
    else:
        merged_perf_lines: List[str] = []
        merged_perf_stderr: List[str] = []
        for group_name, events in PERF_GROUPS.items():
            group_out = bench_dir / f"perf_{group_name}.txt"
            group_stderr = bench_dir / f"perf_{group_name}.stderr.txt"
            group_stdout = bench_dir / f"perf_{group_name}.stdout.txt"
            perf_cmd = [
                perf_binary, "stat", "-x,", "-o", str(group_out),
                "-e", ",".join(events),
                str(spec.normal_exe), *spec.args,
            ]
            with group_stdout.open("w", encoding="utf-8") as perf_stdout, group_stderr.open("w", encoding="utf-8") as perf_stderr:
                proc = subprocess.run(perf_cmd, cwd=str(MACRO_BENCH_ROOT), env=base_env, stdout=perf_stdout, stderr=perf_stderr, timeout=3600)
            perf_codes[f"perf_{group_name}"] = proc.returncode
            if group_out.exists():
                merged_perf_lines.extend(group_out.read_text(errors="replace").splitlines())
            if group_stderr.exists():
                text = group_stderr.read_text(errors="replace").strip()
                if text:
                    merged_perf_stderr.append(f"[{group_name}] {text}")
        paths["perf_out"].write_text("\n".join(merged_perf_lines) + "\n")
        paths["perf_stderr"].write_text("\n".join(merged_perf_stderr))
    (bench_dir / "returncodes.json").write_text(json.dumps({
        "normal": normal_code,
        "memprof": memprof_code,
        **perf_codes,
    }, indent=2))
    return paths


def new_empty_record() -> Dict[str, object]:
    return {col: "" for col in CSV_COLUMNS}


def build_record(spec: BenchmarkSpec) -> Tuple[Dict[str, object], Dict[str, Dict[str, str]]]:
    record = new_empty_record()
    record["benchmark"] = spec.name
    record["sample_rate"] = SAMPLE_RATE
    availability: Dict[str, Dict[str, str]] = {}

    if not spec.normal_exe.exists() or not spec.memprof_exe.exists():
        reason = "normal or memprof executable not found in macro-benches _build-cdf_pipeline tree"
        record["run_status"] = "missing_executable"
        record["perf_reason"] = reason
        record["memtrace_reason"] = reason
        for col in CSV_COLUMNS:
            if col not in {"benchmark", "run_status", "sample_rate", "perf_reason", "memtrace_reason"}:
                availability[col] = {"status": "unavailable", "reason": reason}
        return record, availability

    paths = run_benchmark(spec)
    time_stats = parse_time_v(paths["time_v"])
    perf_status, perf_reason, perf_stats, perf_missing = parse_perf_output(paths["perf_out"], paths["perf_stderr"])
    cdf = parse_memtrace_cdf(paths["memprof_stdout"])
    hist = histogram_from_cdf(cdf)

    record["run_status"] = "ok"
    record["perf_status"] = perf_status
    record["perf_reason"] = perf_reason
    record["memtrace_profile_scope"] = "sampled major allocations only"
    record["memtrace_reason"] = (
        "benchmark-specific memprof wrappers emit only a sampled major-allocation CDF at exit; "
        "they do not expose raw event, callsite, lifetime, or per-domain streams"
    )

    record.update({k: v for k, v in time_stats.items() if k in record})

    record["cpu_migrations"] = perf_stats.get("cpu-migrations", "")
    record["task_clock"] = perf_stats.get("task-clock", "")
    record["cycles"] = perf_stats.get("cycles", "")
    record["instructions"] = perf_stats.get("instructions", "")
    record["branches"] = perf_stats.get("branches", "")
    record["branch_misses"] = perf_stats.get("branch-misses", "")
    record["cache_references"] = perf_stats.get("cache-references", "")
    record["cache_misses"] = perf_stats.get("cache-misses", "")
    record["L1_dcache_loads"] = perf_stats.get("L1-dcache-loads", "")
    record["L1_dcache_load_misses"] = perf_stats.get("L1-dcache-load-misses", "")
    record["LLC_loads"] = perf_stats.get("LLC-loads", "")
    record["LLC_load_misses"] = perf_stats.get("LLC-load-misses", "")
    record["dTLB_loads"] = perf_stats.get("dTLB-loads", "")
    record["dTLB_load_misses"] = perf_stats.get("dTLB-load-misses", "")

    record["ipc"] = safe_div(record["instructions"], record["cycles"])
    record["cpi"] = safe_div(record["cycles"], record["instructions"])
    record["branch_miss_rate"] = safe_div(record["branch_misses"], record["branches"])
    record["cache_miss_rate"] = safe_div(record["cache_misses"], record["cache_references"])
    record["L1_miss_rate"] = safe_div(record["L1_dcache_load_misses"], record["L1_dcache_loads"])
    record["LLC_miss_rate"] = safe_div(record["LLC_load_misses"], record["LLC_loads"])
    record["dTLB_miss_rate"] = safe_div(record["dTLB_load_misses"], record["dTLB_loads"])
    record["faults_per_second"] = safe_div(record["page_faults_total"], record["wall_time_seconds"])
    record["cycles_per_second"] = safe_div(record["cycles"], record["wall_time_seconds"])
    record["instructions_per_second"] = safe_div(record["instructions"], record["wall_time_seconds"])

    record["allocation_cdf"] = json.dumps(cdf, sort_keys=True)
    record["allocation_pdf_or_histogram"] = json.dumps(hist, sort_keys=True)
    record["mean_allocation_size"] = approx_mean_from_hist(hist)
    record["median_allocation_size"] = percentile_from_cdf(cdf, 50.0)
    record["p90_allocation_size"] = percentile_from_cdf(cdf, 90.0)
    record["p95_allocation_size"] = percentile_from_cdf(cdf, 95.0)
    record["p99_allocation_size"] = percentile_from_cdf(cdf, 99.0)
    record["fraction_le_16B"] = cdf_at_or_before(cdf, 16)
    record["fraction_le_32B"] = cdf_at_or_before(cdf, 32)
    record["fraction_le_64B"] = cdf_at_or_before(cdf, 64)
    record["fraction_gt_4KB"] = subtract_from_100(cdf_at_or_before(cdf, 4096))
    record["fraction_gt_64KB"] = subtract_from_100(cdf_at_or_before(cdf, 65536))

    for col in CSV_COLUMNS:
        if col in {"benchmark", "run_status", "sample_rate", "perf_status", "perf_reason", "memtrace_reason", "memtrace_profile_scope"}:
            continue
        value = record.get(col, "")
        if value not in ("", None):
            availability[col] = {"status": "ok", "reason": ""}
        elif col in PERF_METRICS:
            event_name = next((event for event, column in PERF_EVENT_TO_COLUMN.items() if column == col), None)
            reason = perf_reason or "perf did not provide this event"
            if event_name and event_name in perf_missing:
                reason = perf_missing[event_name]
            availability[col] = {"status": "unavailable", "reason": reason}
        else:
            availability[col] = {"status": "unavailable", "reason": "collector did not obtain a value"}

    for metric, reason in MEMTRACE_UNAVAILABLE_REASONS.items():
        availability.setdefault(metric, {"status": "unavailable", "reason": reason})

    if not cdf:
        record["run_status"] = "memtrace_missing"
        availability["allocation_cdf"] = {"status": "unavailable", "reason": "memprof executable did not print sampled CDF lines"}
        availability["allocation_pdf_or_histogram"] = {"status": "unavailable", "reason": "memprof executable did not print sampled CDF lines"}

    return record, availability


def main() -> None:
    reset_output_dirs()
    rows: List[Dict[str, object]] = []
    availability_root: Dict[str, Dict[str, Dict[str, str]]] = {}

    for spec in SPECS:
        record, availability = build_record(spec)
        rows.append(record)
        availability_root[spec.name] = availability
        (JSON_DIR / f"{spec.name}.json").write_text(json.dumps({"values": record, "availability": availability}, indent=2))

    with MASTER_CSV.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    SUMMARY_JSON.write_text(json.dumps({
        "macro_bench_root": str(MACRO_BENCH_ROOT),
        "build_dir": str(BUILD_DIR),
        "sample_rate": SAMPLE_RATE,
        "benchmarks_attempted": [spec.name for spec in SPECS],
        "master_csv": str(MASTER_CSV),
        "json_dir": str(JSON_DIR),
        "availability_report": str(AVAILABILITY_JSON),
    }, indent=2))
    AVAILABILITY_JSON.write_text(json.dumps(availability_root, indent=2))


if __name__ == "__main__":
    main()
