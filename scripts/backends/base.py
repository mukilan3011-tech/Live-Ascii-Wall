"""Abstract desktop backend interface and structured status/error types."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Sequence

from desktop_env import DesktopEnvInfo


class BackendError(RuntimeError):
    """Base exception for desktop wallpaper backend errors."""


class BackendUnsupportedError(BackendError):
    """Raised when a backend is unsupported or not yet implemented."""


class BackendCommandError(BackendError):
    """Raised when an underlying backend tool or helper process fails."""

    def __init__(self, message: str, *, returncode: int = 1, stderr: str = "") -> None:
        super().__init__(message)
        self.returncode = returncode
        self.stderr = stderr


class BackupMissingError(BackendError):
    """Raised when wallpaper restoration is requested without a saved backup."""


class RestorationError(BackendError):
    """Raised when wallpaper restoration or verification fails."""


@dataclass
class BackendStatus:
    backend: str
    active: bool
    running: bool
    paused: bool
    verified: bool
    screens: list[dict[str, Any]] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class DesktopBackend(ABC):
    """Contract for all desktop environment wallpaper backends."""

    name: str = ""

    @abstractmethod
    def is_supported(self, env_info: DesktopEnvInfo) -> tuple[bool, str]:
        """Return (supported, reason) for the given detected desktop environment."""

    @abstractmethod
    def backup_previous(self, state_file: Path | None = None) -> None:
        """Persist existing wallpaper configuration before activating ASCII wallpaper."""

    @abstractmethod
    def restore_previous(self, state_file: Path | None = None) -> None:
        """Restore the previously saved wallpaper configuration."""

    @abstractmethod
    def start(
        self,
        *,
        video_path: str | None = None,
        restart: bool = False,
        extra_args: Sequence[str] = (),
        state_file: Path | None = None,
    ) -> None:
        """Backup (if needed) and activate the ASCII wallpaper."""

    @abstractmethod
    def stop(self, *, state_file: Path | None = None) -> None:
        """Stop the ASCII wallpaper and restore the previous wallpaper."""

    @abstractmethod
    def restart(
        self,
        *,
        video_path: str | None = None,
        extra_args: Sequence[str] = (),
        state_file: Path | None = None,
    ) -> None:
        """Restart the ASCII wallpaper cleanly."""

    @abstractmethod
    def status(self) -> dict[str, Any]:
        """Return structured runtime status dictionary."""

    @abstractmethod
    def validate_restoration(self, state_file: Path | None = None) -> bool:
        """Verify live desktop state matches the saved previous wallpaper backup."""

    @abstractmethod
    def autostart_status(self) -> dict[str, Any]:
        """Return structured login-persistence / autostart status dictionary."""

    def autostart_enable(self) -> tuple[bool, str]:
        """Enable login persistence if independent autostart is supported."""
        raise BackendUnsupportedError(f"Autostart enable is not supported for backend '{self.name}'.")

    def autostart_disable(self) -> tuple[bool, str]:
        """Disable login persistence if independent autostart is supported."""
        raise BackendUnsupportedError(f"Autostart disable is not supported for backend '{self.name}'.")
