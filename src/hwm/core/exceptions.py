"""Core exceptions for the HWM."""

class HWMError(Exception):
    """Base exception for all HWM errors."""
    pass

class CollectorError(HWMError):
    """Raised when a specific component fails to collect data."""
    pass

class HardwareOfflineError(HWMError):
    """Raised when expected hardware is physically missing or offline."""
    pass

class LockAcquisitionError(HWMError):
    """Raised when a concurrent check is already running."""
    pass
