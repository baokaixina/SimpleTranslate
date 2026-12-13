"""SimpleTranslate 2.2.2 release-only CurseForge publisher. No third-party runtime dependencies."""
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from zipfile import ZipFile

REPO = "baokaixina/SimpleTranslate"
BASE = "c3a286a35f5f587d23d3bc40423572e69dd6fe58"
BRANCH = "release/curseforge-2.2.2"
MARKER = ".github/curseforge-222-run.json"
MANIFEST = "SHA256SUMS.txt"
DIGEST = "1908e712076812c90cef767533eab2b51515e841495eb028ee7209cf17079b58"
RELEASE = 479545818
PROJECT = 1588450
HOST = "minecraft.curseforge.com"
LABEL = {"forge": "Forge", "neoforge": "NeoForge", "fabric": "Fabric"}
# Manual submissions stay excluded even while the portal reports Uploading.
EXCLUDED = {
    "simple_translate-26.1.2-fabric-2.2.2.jar",
    "simple_translate-26.1.2-neoforge-2.2.2.jar",
    "simple_translate-26.2-neoforge-2.2.2.jar",
}
NOTES = """修复 HUD 快捷键模式下的意外请求、Shift 与动态物品提示漏译、告示牌译文未刷新等问题。改善旧版兼容性及依赖打包。
Fixed unintended HUD requests in shortcut mode, missing Shift and dynamic tooltip text, and stale sign translations. Improved legacy compatibility and dependency packaging."""

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def github(url):
    # No credentials. Only pinned public release data, never execute JARs.
    req = urllib.request.Request(url, headers={"User-Agent": "SimpleTranslate-release-2.2.2"})
    with urllib.request.urlopen(req, timeout=60) as response:
        dest = urllib.parse.urlsplit(response.url)
        require(dest.scheme == "https" and dest.hostname in {
            "api.github.com", "github.com", "release-assets.githubusercontent.com",
            "objects.githubusercontent.com"}, "Unexpected GitHub asset origin")
        data = response.read(4_000_001)
        require(0 < len(data) <= 4_000_000, "Download size")
        return data

def release_json(path):
    # Optional automatic Actions read token; never attach it to redirects or downloads.
    headers = {"User-Agent": "SimpleTranslate-release-2.2.2", "Accept": "application/vnd.github+json"}
    if os.environ.get("GH_READ"):
        headers["Authorization"] = "Bearer " + os.environ["GH_READ"]
    conn = http.client.HTTPSConnection("api.github.com", timeout=45)
    try:
        conn.request("GET", "/repos/" + REPO + path, headers=headers)
        response = conn.getresponse()
        require(response.status == 200, "GitHub metadata unavailable")
        return json.loads(response.read(2_000_000))
    finally:
        conn.close()

def prepare(folder):
    folder.mkdir(exist_ok=False)
    ref = release_json("/git/ref/tags/v2.2.2")["object"]
    require(ref["type"] == "commit" and ref["sha"] == BASE, "Tag changed")
    r = release_json(f"/releases/{RELEASE}")
    require(r["id"] == RELEASE and r["tag_name"] == "v2.2.2" and not r["draft"]
            and not r["prerelease"] and r["target_commitish"] == BASE, "Wrong release")
    assets = {a["name"]: a for a in r["assets"]}
    require(len(assets) == len(r["assets"]) == 57, "Expected 57 assets")
    def download(name, digest):
        item = assets[name]
        url = f"https://github.com/{REPO}/releases/download/v2.2.2/{name}"
        require(item["browser_download_url"] == url and item["state"] == "uploaded"
                and item["digest"] == "sha256:" + digest, "GitHub metadata " + name)
        data = github(url)
        require(len(data) == item["size"] and sha(data) == digest, "Digest " + name)
        (folder / name).write_bytes(data)
        return data
    manifest = download(MANIFEST, DIGEST)
    entries = parse(manifest)
    require(set(assets) == set(entries) | {MANIFEST}, "Incorrect asset names")
    for name, digest in entries.items():
        download(name, digest)
        print("verified", name, flush=True)
    verify(folder)

def parse(data):
    require(sha(data) == DIGEST, "Manifest SHA256")
    entries = {}
    for line in data.decode("ascii").splitlines():
        digest, name = line.split("  ")
        require(re.fullmatch(r"simple_translate-[0-9.]+-(fabric|forge|neoforge)-2\.2\.2\.jar", name)
                and re.fullmatch("[a-f0-9]{64}", digest) and name not in entries, "Manifest format")
        entries[name] = digest
    require(len(entries) == 56 and EXCLUDED <= entries.keys(), "Release scope")
    return entries

def verify(folder):
    entries = parse((folder / MANIFEST).read_bytes())
    require({p.name for p in folder.iterdir()} == set(entries) | {MANIFEST}, "Asset set")
    jars = {}
    for name, digest in entries.items():
        data = (folder / name).read_bytes()
        require(sha(data) == digest, "SHA256 " + name)
        _, mc, loader, _ = name.split("-")
        with ZipFile(io.BytesIO(data)) as jar:
            require(not jar.testzip(), "Bad JAR " + name)
            if loader == "fabric":
                depends = json.loads(jar.read("fabric.mod.json"))["depends"]
                require(bool({"fabric-api", "fabric"} & depends.keys()) == (mc != "1.12.2"),
                        "Fabric API metadata")
            if loader == "forge" and mc == "1.12.2":
                require(b"mixinbooter@" in jar.read("mcmod.info"), "MixinBooter metadata")
        if name not in EXCLUDED:
            jars[name] = data
    require(len(jars) == 53, "Upload scope")
    print("Verified 56; excluded three manual submissions; eligible 53", flush=True)
    return jars

def positive(n):
    return type(n) is int and 0 < n < 2**63

def resolve(rows, name, category):
    # Bukkit (1) and Addons (615) can have the very same Minecraft version name.
    hits = [r for r in rows if r["name"] == name and (
        r["gameVersionTypeID"] == category if category else
        r["gameVersionTypeID"] not in (1, 2, 615, 68441, 75208))]
    require(len(hits) == 1 and positive(hits[0]["id"]) and positive(hits[0]["gameVersionTypeID"]),
            "Missing or ambiguous version: " + name)
    return hits[0]["id"]

def metadata(rows, name):
    _, mc, loader, _ = name.split("-")
    ids = [resolve(rows, mc, None), resolve(rows, LABEL[loader], 68441),
           resolve(rows, "Client", 75208)]
    require(len(set(ids)) == 3, "Version ID collision")
    meta = dict(displayName=f"SimpleTranslate 2.2.2 | {LABEL[loader]} {mc}",
                gameVersions=ids, releaseType="release", isMarkedForManualRelease=False,
                changelog=NOTES, changelogType="text")
    slug = None
    if loader == "fabric" and mc != "1.12.2":
        slug = "fabric-api"
    if loader == "forge" and mc == "1.12.2":
        slug = "mixin-booter"
    if slug:
        meta["relations"] = {"projects": [{"slug": slug, "type": "requiredDependency"}]}
    return meta

def multipart(name, meta, data):
    boundary = secrets.token_hex(24)
    part = ("--" + boundary + "\r\nContent-Disposition: form-data; name=").encode()
    payload = (part + b'"metadata"\r\nContent-Type: application/json\r\n\r\n'
               + json.dumps(meta, ensure_ascii=False).encode() + b"\r\n"
               + part + b'"file"; filename="' + name.encode("ascii")
               + b'"\r\nContent-Type: application/java-archive\r\n\r\n' + data
               + b"\r\n--" + boundary.encode() + b"--\r\n")
    return payload, "multipart/form-data; boundary=" + boundary

def api(token, upload=None):
    # A new fixed-host TLS connection per request. No redirects or retries.
    connection = http.client.HTTPSConnection(HOST, timeout=90)
    headers = {"X-Api-Token": token, "User-Agent": "SimpleTranslate/2.2.2",
               "Accept": "application/json"}
    try:
        if upload is None:
            connection.request("GET", "/api/game/versions", headers=headers)
        else:
            body, headers["Content-Type"] = upload
            connection.request("POST", f"/api/projects/{PROJECT}/upload-file", body, headers)
        response = connection.getresponse()
        if not 200 <= response.status < 300:
            print("CurseForge HTTP status", int(response.status), flush=True)
            raise ValueError("Non-success status")
        return json.loads(response.read(8_000_000))
    finally:
        connection.close()

def receipts(data, names):
    def unique(pairs):
        require(len(dict(pairs)) == len(pairs), "Duplicate marker key")
        return dict(pairs)
    marker = json.loads(data, object_pairs_hook=unique)
    require(type(marker) is dict and set(marker) == {"confirm", "before", "submitted"}
            and marker["confirm"] == "1588450/v2.2.2/automatic-release", "Marker")
    done = marker["submitted"]
    require(type(done) is dict and set(done) <= names
            and all(positive(v) for v in done.values()) and len(set(done.values())) == len(done),
            "Invalid receipts")
    require(set(done) == set(sorted(names)[:len(done)]), "Expected reconciled sorted prefix")
    return marker["before"], done

# One use only, after independent owner reconciliation of this exact run.
FAILED_HEAD = "0f40d4843b76e9f3b247d43db00b22b18bf7ad61"
FAILED_MARKER = "292a09c51bbb141b44c9791af8e90057c1514790"
RECOVERY_SUBJECT = "Resume reconciled run 49117345943"


def current_head():
    # Anonymous, fixed public repository. Never pass job secrets to remote Git.
    ref = "refs/heads/" + BRANCH
    line = subprocess.check_output(
        ["git", "-c", "credential.helper=", "ls-remote", "--exit-code", "--refs",
         "https://github.com/" + REPO + ".git", ref],
        env={"PATH": os.environ["PATH"], "GIT_TERMINAL_PROMPT": "0",
             "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull},
        text=True, timeout=30).strip()
    commit, branch = line.split()
    require(branch == ref, "Unexpected branch")
    return commit


def guard(names):
    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    require(os.environ.get("GITHUB_ACTIONS") == "true" and os.environ["GITHUB_REPOSITORY"] == REPO
            and os.environ["GITHUB_REF"] == "refs/heads/" + BRANCH
            and os.environ["GITHUB_EVENT_NAME"] == "push" and os.environ["GITHUB_RUN_ATTEMPT"] == "1"
            and not event["forced"] and not event["created"] and not event["deleted"], "Push only")
    before, done = receipts(Path(MARKER).read_bytes(), names)
    require(git("rev-parse", "HEAD") == event["after"] == os.environ["GITHUB_SHA"]
            and git("show", "-s", "--format=%P", "HEAD") == event["before"] == before
            and git("diff", "--name-only", "HEAD^", "HEAD") == MARKER, "Expected one marker-only commit")
    require(os.environ["GITHUB_ACTOR"] == "baokaixina"
            and git("ls-tree", "--name-only", "HEAD^", "--", MARKER) == MARKER
            and git("show", "HEAD:" + MARKER) == Path(MARKER).read_text().strip(),
            "Expected existing committed marker")
    _, old = receipts(git("show", "HEAD^:" + MARKER), names)
    if not old and not done:
        # depth=2: HEAD^ is shallow, but its raw commit still identifies every parent.
        headers = git("cat-file", "commit", "HEAD^").split("\n\n", 1)[0].splitlines()
        parents = [line[7:] for line in headers if line.startswith("parent ")]
        require(parents == [FAILED_HEAD] and git("rev-parse", "HEAD^:" + MARKER) == FAILED_MARKER
                and git("show", "-s", "--format=%B", "HEAD") == RECOVERY_SUBJECT,
                "Unexpected recovery chain")
    else:
        require(old.items() < done.items(), "Resume must add reconciled receipt IDs")
    require(current_head() == event["after"], "Branch advanced; reconcile before proceeding")
    return done

def publish(folder):
    jars = verify(folder)
    token = os.environ.pop("CURSEFORGE_UPLOAD_TOKEN", "")
    print("CHECK branch and marker", flush=True)
    done = guard(set(jars))
    print("CHECK environment credential", flush=True)
    token = token.removesuffix("\n").removesuffix("\r")
    require(token and token.isascii() and all(32 < ord(c) < 127 for c in token), "Token unavailable")
    print("CHECK game versions GET", flush=True)
    rows = api(token)
    print("CHECK exact target mappings", flush=True)
    plan = {}
    for n in sorted(jars):
        try:
            plan[n] = metadata(rows, n)
        except Exception:
            print("No POST made; check exact version, loader and Client IDs for", n, flush=True)
            raise
    print("CHECK distinct version tuples", flush=True)
    require(len({tuple(m["gameVersions"]) for m in plan.values()}) == 53, "Duplicate target IDs")
    ids = set(done.values())
    for n in sorted(plan):
        if n not in done:
            print("PLAN", n, plan[n]["gameVersions"], flush=True)
    for name in sorted(set(plan) - done.keys()):
        payload = multipart(name, plan[name], jars[name])
        print("BEGIN", name, flush=True)
        try:
            reply = api(token, payload)
            file_id = reply["id"]
            require(positive(file_id) and file_id not in ids, "Receipt")
        except Exception:
            print("STOP: reconcile this file in the author portal before any further run:", name,
                  flush=True)
            raise SystemExit(1) from None
        ids.add(file_id)
        line = f"RECEIPT {name} {file_id}"
        print(line, flush=True)
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as out:
            print(line + "  ", file=out, flush=True)
        time.sleep(3)

def main(args):
    require(len(args) == 2, "Expected mode and directory")
    mode, directory = args
    folder = Path(directory)
    if mode == "prepare":
        prepare(folder)
    elif mode == "verify":
        verify(folder)
    elif mode == "publish":
        publish(folder)
    else:
        raise ValueError("Unknown mode")

if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Exception as exc:
        # Never print untrusted response bodies, headers, URLs or exception text.
        print("Stopped:", type(exc).__name__, "Review inputs and prior receipts; do not rerun blindly.")
        sys.exit(1)

