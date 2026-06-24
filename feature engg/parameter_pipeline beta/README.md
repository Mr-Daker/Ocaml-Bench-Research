# Macro-benchmark parameter pipeline

This pipeline runs the currently working macro benchmarks from
`D:/Docs/Project/macro-benches` and collects:

- process and resource metrics from `/usr/bin/time -v`
- hardware counter metrics from `perf stat` when available
- sampled major-allocation CDF metrics from the `*_memprof.exe` benchmark variants

The runner auto-detects a usable `perf` binary. On this WSL setup,
`/usr/bin/perf` is only a kernel-version wrapper and fails for
`6.6.87.2-microsoft-standard-WSL2`, so the pipeline falls back to the installed
`/usr/lib/linux-tools-*/perf` binary.

Perf counters are collected in small groups instead of one huge event list.
This is necessary because WSL can count core events, L1 data-cache events, and
dTLB events separately, but may leave some events as `<not counted>` if too many
are requested together.

Outputs are written under [output](D:/Docs/Project/ocaml/parameter_pipeline/output):

- `master_metrics.csv`: one row per benchmark with all collected values
- `summary.json`: high-level run summary
- `availability_report.json`: exact per-metric reasons for unavailable values
- `json/<benchmark>.json`: full record for each benchmark
- `raw/<benchmark>/...`: captured stdout/stderr and collector logs

## Important interpretation note

The current macro-benchmark `*_memprof.exe` programs do **not** emit a full raw
memtrace event stream. They install a `Gc.Memprof` tracker and only print a
sampled major-allocation CDF at process exit.

In practice this means the pipeline can derive:

- allocation CDF
- allocation histogram
- allocation percentiles
- coarse size fractions such as `<=16B` and `>4KB`

but it **cannot** derive, from the current benchmark output alone:

- object identities
- timestamps per event
- lifetime distributions
- live-set curves
- callsite hot spots
- per-domain allocation share

The availability report records these reasons explicitly instead of leaving
unexplained blanks.

## Current WSL perf limitation

In the current environment, `LLC-loads` and `LLC-load-misses` are reported by
perf as `<not supported>`. The corresponding CSV columns remain empty, and the
availability report records:

```text
perf reports this event is not supported on this machine
```

The rest of the perf-backed columns are populated, including cycles,
instructions, branches, branch misses, cache references, cache misses, L1 data
cache loads/misses, dTLB loads/misses, IPC, CPI, and miss rates.

## Run

From WSL:

```bash
python3 /mnt/d/Docs/Project/ocaml/parameter_pipeline/run_parameter_pipeline_wsl.py
```

From Codex, the same runner is invoked with a top-level:

```powershell
wsl -e bash -lc "python3 /mnt/d/Docs/Project/ocaml/parameter_pipeline/run_parameter_pipeline_wsl.py"
```

The WSL-native entrypoint is the supported runner in this environment.

## Benchmarks currently wired

- `decompress`
- `eio`
- `irmin`
- `liq-video-frames`
- `liquidsoap-lang`
- `owl`
- `sedlex`
- `yojson`
- `zarith`
