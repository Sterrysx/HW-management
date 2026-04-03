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
}

GPU_BURN = {
    "enabled": True,
    "duration_s": 900,
    "timeout_buffer_s": 180,
    "workdir": Path.home() / "gpu-burn",
    "binary_name": "gpu_burn",
}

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

RETENTION_DAYS = {"daily": 30, "weekly": 90, "monthly": 365}

CRITICAL_XID_CODES = {79, 48, 63, 94, 95}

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
