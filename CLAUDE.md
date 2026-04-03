# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Hardware health monitor for a Kubuntu 24.04 workstation (Ryzen 9 9900X, 2x RTX 3090, 48GB DDR5, NVMe SSD). Pure Python 3.12+, standard library only. Collects telemetry via nvidia-smi, lm-sensors, smartctl, and journalctl, then stores structured JSONL logs with threshold-based alerting.

## Running Commands

```bash
python -m hwm daily          # Fast check: GPU/CPU/RAM/GPU-count (~10s)
python -m hwm weekly         # Full check: + storage + SSD SMART + journal queries (~30s)
python -m hwm monthly        # Exhaustive: + gpu_burn + baseline/trends (~15-20m)
python -m hwm process        # Regenerate logs/processed/ from raw logs
python -m hwm summary        # Print latest health summary
python -m hwm prune          # Delete old logs based on retention policy
python migrate.py            # Migrate legacy hw_health.jsonl into new structure
```

Weekly/monthly checks require sudoers for `smartctl` and `journalctl`.

### Monthly gpu_burn execution

```bash
ls -l ~/gpu-burn/gpu_burn
python3 -m hwm monthly
python3 -m hwm process
```

Expected: monthly output includes `GPU BURN status passed` when successful.

## Architecture

The source is a modular architecture located in **`src/hwm/`** and runs purely on the standard Python 3.12+ library:
- **`core/`**: Pipeline orchestration with strict explicit file locks (`fcntl`) and output generation.
- **`collectors/`**: Isolated scripts (`nvidia.py`, `storage.py`, `system.py`) that run commands and map outputs to native JSON structures with `status` and `error` states.
- **`analyzers/`**: The logic layer (e.g., `alerts.py`) driving warnings and critical threshold checks.
- **`config.py`**: The definitive single source of truth for thresholds, paths, and metadata.

`hwm/__main__.py` dynamically binds `src/hwm` to `sys.path` to seamlessly execute `cli.py` via `python -m hwm`.

## Key Conventions

- All timestamps are UTC ISO 8601 (`datetime.now(timezone.utc).isoformat(timespec="seconds")`).
- Collectors return `None` for unparseable values, never raise.
- Alert dicts have stable keys: `level`, `component`, `metric`, `value`, `threshold`, `note`.
- The `check_type` field in log entries is always one of: `daily`, `weekly`, `monthly`.
- Raw log policy is period-based and single-row: daily=one row/day, weekly=one row/week, monthly=one row/year.
- GPU0 is on the secondary PSU with displays attached; GPU1 is on the main PSU, compute-only. This affects thermal baselines and PSU-loss detection.

## Hardware-Specific Context

- GPU thresholds are asymmetric: GPU0 runs hotter (display-attached, secondary PSU).
- `JOURNAL_NOISE_RE` in config.py filters known-cosmetic kernel errors (RDSEED, EVIOCSKEYCODE, etc.).
- SSD TBW parsing handles both European (`2,61`) and US (`2.61`) locale formats.
- Consumer RTX 3090 ECC fields return `[N/A]` — this is expected and handled.
