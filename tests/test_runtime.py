# File: tests/test_runtime.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Unit tests for pycognition.runtime desktop storage isolation and frozen bundle detection.
# DE: Komponententests für pycognition.runtime Speicherisolation und Frozen-Bundle-Erkennung.

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from pycognition.runtime import (
    RuntimeEnvironment,
    RuntimeStorageManager,
)


def test_runtime_storage_manager_provisions_isolated_directories(tmp_path: Path) -> None:
    bundle_dir = tmp_path / "bundle"
    bundle_dir.mkdir()
    data_dir = tmp_path / "LocalAppData" / "KleinanzeigenScout"

    manager = RuntimeStorageManager(
        "KleinanzeigenScout",
        dev_bundle_root=bundle_dir,
        override_data_root=data_dir,
    )
    layout = manager.ensure_layout()

    assert layout.environment == RuntimeEnvironment.DEVELOPMENT
    assert layout.bundle_root == bundle_dir.resolve()
    assert layout.data_root == data_dir.resolve()
    assert layout.db_dir.is_dir()
    assert layout.cache_dir.is_dir()
    assert layout.skills_registry_dir.is_dir()
    assert layout.logs_dir.is_dir()
    assert layout.config_dir.is_dir()
    assert layout.exports_dir.is_dir()
    assert layout.db_file("scout.sqlite") == data_dir.resolve() / "db" / "scout.sqlite"


def test_runtime_storage_manager_detects_pyinstaller_frozen_bundle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_meipass = tmp_path / "_MEI12345"
    fake_meipass.mkdir()
    fake_local_appdata = tmp_path / "UserLocalAppData"

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(fake_meipass), raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(fake_local_appdata))

    manager = RuntimeStorageManager("KleinanzeigenScout")
    layout = manager.ensure_layout()

    assert layout.environment == RuntimeEnvironment.FROZEN_BUNDLE
    assert layout.bundle_root == fake_meipass.resolve()
    if sys.platform.startswith("win"):
        assert layout.data_root == (fake_local_appdata / "KleinanzeigenScout").resolve()
