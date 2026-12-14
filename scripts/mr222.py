"""SimpleTranslate 2.2.2 release-only Modrinth publisher. No third-party runtime dependencies."""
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
BRANCH = "release/modrinth-2.2.2"
MARKER = ".github/modrinth-222-run.json"
MANIFEST = "SHA256SUMS.txt"
DIGEST = "1908e712076812c90cef767533eab2b51515e841495eb028ee7209cf17079b58"
RELEASE = 479545818
PROJECT = "FA8IDhfO"
HOST = "api.modrinth.com"
LABEL = {"forge": "Forge", "neoforge": "NeoForge", "fabric": "Fabric"}
MANUAL = {
    "simple_translate-26.1.2-fabric-2.2.2.jar": "mh8FrHkm",
    "simple_translate-26.1.2-neoforge-2.2.2.jar": "szaYyfE1",
    "simple_translate-26.2-neoforge-2.2.2.jar": "sSt3Tj4m",
}
# Modrinth requires Minecraft >= 18w43b for the ordinary fabric tag.
# Keep this verified binary out of uploads and receipts until separately reviewed.
HELD = {"simple_translate-1.12.2-fabric-2.2.2.jar"}
EXCLUDED = set(MANUAL) | HELD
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
        jars[name] = data
    require(len(jars) == 56, "Upload scope")
    print("Verified 56; legacy-only final pass; maximum one", flush=True)
    return jars
def multipart(name, meta, data):
    boundary = secrets.token_hex(24)
    part = ("--" + boundary + "\r\nContent-Disposition: form-data; name=").encode()
    payload = (part + b'"data"\r\nContent-Type: application/json\r\n\r\n'
               + json.dumps(meta, ensure_ascii=False).encode() + b"\r\n"
               + part + b'"file"; filename="' + name.encode("ascii")
               + b'"\r\nContent-Type: application/java-archive\r\n\r\n' + data
               + b"\r\n--" + boundary.encode() + b"--\r\n")
    return payload, "multipart/form-data; boundary=" + boundary

def receipts(data, names):
    def unique(pairs):
        require(len(dict(pairs)) == len(pairs), "Duplicate marker key")
        return dict(pairs)
    marker = json.loads(data, object_pairs_hook=unique)
    require(type(marker) is dict and set(marker) == {"confirm", "before", "submitted"}
            and marker["confirm"] == "FA8IDhfO/v2.2.2/listed", "Marker")
    done = marker["submitted"]
    require(type(done) is dict and set(done) <= names
            and all(valid_id(v) for v in done.values()) and len(set(done.values())) == len(done),
            "Invalid receipts")
    return marker["before"], done

# Bind the first continuation to the successful, independently verified Forge upload.
CANARY = {"simple_translate-1.12.2-forge-2.2.2.jar": "HoUmF1hY"}
CANARY_HEAD = "ac14f83b0db7f04ee8d0eed9ae0e01812f68f3ce"
CANARY_MARKER = "534e8f8a06599fa1ae4b13ba464a8fec79d1452b"
RECOVERY_SUBJECT = "Continue verified run 49119194603"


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
    require(CANARY.items() <= done.items() and old.items() < done.items(),
            "Resume requires the Forge receipt and strict progress")
    if not old:
        require(done == CANARY, "First continuation requires only the Forge receipt")
        # depth=2: HEAD^ is shallow, but its raw commit still identifies every parent.
        headers = git("cat-file", "commit", "HEAD^").split("\n\n", 1)[0].splitlines()
        parents = [line[7:] for line in headers if line.startswith("parent ")]
        require(parents == [CANARY_HEAD] and git("rev-parse", "HEAD^:" + MARKER) == CANARY_MARKER
                and git("show", "-s", "--format=%B", "HEAD") == RECOVERY_SUBJECT,
                "Unexpected recovery chain")
    require(current_head() == event["after"], "Branch advanced; reconcile before proceeding")
    return done


def valid_id(v):
    return isinstance(v, str) and bool(re.fullmatch("[A-Za-z0-9]{8}", v))

def metadata(name):
    if name in HELD:
        return dict(project_id=PROJECT, name="SimpleTranslate 2.2.2 - Legacy Fabric 1.12.2",
                    version_number="2.2.2-legacy-fabric-1.12.2", version_type="release",
                    loaders=["legacy-fabric"], game_versions=["1.12.2"], status="listed",
                    featured=False, environment="client_only", changelog=NOTES, dependencies=[],
                    file_parts=["file"], primary_file="file")
    _, mc, loader, _ = name.split("-")
    deps = []
    if loader == "fabric" and mc != "1.12.2":
        deps.append({"project_id":"P7dR8mSH", "dependency_type":"required"})
    if loader == "forge" and mc == "1.12.2":
        deps.append({"project_id":"G1ckZuWK", "dependency_type":"required"})
    return dict(project_id=PROJECT, name=f"SimpleTranslate 2.2.2 | {LABEL[loader]} {mc}",
                version_number=f"2.2.2-{loader}-{mc}", version_type="release",
                loaders=[loader], game_versions=[mc], status="listed", featured=False,
                environment="client_only", changelog=NOTES, dependencies=deps,
                file_parts=["file"], primary_file="file")

def failure_kind(res):
    # No untrusted text, identifiers or response fields may reach the log.
    try:
        obj = json.loads(res.read(8193))
        desc = obj.get("description", "")
        for prefix, label in (
            ("daily version upload limit reached", "DAILY_LIMIT"),
            ("project version limit reached", "PROJECT_LIMIT"),
            ("Error while parsing multipart payload:", "MULTIPART"),
            ("Error while parsing JSON:", "JSON"),
            ("Error while validating input:", "METADATA"),
            ("Error while validating uploaded file:", "ARCHIVE"),
            ("Invalid game version:", "GAME"),
            ("Invalid loader:", "LOADER"),
            ("Invalid file type for version file:", "TYPE"),
            ("Error with multipart data: Duplicate files", "DUPLICATE"),
            ("Error with multipart data:", "FILE_OR_INPUT"),
        ):
            if desc.startswith(prefix):
                return label
        return {"invalid_input":"INPUT", "limit_reached":"LIMIT",
                "unauthorized":"AUTH"}.get(obj.get("error"), "OTHER")
    except Exception:
        return "UNKNOWN"


def batch_limit(done, dates):
    from datetime import datetime, timezone
    today = datetime.now(timezone.utc).date()
    parsed = [datetime.fromisoformat(d) for d in dates]
    require(all(d.tzinfo is not None for d in parsed), "Timezone required")
    used = sum(d.astimezone(timezone.utc).date() == today for d in parsed)
    # Public UTC-day ceiling. The first server refusal ends the batch.
    return min(46 if done else 1, max(0, 50 - used))


def api(path, upload=None, token=None):
    headers = {"User-Agent": "baokaixina/SimpleTranslate/2.2.2 (https://github.com/baokaixina/SimpleTranslate)",
               "Accept": "application/json"}
    conn = http.client.HTTPSConnection(HOST, timeout=90)
    try:
        if upload is None:
            require(token is None, "Public GET only")
            conn.request("GET", "/v2" + path, headers=headers)
        else:
            require(path == "/version" and token, "Create version only")
            headers["Authorization"] = token
            body, headers["Content-Type"] = upload
            conn.request("POST", "/v2/version", body, headers)
        res = conn.getresponse()
        if res.status == 404 and upload is None and path.startswith("/version_file/"):
            return None
        if not 200 <= res.status < 300:
            print("Modrinth HTTP status", int(res.status), failure_kind(res), flush=True)
            raise ValueError("HTTP failure")
        return json.loads(res.read(16_000_000))
    finally:
        conn.close()

def digest(data):
    return hashlib.sha512(data).hexdigest()

def match(v, n, data):
    m = metadata(n)
    require(valid_id(v["id"]) and all(v[k] == m[k] for k in (
        "project_id", "version_number", "game_versions", "loaders", "version_type", "status", "environment")),
        "Version conflict " + n)
    f, = v["files"]
    require(f["filename"] == n and f["primary"] is True and f["size"] == len(data)
            and f["hashes"]["sha512"] == digest(data), "File conflict " + n)
    deps = [(d.get("project_id"), d.get("dependency_type")) for d in v["dependencies"]]
    require(deps == [(d["project_id"], "required") for d in m["dependencies"]], "Dependency conflict " + n)
    return v["id"]

def reconcile(jars, known, dates=None):
    project = api("/project/" + PROJECT)
    require(project["id"] == PROJECT and project["slug"] == "simpletranslation"
            and project["status"] == "approved", "Unexpected project")
    for slug, ident in (("fabric-api", "P7dR8mSH"), ("mixinbooter", "G1ckZuWK")):
        dep = api("/project/" + slug)
        require(dep["id"] == ident and dep["slug"] == slug and dep["status"] == "approved", "Dependency")
    games = {x["version"] for x in api("/tag/game_version") if x["version_type"] == "release"}
    loaders = {x["name"] for x in api("/tag/loader") if "mod" in x["supported_project_types"]}
    versions = api("/project/" + PROJECT + "/version")
    require(set(project["versions"]) == {v["id"] for v in versions}, "Incomplete version list")
    if dates is not None:
        # Fail closed if the known public project set or its version list has changed.
        # Hidden uploads and account-specific limits remain server-enforced.
        projects = api("/user/RBkYYJRa/projects")
        require(len(projects) == 1 and projects[0]["id"] == PROJECT
                and set(projects[0]["versions"]) == set(project["versions"]),
                "Check account-wide usage before continuing")
        dates.extend(v["date_published"] for v in versions)
    found = {}
    for n, data in jars.items():
        m = metadata(n)
        mc, loader = m["game_versions"][0], m["loaders"][0]
        require(mc in games and loader in loaders, "Unrecognized tag " + n)
        h = digest(data)
        for v in versions:
            if (v["version_number"] == m["version_number"]
                    or (n in HELD and v["version_number"].startswith("2.2.2")
                        and "fabric" in v["loaders"] and mc in v["game_versions"])
                    or (v["version_number"].startswith("2.2.2") and loader in v["loaders"]
                        and mc in v["game_versions"])
                    or any(f["filename"] == n or f["hashes"]["sha512"] == h for f in v["files"])):
                require(n not in found, "Multiple matches " + n)
                found[n] = match(v, n, data)
        if n in found:
            print("EXISTING", n, found[n], flush=True)
    require(MANUAL.items() <= found.items() and known.items() <= found.items(), "Missing known receipt")
    return found

def publish(folder):
    jars = verify(folder)
    token = os.environ.pop("MODRINTH_UPLOAD_TOKEN", "")
    done = guard(set(jars) - EXCLUDED)
    require(token and token.isascii() and all(32 < ord(c) < 127 for c in token), "Token unavailable")
    dates = []
    found = reconcile(jars, done, dates)
    require(set(done) == set(jars) - EXCLUDED and len(done) == 52, "52 verified automated receipts required")
    require(set(jars) - HELD <= found.keys(), "Other 55 files must match")
    queue = sorted(HELD - set(found))
    require(len(queue) <= 1, "Scope")
    ids = set(found.values())
    from datetime import datetime, timezone
    day = datetime.now(timezone.utc).date()
    limit = batch_limit(done, dates)
    require(limit or not queue, "No remaining daily budget")
    if len(queue) > limit:
        print("BATCH", limit, "of", len(queue), "reconcile before continuing", flush=True)
    for n in queue[:limit]:
        data = jars[n]
        v = api("/version_file/" + digest(data) + "?algorithm=sha512")
        if v is not None:
            print("EXISTING", n, match(v, n, data), flush=True)
            continue
        require(datetime.now(timezone.utc).date() == day, "UTC day changed; reconcile")
        payload = multipart(n, metadata(n), data)
        print("BEGIN", n, flush=True)
        try:
            reply = api("/version", payload, token)
            version = match(reply, n, data)
            require(version not in ids, "Repeated ID")
        except Exception:
            print("STOP: reconcile this version before any further run:", n, flush=True)
            raise SystemExit(1) from None
        ids.add(version)
        line = f"RECEIPT {n} {version}"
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

