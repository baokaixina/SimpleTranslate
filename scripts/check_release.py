"""Offline release gate. Run on the staging directory before publishing anything."""
from collections import Counter
from hashlib import sha256
import argparse
import json
from pathlib import Path
import re
from zipfile import ZipFile, BadZipFile

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {"fabric": 29, "forge": 5, "neoforge": 22}


def targets(root=ROOT):
    counts = Counter()
    result = {}
    for project in sorted(root.glob("*/SimpleTranslate-*-*")):
        if not project.is_dir():
            continue
        _, loader, mc = project.name.split("-")
        loader = loader.lower()
        properties = dict(line.strip().split("=", 1)
                          for line in (project / "gradle.properties").read_text().splitlines()
                          if "=" in line and not line.lstrip().startswith("#"))
        if mc != properties["minecraft_version"] or loader not in EXPECTED:
            raise ValueError(f"Unexpected target {project.name}")
        name = f"{properties['archives_base_name']}-{mc}-{loader}-{properties['mod_version']}.jar"
        if name in result:
            raise ValueError(f"Duplicate module for {name}")
        result[name] = project
        counts[loader] += 1
    if counts != EXPECTED:
        raise ValueError(f"Review the maintained matrix before release: {counts} != {EXPECTED}")
    return result


def inspect_jar(path, expected):
    errors = []
    if path.name != expected:
        return [f"Wrong filename {path.name}, expected {expected}"]
    mc, loader, version = expected[:-4].split("-")[-3:]
    try:
        with ZipFile(path) as jar:
            bad = jar.testzip()
            if bad:
                errors.append(f"CRC error in {bad}")
            names = set(jar.namelist())
            if loader == "fabric":
                meta = json.loads(jar.read("fabric.mod.json"))
                if meta.get("id") != "simple_translate" or meta["version"] != version:
                    errors.append("Fabric id/version mismatch")
                if mc.startswith("26.") and not meta.get("entrypoints", {}).get("modmenu"):
                    errors.append("Missing Mod Menu entry point")
            else:
                descriptor = next((x for x in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml",
                                               "mcmod.info") if x in names), None)
                if not descriptor or b"simple_translate" not in jar.read(descriptor):
                    errors.append("Missing mod descriptor or id")
                manifest = jar.read("META-INF/MANIFEST.MF").decode()
                if not re.search(r"(?m)^Implementation-Version: " + re.escape(version) + r"\s*$", manifest):
                    errors.append("Wrong manifest version")
            configs = [n for n in names if n.endswith(".mixins.json") and ".late." not in n]
            if not configs:
                errors.append("Missing mixins")
            else:
                registered = set()
                for config in configs:
                    data = json.loads(jar.read(config))
                    for mixin in data.get("client", []) + data.get("mixins", []):
                        registered.add(mixin)
                        if (data["package"] + "." + mixin).replace(".", "/") + ".class" not in names:
                            errors.append(f"Missing class {mixin}")
                if mc != "1.12.2" and not {"HoverTooltipMixin", "SignRendererMixin", "SignTextMixin"} <= registered:
                    errors.append("Incomplete tooltip/sign injection set")
            if (mc, loader) == ("1.20.5", "neoforge"):
                if not any("mixinextras" in n.lower() and n.endswith(".jar") for n in names):
                    errors.append("Missing nested MixinExtras")
    except (BadZipFile, KeyError, OSError, ValueError) as exc:
        errors.append(str(exc))
    return errors


def verify(folder, matrix):
    actual = {p.name for p in folder.glob("*.jar")}
    problems = [f"Missing {n}" for n in sorted(matrix.keys() - actual)]
    problems += [f"Unexpected {n}" for n in sorted(actual - matrix.keys())]
    checksums = {}
    for line in (folder / "SHA256SUMS.txt").read_text(encoding="utf-8-sig").splitlines():
        match = re.fullmatch(r"([0-9a-fA-F]{64}) [ *](.+)", line)
        if not match or match[2] in checksums:
            problems.append(f"Bad or duplicate checksum line {line}")
            continue
        checksums[match[2]] = match[1].lower()
    for name in sorted(checksums.keys() ^ matrix.keys()):
        problems.append(f"Checksum manifest mismatch for {name}")
    for name in sorted(matrix.keys() & actual):
        path = folder / name
        if sha256(path.read_bytes()).hexdigest() != checksums.get(name):
            problems.append(f"Bad digest for {name}")
        problems.extend(f"{name}: {error}" for error in inspect_jar(path, name))
    return problems


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path)
    args = parser.parse_args()
    matrix = targets()
    issues = verify(args.stage, matrix)
    for issue in issues:
        print(issue)
    print(f"{len(matrix)} expected JARs, {len(issues)} problems")
    raise SystemExit(bool(issues))
