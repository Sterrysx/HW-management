"""Configuration, thresholds, and static definitions for the HWM."""

import re
from pathlib import Path

# Path resolution from src/hwm/config.py -> HW-management/
BASE_DIR = Path(__file__).resolve().parent.parent.parent
LOGS_DIR = BASE_DIR / "logs"
RAW_DIR = LOGS_DIR / "raw"
PROCESSED_DIR = LOGS_DIR / "processed"

CHECK_TYPES = ("daily", "weekly", "monthly")

THRESHOLDS = {
    "gpu0_temp_warn_c": 83,
    "gpu0_temp_crit_c": 87,
    "gpu1_temp_warn_c": 76,
    "gpu1_temp_crit_c": 80,
    "gpu_fan_warn_pct": 85,
    "cpu_tctl_warn_c": 80,
    "cpu_tctl_crit_c": 85,
    "vrm_warn_c": 85,
    "vrm_crit_c": 95,
    "ddr5_warn_c": 53,
    "ddr5_crit_c": 55,
    "swap_warn_mib": 4096,
    "ssd_temp_warn_c": 60,
    "ssd_temp_crit_c": 70,
    "ssd_spare_warn_pct": 50,
    "gpu_count_expected": 2,
    "fs_used_warn_pct": 85,
    "fs_used_crit_pct": 95,
    "inode_used_warn_pct": 85,
    "inode_used_crit_pct": 95,
    "thread_count": 24,
    "oom_kill_warn_count": 1,
    "disk_error_crit_count": 1,
}

GPU_BURN = {
    "enabled": True,
    "duration_s": 900,
    "timeout_buffer_s": 180,
    "workdir": Path.home() / "gpu-burn",
    "binary_name": "gpu_burn",
}

CPU_STRESS = {
    "enabled": True,
    "duration_s": 300,
    "timeout_buffer_s": 60,
}

RAM_STRESS = {
    "enabled": True,
    "duration_s": 300,
    "vm_workers": 2,
    "vm_bytes": "75%",
    "timeout_buffer_s": 60,
}

QUICK_SANITY = {
    "enabled": True,
    "duration_s": 20,
    "timeout_buffer_s": 30,
}

STRESS_COOLDOWN_S = 60

JOURNAL_NOISE_RE = re.compile(
    "|".join(
        [
            "RDSEED32 is broken",
            "EVIOCSKEYCODE",
            r"debugfs:.*already exists",
            r"bluetoothd.*sap",
            "qdbus",
            "dbus-send",
            "SMBus Host Controller",
        ]
    ),
    re.IGNORECASE,
)

JOURNAL_OOM_RE = re.compile(
    r"Out of memory.*[Kk]ill|oom[_-]kill|memory cgroup out of memory",
    re.IGNORECASE,
)

JOURNAL_DISK_ERROR_RE = re.compile(
    r"blk_update_request|Buffer I/O error on dev|I/O error, dev|EXT4-fs error|nvme.*I/O error",
    re.IGNORECASE,
)

JOURNAL_THERMAL_RE = re.compile(
    r"thermal_shutdown|cpu clock throttled|critical temperature|ACPI.*[Tt]hermal.*[Cc]ritical",
    re.IGNORECASE,
)

RETENTION_DAYS = {"daily": 30, "weekly": 90, "monthly": 365}

CRITICAL_XID_CODES = {79, 48, 63, 94, 95}

HARMFUL_THROTTLE_REASONS = {"hw_slowdown", "hw_thermal_slowdown", "hw_power_brake_slowdown"}

BASELINES = {
    "gpu0_idle_temp_c": 48.0,
    "gpu1_idle_temp_c": 32.0,
    "gpu0_load_temp_c": 79.0,
    "gpu1_load_temp_c": 70.0,
    "cpu_idle_tctl_c": 46.0,
    "ssd_wear_pct": 0,
    "ssd_tbw_tb": 2.6,
    "ram_used_gb": 14.0,
}
