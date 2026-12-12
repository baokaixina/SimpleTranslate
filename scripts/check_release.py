"""Offline release gate. Run on the staging directory before publishing anything."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import argparse
import json
from pathlib import Path
import re
from zipfile import ZipFile, BadZipFile

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {"fabric": 29, "forge": 5, "neoforge": 22}


def targets(root=ROOT):
    title = (root / "README.md").read_text(encoding="utf-8-sig").splitlines()[0]
    match = re.fullmatch(r"# SimpleTranslate (\d+\.\d+(?:\.\d+)?)", title)
    if not match:
        raise ValueError("Missing current SimpleTranslate version in README")
    release = match[1]
    notes = root / "docs/publishing" / release / "github-release-notes.md"
    if not notes.is_file() or not notes.read_text(encoding="utf-8-sig").startswith(title + "\n"):
        raise ValueError(f"Missing or inconsistent release notes for {release}")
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
        if properties.get("mod_version") != release:
            raise ValueError(f"{project.name} must use mod_version={release}")
        name = f"{properties['archives_base_name']}-{mc}-{loader}-{properties['mod_version']}.jar"
        if name in result:
            raise ValueError(f"Duplicate module for {name}")
        result[name] = project
        counts[loader] += 1
    if counts != EXPECTED:
        raise ValueError(f"Review the maintained matrix before release: {counts} != {EXPECTED}")
    return result


WRAP_METHOD = "com/llamalad7/mixinextras/injector/wrapmethod/WrapMethod.class"
NESTED_EXTRAS = {
    "forge": {"1.19.2", "1.20.1"},
    "neoforge": {"1.20.1", "1.20.2", "1.20.3", "1.20.5", "1.20.6"},
}


def check_extras(jar, loader, mc):
    # Older Forge targets shade the common library. Modern loaders can
    # supply it themselves. The listed targets must ship a registered JAR.
    if loader == "forge" and mc in {"1.16.5", "1.18.2"}:
        if WRAP_METHOD not in jar.namelist():
            raise ValueError("Missing shaded MixinExtras WrapMethod")
    if mc not in NESTED_EXTRAS.get(loader, set()):
        return
    platform = "forge" if mc == "1.20.1" else loader
    with nested_library(jar, "mixinextras-" + platform) as extras:
        if platform == "forge":
            # Forge's platform bootstrap contains a second JarJar layer.
            with nested_library(extras, "MixinExtras") as common:
                common.getinfo(WRAP_METHOD)
        else:
            extras.getinfo(WRAP_METHOD)


def nested_library(jar, artifact):
    entries = json.loads(jar.read("META-INF/jarjar/metadata.json"))["jars"]
    path, = [entry["path"] for entry in entries if entry["identifier"]["artifact"] == artifact]
    nested = ZipFile(BytesIO(jar.read(path)))
    if nested.testzip():
        nested.close()
        raise ValueError(f"Corrupt nested {artifact}")
    return nested


def inspect_jar(path, expected, project=None):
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
            jar.getinfo("META-INF/MANIFEST.MF")
            if project is not None:
                # Match each source file even if Gradle accidentally packages
                # a partial compilation. Also check inner classes after builds.
                for directory, suffix in (("src/main/java", "*.java"), ("build/classes/java/main", "*.class")):
                    root = project / directory
                    for file in root.rglob(suffix):
                        name = file.relative_to(root).with_suffix(".class").as_posix()
                        if name not in names:
                            errors.append(f"Missing project class {name}")
            if loader == "fabric":
                meta = json.loads(jar.read("fabric.mod.json"))
                if meta.get("id") != "simple_translate" or meta["version"] != version:
                    errors.append("Fabric id/version mismatch")
                if not meta["entrypoints"].get("client") or not meta["depends"].get("fabricloader"):
                    errors.append("Missing Fabric client or loader dependency")
                if mc != "1.12.2" and not {"fabric-api", "fabric"}.intersection(meta["depends"]):
                    errors.append("Missing Fabric API dependency")
                if meta.get("accessWidener"):
                    jar.getinfo(meta["accessWidener"])
                for entries in meta["entrypoints"].values():
                    for entry in entries:
                        value = entry if isinstance(entry, str) else entry["value"]
                        jar.getinfo(value.split("::")[0].replace(".", "/") + ".class")
                for config in meta["mixins"]:
                    jar.getinfo(config if isinstance(config, str) else config["config"])
                spec = meta.get("depends", {}).get("minecraft", "")
                if spec != mc and not spec.startswith(f">={mc} "):
                    errors.append("Fabric Minecraft version mismatch")
                if mc.startswith("26.") and not meta.get("entrypoints", {}).get("modmenu"):
                    errors.append("Missing Mod Menu entry point")
            else:
                entry = "SimpleTranslateForge1122" if mc == "1.12.2" else "SimpleTranslateMod"
                entry_bytes = jar.read("com/yourname/simpletranslate/" + entry + ".class")
                if b"/fml/common/Mod;" not in entry_bytes:
                    errors.append("Missing Forge mod annotation")
                if loader == "forge":
                    jar.getinfo("simple_translate.refmap.json")
                descriptor = next((x for x in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml",
                                               "mcmod.info") if x in names), None)
                if not descriptor or b"simple_translate" not in jar.read(descriptor):
                    errors.append("Missing mod descriptor or id")
                elif descriptor == "mcmod.info":
                    if loader != "forge" or mc != "1.12.2" or json.loads(jar.read(descriptor))[0]["mcversion"] != mc:
                        errors.append("Legacy Forge target mismatch")
                    if f"simple_translate.version={version}" not in jar.read("version.properties").decode().splitlines():
                        errors.append("Legacy Forge runtime version mismatch")
                else:
                    info = re.sub(r"\s+", "", jar.read(descriptor).decode())
                    # The first NeoForge port used Forge's mod id.
                    dependency = "forge" if mc == "1.20.1" else loader
                    if f'modId="{dependency}"' not in info or f'versionRange="[{mc},' not in info:
                        errors.append("Loader or Minecraft range mismatch")
                manifest = jar.read("META-INF/MANIFEST.MF").decode()
                if mc == "1.12.2":
                    unfolded = re.sub(r"\r?\n ", "", manifest)
                    plugin = re.search(r"(?m)^FMLCorePlugin: (\S+)", unfolded)
                    if plugin:
                        jar.getinfo(plugin[1].replace(".", "/") + ".class")
                    else:
                        errors.append("Missing legacy Mixin loader")
                elif ("MixinConfigs: simple_translate.mixins.json" not in manifest
                      and descriptor and b"simple_translate.mixins.json" not in jar.read(descriptor)):
                    errors.append("Missing Mixin registration")
                if not re.search(r"(?m)^Implementation-Version: " + re.escape(version) + r"\s*$", manifest):
                    errors.append("Wrong manifest version")
            configs = [n for n in names if n.endswith(".mixins.json")]
            if not configs:
                errors.append("Missing mixins")
            else:
                registered = set()
                for config in configs:
                    data = json.loads(jar.read(config))
                    if data.get("plugin"):
                        jar.getinfo(data["plugin"].replace(".", "/") + ".class")
                    for mixin in data.get("client", []) + data.get("mixins", []) + data.get("server", []):
                        registered.add(mixin)
                        if (data["package"] + "." + mixin).replace(".", "/") + ".class" not in names:
                            errors.append(f"Missing class {mixin}")
                if mc != "1.12.2" and not {"HoverTooltipMixin", "SignRendererMixin", "SignTextMixin"} <= registered:
                    errors.append("Incomplete tooltip/sign injection set")
            check_extras(jar, loader, mc)
    except (BadZipFile, KeyError, OSError, ValueError, TypeError, IndexError, AttributeError) as exc:
        errors.append(str(exc))
    return errors


def verify(folder, matrix):
    actual = {p.name for p in folder.glob("*.jar")}
    problems = [f"Missing {n}" for n in sorted(matrix.keys() - actual)]
    problems += [f"Unexpected {n}" for n in sorted(actual - matrix.keys())]
    checksums = {}
    manifest = folder / "SHA256SUMS.txt"
    if not manifest.is_file():
        return problems + ["Missing SHA256SUMS.txt"]
    for line in manifest.read_text(encoding="utf-8-sig").splitlines():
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
        problems.extend(f"{name}: {error}" for error in inspect_jar(path, name, matrix[name]))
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
