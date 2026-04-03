# HW Management — Hardware Health Monitor

Structured, layered hardware health monitoring for sterry's Kubuntu workstation.
Three check tiers (daily/weekly/monthly), organized raw logs, and processed summaries for downstream integration.

---

## Workstation Spec (March 2026)

| Component | Detail |
|-----------|--------|
| OS | Kubuntu 24.04 LTS |
| CPU | AMD Ryzen 9 9900X (24 threads) |
| GPU0 | Gigabyte RTX 3090 24GB (display-attached, secondary PSU) |
| GPU1 | Gigabyte RTX 3090 24GB (compute-only, main PSU) |
| RAM | 48 GB Corsair DDR5 6000 MHz (2x24 GB) |
| SSD | WD Black SN7100 1TB NVMe |
| Power | 2x Corsair HX1200 Platinum + sync cable, GPUs capped at 325W |

---

## Repository Layout

```
HW-management/
├── src/
│   └── hwm/                  # Modular standard library application
│       ├── __init__.py
│       ├── cli.py            # Argparse commands and orchestration
│       ├── config.py         # Thresholds, baselines, defaults
│       ├── display.py        # Terminal beautifier and JSON formatter
│       ├── core/             # Pipeline runtime, processor, exceptions
│       ├── collectors/       # nvidia, storage, system drivers
│       └── analyzers/        # Contextual logic and threshold alerts
├── hwm/
│   ├── __init__.py
│   └── __main__.py             # Compatibility entrypoint for python -m hwm
├── logs/
│   ├── raw/{daily,weekly,monthly}/period-key.jsonl
│   └── processed/{daily,weekly,monthly}/period-key.jsonl
├── migrate.py                  # One-shot migration from legacy hw_health.jsonl
└── README.md
```

### File Responsibilities

| File / Component | Purpose |
|------|---------|
| `config.py` | Single source of truth for thresholds, baselines, paths, retention periods |
| `collectors/` | Isolated drivers wrapper around system tools turning raw output into native JSON dict structures. Converts all parse errors into valid `error` alert states. |
| `analyzers/` | `alerts.py` cross-references data arrays against strict logic and GPU/SSD asymmetry contexts to output exact critical limits. |
| `core/pipeline.py` | Strict thread locks via `fcntl` and isolated read/writes for dated JSONL sets and pruning operations. |
| `core/processor.py` | Highly idempotent log aggregator mapping inputs into stateless `health_summary.json` targets. |
| `display.py` | Formats arrays directly into terminal UI, handles formatting missing components and ML model tests. |
| `cli.py`    | Orchestrator executing the collectors seamlessly against Daily/Weekly/Monthly parameters. |

---

## Check Layers

### Daily — fast critical telemetry (~10s)
- GPU: temps, fans, power, throttling flags, VRAM, utilization
- CPU: Tctl, VRM, DDR5 temps, load averages
- RAM: usage + swap
- System: GPU count (PSU/sync cable canary)
- **Skips**: SSD SMART (sudo/slow), journal queries (slow)

### Weekly — full diagnostics (~30s)
- Everything from daily PLUS:
- Storage/filesystem capacity + inode usage (`/` and `/home`)
- SSD: full SMART data (health, temp, wear, TBW, unsafe shutdowns, media errors)
- System: Xid errors, PCIe AER, kernel errors, boot count, Vast.ai, Docker

### Monthly — exhaustive + trends + long GPU burn (~15-20 min)
- Everything from weekly PLUS:
- Long `gpu_burn` stability test from `~/gpu-burn` (default 900s)
- Tagged as baseline
- Trend calculations vs previous monthly:
  - SSD TBW delta + write rate (TB/day)
  - SSD wear delta
  - Unsafe shutdown delta
  - Boot count delta

### Running monthly (with gpu_burn)
Use this flow from the project root:

```bash
# 1) Confirm binary exists and is executable
ls -l ~/gpu-burn/gpu_burn

# 2) Run monthly check
python3 -m hwm monthly

# 3) Rebuild processed outputs (optional but recommended)
python3 -m hwm process
```

Expected outcomes:
- `GPU BURN status passed` in terminal output when stress test completes successfully.
- Raw monthly period file updated: `logs/raw/monthly/YYYY.jsonl`.
- Exit codes: `0` clean, `1` warnings, `2` critical.

---

## CLI Commands

All commands run from the project root:

```bash
python -m hwm daily          # Run daily check
python -m hwm weekly         # Run weekly check
python -m hwm monthly        # Run monthly check
python -m hwm process        # Generate processed outputs from raw logs
python -m hwm summary        # Display latest health summary
python -m hwm prune          # Delete old logs based on retention policy
python -m hwm beautify {check_type}  # Print a stylized, cleanly formatted terminal output
```

**Locking:** Execution collision is protected via explicit `fcntl.flock` locks. If the system executes a `-m hwm daily` while a long-running `-m hwm monthly` burn test runs, the daily command will gracefully cancel instead of overlapping and creating overlapping threshold panics.

Exit codes: `0` = clean, `1` = warnings, `2` = critical alerts.
Critical alerts also trigger a write to `/tmp/hwm_alert.txt` and a desktop notification via `notify-send` (if `$DISPLAY` is set).

---

## Logging Pipeline

### Raw Logs
Each check writes one JSON row for the period file:
```
logs/raw/daily/YYYY-MM-DD.jsonl      # one row/day
logs/raw/weekly/YYYY-Www.jsonl       # one row/week
logs/raw/monthly/YYYY.jsonl          # one row/year
```
If rerun in the same period, the row is replaced by the newest snapshot.

### Processed Outputs
`python -m hwm process` generates:

- **`logs/processed/{check_type}/period-key.jsonl`** — one summarized row per period
- **`logs/processed/latest_snapshot.json`** — Most recent entry from any check type
- **`logs/processed/health_summary.json`** — Latest status and alert counts

Processing is idempotent — same raw logs always produce the same outputs. Safe to run repeatedly.

### Retention Policy

| Check Type | Raw Log Retention |
|------------|-------------------|
| Daily | 30 days |
| Weekly | 90 days |
| Monthly | 365 days |

Retention is manually enforced by running `python -m hwm prune`. Processed outputs are always overwritten (latest state only).

---

## Data Schema

The log outputs strictly follow a **JSON Lines (`.jsonl`) format**. This adheres to a database paradigm where the keys act as columns and **every single run is appended as a flat, single-line JSON string (row)** mapping to independent schemas based on the target `check_type`. All timestamps are UTC ISO 8601.

### Flat JSONL Paradigm Example (Daily Row)
```jsonl
{"timestamp": "2026-03-28T20:14:03+00:00", "check_type": "daily", "hostname": "sterrys-workstation", "gpu": [{"index": 0, "name": "NVIDIA GeForce RTX 3090", "temp_c": 47.0, "fan_pct": 0.0, "util_gpu_pct": 28.0, "vram_used_mib": 1383.0, "power_w": 62.19}], "cpu": {"tctl_c": 46.6, "vrm_c": 58.0, "ddr5_temps_c": [48.8, 49.0], "load_1m": 0.41, "load_5m": 0.78, "load_15m": 0.9}, "ram": {"total_mib": 47297, "used_mib": 13644, "swap_used_mib": 376}, "system": {"gpu_count": 2}, "alerts": []}
```

*(For visual readability, the following expanded schemas illustrate the nested hierarchies.)*

### Weekly Payload Additions
Includes storage, SSD arrays, and Journal error metrics.
```json
{
  "storage": {
     "root": {"mount": "/", "used_pct": 25.0, "inode_used_pct": 3.0, "avail_mib": 676039},
     "home": {"mount": "/home", "used_pct": 25.0, "inode_used_pct": 3.0, "avail_mib": 676039}
  },
  "ssd": {"health": "PASSED", "temp_c": 43, "tbw_tb": 2.62, "critical_warning": "0x00", "media_errors": 0},
  "system": {"gpu_count": 2, "xid_errors": [], "pcie_aer_errors": [], "total_boots": 45}
}
```

### Monthly Payload Additions & ML Context
Includes validation metrics like `trends`, explicit `gpu_burn` hardware loops, and ML workflow benchmarks nested under `model_metrics`. 

**The `model_metrics` structure acts as a dynamic columnar database integration.** External scripts running parallel ML tests can inject data into the `model_metrics` dictionary, and the internal key-value pairs act as dynamic columns evaluated by the system.

```json
{
  "gpu_burn": {"status": "passed"},
  "baseline": true,
  "trends": {
    "days_since_last": 30.1,
    "ssd_tbw_delta_tb": 0.12,
    "boot_count_delta": 4
  },
  "model_metrics": {
    "llama3_run": {"latency_ms": 145.2, "vram_utilization_pct": 98.1, "status": "PASSED"},
    "stable_diff_run": {"throughput": 42.5, "status": "PASSED"}
  }
}
```

---

## Alert Thresholds

| Component | Warn | Critical |
|-----------|------|----------|
| GPU0 temp | 83°C | 87°C |
| GPU1 temp | 76°C | 80°C |
| GPU fan | 85% | — |
| CPU Tctl | 80°C | 85°C |
| VRM | 85°C | 95°C |
| DDR5 DIMM | 53°C | 55°C |
| SSD temp | 60°C | 70°C |
| SSD spare | <50% | — |
| Swap | >4096 MiB | — |
| GPU count | — | <2 |

Additional triggers: HW thermal slowdown (critical), SSD media errors >0 (critical), SSD critical warning not 0x00 (critical), Xid codes 79/48/63/94/95 (critical), unsafe shutdown delta >0 (warn), PCIe AER errors (warn).

---

## Baseline Snapshot (Healthy Reference)

| Component | Baseline Value |
|-----------|----------------|
| GPU0 idle temp | ~47-49°C |
| GPU1 idle temp | ~29-34°C |
| GPU0 load temp | ~77-80°C (325W) |
| GPU1 load temp | ~69-70°C (325W) |
| CPU idle Tctl | ~46°C |
| SSD wear | 0% used, ~2.6 TB written |
| RAM used | ~14GB / 48GB |

---

## Prerequisites

```bash
sudo apt install -y smartmontools lm-sensors pciutils
```

Sudoers (add via `sudo visudo`):
```
sterry ALL=(ALL) NOPASSWD: /usr/sbin/smartctl, /usr/bin/journalctl
```

---

## Migration from Legacy Script

If a legacy `hw_health.jsonl` exists, migrate its data into the new log structure:

```bash
python migrate.py
```

This maps: `quick` -> daily, `full` -> weekly, `baseline` -> monthly.
Safe to run multiple times (skips duplicates by timestamp).

---

## Systemd Automation

### Daily timer (every 6 hours)
`/etc/systemd/system/hwm-daily.service`:
```ini
[Unit]
Description=HWM daily health check

[Service]
Type=oneshot
User=sterry
WorkingDirectory=/home/sterry/Desktop/XCGradient/HW-management
ExecStart=/usr/bin/python3 -m hwm daily
Nice=10
```

`/etc/systemd/system/hwm-daily.timer`:
```ini
[Unit]
Description=HWM daily check every 6 hours

[Timer]
OnBootSec=3min
OnUnitActiveSec=6h
Persistent=true

[Install]
WantedBy=timers.target
```

### Weekly timer (Sunday 09:00)
`/etc/systemd/system/hwm-weekly.timer`:
```ini
[Timer]
OnCalendar=Sun *-*-* 09:00:00
Persistent=true

[Install]
WantedBy=timers.target
```

### Monthly timer (1st of month 10:00)
`/etc/systemd/system/hwm-monthly.timer`:
```ini
[Timer]
OnCalendar=*-*-01 10:00:00
Persistent=true

[Install]
WantedBy=timers.target
```

Enable:
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now hwm-daily.timer hwm-weekly.timer hwm-monthly.timer
```

---

## Known Quirks (Expected / Ignore)

| Symptom | Reason |
|---------|--------|
| CPU fan shows 0 RPM | Thermalright tach not read by ASUS EC |
| GPU ECC fields show N/A | Consumer RTX 3090 — no ECC telemetry |
| GPU PCIe Gen1 at idle | ASPM power save (jumps under load) |
| `T_Sensor: -62.0°C` | Disconnected board probe header |
| `Read Self-test Log failed` on SSD | WD SN7100 firmware limitation |

---

## Fast Triage Rules

- GPU >85°C at 325W: paste/fan/airflow issue
- CPU Tctl >85°C outside load: cooler contact or airflow
- SSD >70°C: airflow correction needed
- Active GPU HW thermal slowdown: immediate action
- Repeated Xid/AER errors: check risers, slot seating, sync cable, drivers

---

## Updating Baselines

When hardware changes (repaste, fan swap, airflow change):
1. Run `python -m hwm monthly` at known ambient conditions
2. Compare 3+ runs across different times of day
3. Update `BASELINES` and (only if justified) `THRESHOLDS` in `hwm/config.py`
4. Avoid lowering thresholds to suppress alerts — they are protection rails
