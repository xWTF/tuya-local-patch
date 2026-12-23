# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml>=6", "jsonschema>=4"]
# ///
"""Build one HA overlay from an upstream release and local additions."""

import argparse
import io
import json
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = "custom_components/tuya_local/"
URL = "https://github.com/make-all/tuya-local.git"


def git(cwd, *args):
    return subprocess.check_output(["git", *args], cwd=cwd)


def merge(base, extra, path):
    for key, value in extra.items():
        if key not in base:
            base[key] = value
        elif isinstance(base[key], dict) and isinstance(value, dict):
            merge(base[key], value, f"{path}.{key}")
        elif base[key] != value:
            raise ValueError(f"Upstream conflict at {path}.{key}")


def localize(name, contents):
    doc = json.loads(contents)
    path = ROOT / "i18n" / Path(name).name
    if not path.exists():
        path = ROOT / "i18n/en.json"
    extra = json.loads(path.read_bytes())
    if path.name == "en.json" and not name.endswith("/en.json"):
        extra["options"]["step"]["select_type"]["data"]["type"] = doc["config"]["step"][
            "select_type"
        ]["data"]["type"]
    merge(doc, extra, name)
    return (json.dumps(doc, ensure_ascii=False, indent=4) + "\n").encode()


def profiles(archive):
    schema = json.loads(archive.read(COMPONENT + "devices/device_config_schema.json"))
    result = {}
    for path in sorted(ROOT.glob("devices/*/*.yaml")):
        name = COMPONENT + "devices/" + path.name
        if name in result or name in archive.namelist():
            raise ValueError(f"Device filename collision: {path}")
        data = path.read_bytes()
        profile = yaml.safe_load(data)
        jsonschema.validate(profile, schema)
        sample = json.loads(path.with_name("baseline.json").read_bytes())
        sample = {k: v for k, v in sample.get("dps", sample).items() if k.isdecimal()}
        dps = [dp for entity in profile["entities"] for dp in entity["dps"]]
        if not sample or set(sample) - {str(dp["id"]) for dp in dps}:
            raise ValueError(f"Missing DPs in {path}")
        for dp in dps:
            key = str(dp["id"])
            if key not in sample and dp.get("optional"):
                continue
            expected = {"boolean": bool, "integer": int, "string": str}.get(dp["type"])
            if key not in sample or (expected and type(sample[key]) is not expected):
                raise ValueError(f"{path}: DP {key} missing or wrong type")
        result[name] = data
        print(f"{path.stem}: {len(sample)} DPs")
    if not result:
        raise ValueError("No local devices")
    return result


def write_zip(path, files):
    with ZipFile(path, "w", ZIP_DEFLATED) as z:
        for name, data in sorted(files.items()):
            z.writestr(name, data)
    print(path)


def build(version):
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Expected release version YYYY.M.N")
    repo = ROOT / ".cache" / version
    repo.parent.mkdir(exist_ok=True)
    if not repo.exists():
        git(ROOT, "clone", "--depth", "1", "--branch", version, URL, str(repo))
    ref = "refs/tags/" + version
    commit = git(repo, "rev-parse", ref + "^{commit}").decode().strip()
    print(f"Tuya Local {version} @ {commit}")
    # Read the tag, ignoring local modifications from earlier test runs.
    raw = git(repo, "archive", "--format=zip", commit, COMPONENT)
    with ZipFile(io.BytesIO(raw)) as upstream, TemporaryDirectory() as tmp:
        if json.loads(upstream.read(COMPONENT + "manifest.json"))["version"] != version:
            raise ValueError("Manifest version does not match tag")
        package = {}
        modules = (COMPONENT + "__init__.py", COMPONENT + "config_flow.py")
        for name in modules:
            upstream.extract(name, tmp)
        patch = str(ROOT / "patches/type-selector.patch")
        git(tmp, "apply", "--check", patch)
        git(tmp, "apply", patch)
        for name in modules:
            package[name] = (Path(tmp) / name).read_bytes()
            compile(package[name], name, "exec")
        for name in upstream.namelist():
            if name == COMPONENT + "icons.json" or (
                name.startswith(COMPONENT + "translations/") and name.endswith(".json")
            ):
                package[name] = localize(name, upstream.read(name))
        package.update(profiles(upstream))
    output = ROOT / "dist" / version
    output.mkdir(parents=True, exist_ok=True)
    write_zip(output / f"tuya-local-{version}-overlay.zip", package)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", nargs="?", default="2026.12.0")
    build(parser.parse_args().version)
