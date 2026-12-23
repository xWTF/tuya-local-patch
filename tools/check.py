"""Test the distributed ZIP on a clean export without changing the checkout."""

import argparse
import io
import json
import socket
import subprocess
import sys
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
from types import FunctionType, ModuleType
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[1]


def windows_fixtures():
    # HA's Linux-only runner imports are unused by these tests. Bluetooth is mocked
    # by pytest-homeassistant, which expects the Linux-only attribute to exist.
    import habluetooth.util

    for name in ("fcntl", "resource"):
        sys.modules.setdefault(name, ModuleType(name))
    habluetooth.util.recover_adapter = None

    # Windows asyncio implements its wake-up pipe with a loopback socket pair.
    # Keep the original socket constructor for this pipe under pytest-socket.
    def bind(func):
        return FunctionType(
            func.__code__, dict(func.__globals__), func.__name__, func.__defaults__
        )

    socket.socket.accept = bind(socket.socket.accept)
    socket.socketpair = bind(socket.socketpair)


def check(version, full):
    if not all(n.isdecimal() for n in version.split(".")):
        raise ValueError("Expected a numeric release version")
    repo = ROOT / ".cache" / version
    output = ROOT / "dist" / version
    raw = subprocess.check_output(
        ["git", "archive", "--format=zip", "refs/tags/" + version], cwd=repo
    )
    with TemporaryDirectory() as tmp, chdir(tmp):
        with (
            ZipFile(io.BytesIO(raw)) as base,
            ZipFile(output / f"tuya-local-{version}-overlay.zip") as overlay,
        ):
            assert overlay.testzip() is None
            assert {p for p in overlay.namelist() if p.endswith(".py")} == {
                "custom_components/tuya_local/__init__.py",
                "custom_components/tuya_local/config_flow.py",
            }
            for path in ROOT.glob("devices/*/*.yaml"):
                assert (
                    overlay.read("custom_components/tuya_local/devices/" + path.name)
                    == path.read_bytes()
                )
            base.extractall()
            overlay.extractall()
        sys.path.insert(0, tmp)
        if sys.platform == "win32":
            windows_fixtures()
        from custom_components import tuya_local

        assert Path(tuya_local.__file__).resolve().is_relative_to(Path(tmp).resolve())
        assert (
            json.loads(Path("custom_components/tuya_local/manifest.json").read_bytes())[
                "version"
            ]
            == version
        )
        args = ["-c", "pyproject.toml", "-q", "--tb=short", str(ROOT / "tests")]
        args.extend(["tests"] if full else ["tests/test_translations.py"])
        return pytest.main(args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", nargs="?", default="2026.12.0")
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    sys.exit(check(args.version, args.full))
