# File: src/pycognition/runtime/paths.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Runtime environment detection and AppData storage isolation for frozen desktop builds.
# DE: Laufzeitumgebungserkennung und AppData-Speicherisolation für kompilierte Desktop-Builds.

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class RuntimeEnvironment(str, Enum):
    """Execution mode distinguishing source development from frozen binary bundles."""

    DEVELOPMENT = "development"
    FROZEN_BUNDLE = "frozen_bundle"


@dataclass(frozen=True, slots=True)
class RuntimeStorageLayout:
    """Resolved read-only bundle paths and writable per-user application directories."""

    app_name: str
    environment: RuntimeEnvironment
    bundle_root: Path
    data_root: Path
    db_dir: Path
    cache_dir: Path
    skills_registry_dir: Path
    logs_dir: Path
    config_dir: Path
    exports_dir: Path

    def db_file(self, filename: str) -> Path:
        """Resolve a SQLite database file path inside the writable db_dir."""
        return self.db_dir / filename

    def cache_file(self, filename: str) -> Path:
        """Resolve a cache file path inside the writable cache_dir."""
        return self.cache_dir / filename

    def config_file(self, filename: str) -> Path:
        """Resolve a user-editable configuration file path inside config_dir."""
        return self.config_dir / filename

    def log_file(self, filename: str) -> Path:
        """Resolve a log file path inside logs_dir."""
        return self.logs_dir / filename


class RuntimeStorageManager:
    """Separates read-only packaged assets from writable %LOCALAPPDATA% user directories."""

    def __init__(
        self,
        app_name: str,
        *,
        dev_bundle_root: str | Path | None = None,
        override_data_root: str | Path | None = None,
        env_override_var: str | None = None,
    ) -> None:
        clean_name = app_name.strip()
        if not clean_name:
            raise ValueError("app_name must be a non-empty string.")
        self._app_name = clean_name
        self._dev_bundle_root = Path(dev_bundle_root).resolve() if dev_bundle_root else None
        self._override_data_root = Path(override_data_root).resolve() if override_data_root else None
        self._env_override_var = env_override_var

    @staticmethod
    def detect_environment() -> RuntimeEnvironment:
        """Detect whether Python is running inside a frozen bundle (e.g. PyInstaller)."""
        if getattr(sys, "frozen", False):
            return RuntimeEnvironment.FROZEN_BUNDLE
        return RuntimeEnvironment.DEVELOPMENT

    def resolve_bundle_root(self) -> Path:
        """Resolve read-only application root directory containing bundled default assets."""
        if self.detect_environment() == RuntimeEnvironment.FROZEN_BUNDLE:
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                return Path(str(meipass)).resolve()
            return Path(sys.executable).resolve().parent

        if self._dev_bundle_root is not None:
            return self._dev_bundle_root
        return Path.cwd().resolve()

    def resolve_data_root(self) -> Path:
        """Resolve writable user-specific data root (%LOCALAPPDATA%\\<app_name> on Windows)."""
        if self._override_data_root is not None:
            return self._override_data_root

        if self._env_override_var:
            env_path = os.environ.get(self._env_override_var, "").strip()
            if env_path:
                return Path(env_path).expanduser().resolve()

        if os.name == "nt":
            local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
            if local_app_data:
                return (Path(local_app_data) / self._app_name).resolve()
            return (Path.home() / "AppData" / "Local" / self._app_name).resolve()

        if sys.platform == "darwin":
            return (Path.home() / "Library" / "Application Support" / self._app_name).resolve()

        xdg_data = os.environ.get("XDG_DATA_HOME", "").strip()
        if xdg_data:
            return (Path(xdg_data) / self._app_name).resolve()
        return (Path.home() / ".local" / "share" / self._app_name).resolve()

    def ensure_layout(self) -> RuntimeStorageLayout:
        """Create all required writable user directories and return the resolved layout."""
        env = self.detect_environment()
        bundle_root = self.resolve_bundle_root()
        data_root = self.resolve_data_root()

        db_dir = data_root / "db"
        cache_dir = data_root / "cache"
        skills_registry_dir = data_root / "skills_registry"
        logs_dir = data_root / "logs"
        config_dir = data_root / "config"
        exports_dir = data_root / "exports"

        for directory in (
            data_root,
            db_dir,
            cache_dir,
            skills_registry_dir,
            logs_dir,
            config_dir,
            exports_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

        return RuntimeStorageLayout(
            app_name=self._app_name,
            environment=env,
            bundle_root=bundle_root,
            data_root=data_root,
            db_dir=db_dir,
            cache_dir=cache_dir,
            skills_registry_dir=skills_registry_dir,
            logs_dir=logs_dir,
            config_dir=config_dir,
            exports_dir=exports_dir,
        )
