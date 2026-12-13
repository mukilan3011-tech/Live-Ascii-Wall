"""Desktop integration backends for ASCII Live Wallpaper."""

from .base import (
    BackendCommandError,
    BackendError,
    BackendStatus,
    BackendUnsupportedError,
    BackupMissingError,
    DesktopBackend,
    RestorationError,
)
from .plasma6 import Plasma6Backend

__all__ = [
    "BackendCommandError",
    "BackendError",
    "BackendStatus",
    "BackendUnsupportedError",
    "BackupMissingError",
    "DesktopBackend",
    "Plasma6Backend",
    "RestorationError",
]
