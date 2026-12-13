"""Run with python3 -I scripts/test_mr222.py ASSETS. No network or real credentials."""
import contextlib
from email.parser import BytesParser
from email.policy import default
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mr222 as c

folder = Path(sys.argv.pop(1)).resolve()
jars = c.verify(folder)
versions = sorted({n.split("-")[1] for n in jars})

def version(n, ident):
    m = c.metadata(n)
    m.update(date_published="2020-01-01T00:00:00Z",id=ident, files=[dict(filename=n,primary=True,size=len(jars[n]),
                                    hashes={"sha512":c.digest(jars[n])})])
    return m

EXPECTED = {
    "simple_translate-26.1.2-fabric-2.2.2.jar": "mh8FrHkm",
    "simple_translate-26.1.2-neoforge-2.2.2.jar": "szaYyfE1",
    "simple_translate-26.2-neoforge-2.2.2.jar": "sSt3Tj4m",
}

def fixture():
    return {"/project/FA8IDhfO":dict(id=c.PROJECT,slug="simpletranslation",status="approved",
                                    versions=list(EXPECTED.values())),
            "/project/mixinbooter":dict(id="G1ckZuWK",slug="mixinbooter",status="approved"),
            "/project/fabric-api":dict(id="P7dR8mSH",slug="fabric-api",status="approved"),
            "/tag/game_version":[dict(version=v,version_type="release") for v in versions],
            "/tag/loader":[dict(name=l,supported_project_types=["mod"]) for l in c.LABEL],
            "/project/FA8IDhfO/version":[version(n,i) for n,i in EXPECTED.items()]}

class Tests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.tmp = Path(d.name)
        self.calls = []
        self.done = {}
        self.log = StringIO()
        self.summary = self.tmp / "summary"
        self.env = {"MODRINTH_UPLOAD_TOKEN": "OFFLINE-ONLY",
                    "GITHUB_STEP_SUMMARY": str(self.summary)}
        block = patch("socket.socket.connect", side_effect=AssertionError("Offline only"))
        block.start()
        self.addCleanup(block.stop)

        self.public = fixture()

    def fake(self, path, upload=None, token=None):
        if not upload:
            self.assertIsNone(token)
            if path.startswith("/version_file/"):
                return None
            if path == "/user/RBkYYJRa/projects":
                return [self.public["/project/FA8IDhfO"]]
            return self.public[path]
        self.assertEqual(token, "OFFLINE-ONLY")
        self.assertEqual(path, "/version")
        body, kind = upload
        msg = BytesParser(policy=default).parsebytes(b"Content-Type: " + kind.encode() + b"\r\n\r\n" + body)
        meta, file = list(msg.iter_parts())
        self.assertEqual(meta.get_param("name", header="content-disposition"), "data")
        self.assertEqual(file.get_param("name", header="content-disposition"), "file")
        name = file.get_filename()
        self.assertEqual(file.get_payload(decode=True), jars[name])
        self.calls.append((name, json.loads(meta.get_payload(decode=True))))
        return version(name, f"abcd{len(self.calls):04}")

    def run_mock(self, fn, full=False):
        with patch.dict(os.environ, self.env, clear=True), patch.object(c, "api", fn), \
                patch.object(c, "guard", return_value=self.done), patch.object(c.time, "sleep"), \
                patch.object(c, "verify", return_value=jars), contextlib.redirect_stdout(self.log):
            if full:
                with patch.object(c, "batch_limit", return_value=52):
                    c.main(["publish", str(folder)])
            else:
                c.main(["publish", str(folder)])

    def test_visible_budget(self):
        from datetime import datetime, timezone
        stamp = datetime.now(timezone.utc).isoformat()
        self.assertEqual(c.batch_limit({"x":"id"}, [stamp]*49), 1)
        self.assertEqual(c.batch_limit({"x":"id"}, [stamp]*50), 0)
        self.assertEqual(c.batch_limit({}, [stamp]*51), 0)

    def test_hold_only_legacy_fabric(self):
        held = "simple_translate-1.12.2-fabric-2.2.2.jar"
        self.assertEqual(c.HELD, {held})
        self.assertEqual(c.EXCLUDED, set(EXPECTED) | {held})
        self.assertEqual(c.digest(jars[held]), "e5dcf5a3efbbb0befcafdfe368f1b9f4a2a6946422ef59f1dd401759a76f5c34a6b72fc0f08e080fc6f72ee48c5f29b04dbd84379868ecc273fb88a7ba588a31")
        with self.assertRaises(ValueError):
            c.receipts(json.dumps(dict(confirm="FA8IDhfO/v2.2.2/listed", before="a"*40,
                                       submitted={held:"AbCd1234"})), set(jars)-c.EXCLUDED)
        self.run_mock(self.fake)
        self.assertEqual([n for n,_ in self.calls], ["simple_translate-1.12.2-forge-2.2.2.jar"])
        self.assertEqual(self.calls[0][1]["loaders"], ["forge"])
        self.assertEqual(self.calls[0][1]["dependencies"], [{"project_id":"G1ckZuWK", "dependency_type":"required"}])

    def test_verified_continuation(self):
        from datetime import datetime, timezone
        stamp = datetime.now(timezone.utc).isoformat()
        self.done = dict(c.CANARY)
        n, ident = next(iter(self.done.items()))
        self.public["/project/FA8IDhfO"]["versions"].append(ident)
        records = self.public["/project/FA8IDhfO/version"]
        records.append(version(n,ident))
        for v in records:
            v["date_published"] = stamp
        self.run_mock(self.fake)
        self.assertEqual([k for k,_ in self.calls], sorted(set(jars)-c.EXCLUDED-set(c.CANARY))[:46])
        self.assertEqual(len(self.calls),46)
        self.calls.clear()
        records[-1]["files"][0]["hashes"]["sha512"] = "wrong"
        with self.assertRaises(ValueError):
            self.run_mock(self.fake)
        self.assertFalse(self.calls)

    def test_owner_project_drift(self):
        def drift(path, *args):
            if path == "/user/RBkYYJRa/projects":
                return []
            return self.fake(path, *args)
        with self.assertRaises(ValueError):
            self.run_mock(drift)
        self.assertFalse(self.calls)

    def test_real_caps(self):
        names = sorted(set(jars) - c.EXCLUDED)
        for start, end in [(0,1),(1,47),(47,52)]:
            self.calls.clear()
            self.run_mock(self.fake)
            self.assertEqual([n for n,_ in self.calls], names[start:end])
            for i,n in enumerate(names[start:end], start):
                ident = f"Test{i:04}"
                self.public["/project/FA8IDhfO"]["versions"].append(ident)
                self.public["/project/FA8IDhfO/version"].append(version(n,ident))
                self.done[n] = ident

    def test_safe_error(self):
        for body, label in [(b'{"description":"daily version upload limit reached"}',"DAILY_LIMIT"),
                            (b'{"description":"Error while parsing JSON: OFFLINE-ONLY"}',"JSON"),
                            (b'{"error":"invalid_input","description":"OFFLINE-ONLY"}',"INPUT"),
                            (b'OFFLINE-ONLY',"UNKNOWN")]:
            with patch.object(c.http.client, "HTTPSConnection") as conn, contextlib.redirect_stdout(self.log):
                res = conn.return_value.getresponse.return_value
                res.status = 400
                res.read.return_value = body
                with self.assertRaises(ValueError):
                    c.api("/version", (b"mock","mock"), "OFFLINE-ONLY")
                self.assertEqual(conn.return_value.request.call_count, 1)
                self.assertIn("400 "+label, self.log.getvalue())
                self.assertNotIn("OFFLINE-ONLY", self.log.getvalue())

    def test_download_gate(self):
        source = {p.name:p.read_bytes() for p in folder.iterdir()}
        assets = [dict(name=n, state="uploaded", size=len(b), digest="sha256:"+c.sha(b),
            browser_download_url=f"https://github.com/{c.REPO}/releases/download/v2.2.2/{n}")
            for n,b in source.items()]
        def release(path):
            if path == "/git/ref/tags/v2.2.2":
                return {"object":{"type":"commit", "sha":c.BASE}}
            self.assertEqual(path, "/releases/479545818")
            return dict(id=c.RELEASE, tag_name="v2.2.2", target_commitish=c.BASE,
                        draft=False, prerelease=False, assets=assets)
        with patch.object(c,"release_json",release), patch.object(c,"github",
                lambda url:source[url.rsplit("/",1)[1]]), contextlib.redirect_stdout(self.log):
            c.main(["prepare",str(self.tmp/"fresh")])
            source[sorted(c.EXCLUDED)[0]] += b"bad"
            with self.assertRaises(ValueError):
                c.main(["prepare",str(self.tmp/"bad")])

    def test_all(self):
        self.run_mock(self.fake, full=True)
        self.assertEqual(len(self.calls), 52)
        self.assertEqual(c.MANUAL, EXPECTED)
        self.assertEqual(self.done, {})
        self.assertEqual([n for n, _ in self.calls], sorted(set(jars) - set(EXPECTED) - c.HELD))
        for name in EXPECTED:
            self.assertNotIn(name, dict(self.calls))
        self.assertEqual({n for n, _ in self.calls}, set(jars) - set(EXPECTED) - c.HELD)
        self.assertIn("simple_translate-26.1.1-neoforge-2.2.2.jar", dict(self.calls))
        self.assertEqual(len(self.summary.read_text().splitlines()), 52)
        self.assertNotIn("OFFLINE-ONLY", self.log.getvalue())
        for n, m in self.calls:
            _, mc, loader, _ = n.split("-")
            self.assertEqual(m["version_number"], f"2.2.2-{loader}-{mc}")
            self.assertEqual(m["game_versions"], [mc])
            self.assertEqual(m["loaders"], [loader])
            self.assertEqual(m["project_id"], "FA8IDhfO")
            self.assertEqual((m["version_type"],m["status"],m["environment"]),
                             ("release","listed","client_only"))
            self.assertEqual(m["file_parts"], ["file"])
            self.assertEqual(m["primary_file"], "file")
            dep = "P7dR8mSH" if loader=="fabric" and mc!="1.12.2" else (
                "G1ckZuWK" if loader=="forge" and mc=="1.12.2" else None)
            self.assertEqual(m["dependencies"],[dict(project_id=dep,dependency_type="required")] if dep else [])

    def test_ambiguous(self):
        def fail(path, upload=None, token=None):
            result = self.fake(path,upload,token)
            if len(self.calls)==2:raise TimeoutError(token)
            return result
        with self.assertRaises(SystemExit):self.run_mock(fail, full=True)
        self.assertEqual(len(self.calls),2)
        self.assertEqual(len(self.summary.read_text().splitlines()),1)
        self.assertNotIn("OFFLINE-ONLY", self.log.getvalue())

    def test_resume(self):
        for i, n in enumerate(sorted(set(jars)-c.EXCLUDED)[:-1]):
            ident = f"Test{i:04}"
            self.public["/project/FA8IDhfO"]["versions"].append(ident)
            self.public["/project/FA8IDhfO/version"].append(version(n,ident))
            self.done[n]=ident
        self.run_mock(self.fake)
        self.assertEqual(len(self.calls),1)

    def test_conflict(self):
        self.public["/project/FA8IDhfO/version"][0]["files"][0]["hashes"]["sha512"]="bad"
        with self.assertRaises(ValueError):self.run_mock(self.fake)
        self.assertFalse(self.calls)

    def test_manual_records_required_before_post(self):
        for i, name in enumerate(EXPECTED):
            for field in ("hash", "id", "missing"):
                with self.subTest(name=name, field=field):
                    self.public = fixture()
                    versions = self.public["/project/FA8IDhfO/version"]
                    ids = self.public["/project/FA8IDhfO"]["versions"]
                    if field == "hash":
                        versions[i]["files"][0]["hashes"]["sha512"] = "bad"
                    elif field == "id":
                        versions[i]["id"] = ids[i] = "wrong123"
                    else:
                        versions.pop(i)
                        ids.pop(i)
                    with self.assertRaises(ValueError):
                        self.run_mock(self.fake)
                    self.assertFalse(self.calls)

    def test_new_2611_match_skipped_or_conflict_stops(self):
        n = "simple_translate-26.1.1-neoforge-2.2.2.jar"
        v = version(n,"Extra123")
        self.public["/project/FA8IDhfO/version"].append(v)
        self.public["/project/FA8IDhfO"]["versions"].append(v["id"])
        with patch.object(c, "api", self.fake), contextlib.redirect_stdout(self.log):
            self.assertEqual(c.reconcile(jars, {}), {**EXPECTED, n:v["id"]})
            v["files"][0]["hashes"]["sha512"] = "mismatch"
            with self.assertRaises(ValueError):
                c.reconcile(jars, {})
        self.assertFalse(self.calls)

    def test_missing_tag(self):
        self.public["/tag/game_version"].pop()
        with self.assertRaises(ValueError):self.run_mock(self.fake)
        self.assertFalse(self.calls)

    def test_hash_lookup_conflict(self):
        def conflict(path,upload=None,token=None):
            if path.startswith("/version_file/"):return version("simple_translate-26.1.2-fabric-2.2.2.jar","mh8FrHkm")
            return self.fake(path,upload,token)
        with self.assertRaises(ValueError):self.run_mock(conflict)
        self.assertFalse(self.calls)

    def test_wrong_receipt(self):
        def wrong(path,upload=None,token=None):
            if upload:return {"id":"malformed"}
            return self.fake(path,upload,token)
        with self.assertRaises(SystemExit):self.run_mock(wrong)
        self.assertFalse(self.summary.exists())

    def test_digest(self):
        with self.assertRaises(ValueError):
            c.parse((folder / c.MANIFEST).read_bytes() + b"\n")

    def test_no_redirect(self):
        with patch.object(c.http.client, "HTTPSConnection") as conn:
            conn.return_value.getresponse.return_value.status = 302
            with self.assertRaises(ValueError):
                c.api("/version", (b"bytes", "multipart/form-data"), "OFFLINE-ONLY")
            conn.assert_called_once_with("api.modrinth.com", timeout=90)
            req = conn.return_value.request
            self.assertEqual(req.call_count, 1)
            self.assertEqual(req.call_args.args[:2], ("POST", "/v2/version"))

    def test_guard(self):
        def git(*args):
            return subprocess.check_output(["git", *args], text=True).strip()
        with contextlib.chdir(self.tmp):
            git("init","-q")
            git("config","user.name","Offline")
            git("config","user.email","offline@example.invalid")
            git("commit","-qm","initial","--allow-empty")
            p = Path(c.MARKER)
            p.parent.mkdir()
            event = self.tmp / "event.json"
            def mark(done, subject="marker"):
                before = git("rev-parse","HEAD")
                p.write_text(json.dumps(dict(confirm="FA8IDhfO/v2.2.2/listed",
                                             before=before,submitted=done)))
                git("add",c.MARKER)
                git("commit","-qm",subject)
                after = git("rev-parse","HEAD")
                os.environ["GITHUB_SHA"] = after
                event.write_text(json.dumps(dict(before=before,after=after,forced=False,
                                                 created=False,deleted=False)))
            with patch.dict(os.environ,dict(GITHUB_ACTIONS="true",GITHUB_REPOSITORY=c.REPO,
                    GITHUB_REF="refs/heads/"+c.BRANCH,GITHUB_EVENT_NAME="push",
                    GITHUB_RUN_ATTEMPT="1",GITHUB_EVENT_PATH=str(event),
                    GITHUB_ACTOR="baokaixina")), patch.object(c,"current_head",
                    side_effect=lambda:git("rev-parse","HEAD")):
                mark({})
                with self.assertRaises(ValueError):  # no marker deletion/recreation
                    c.guard(set(jars))
                failed = git("rev-parse","HEAD")
                blob = git("rev-parse","HEAD:"+c.MARKER)
                git("commit","-qm","reviewed recovery","--allow-empty")
                mark(c.CANARY,c.RECOVERY_SUBJECT)
                with self.assertRaises(ValueError):  # wrong canary head
                    c.guard(set(jars))
                with patch.object(c,"CANARY_HEAD",failed), patch.object(c,"CANARY_MARKER",blob):
                    self.assertEqual(c.guard(set(jars)), c.CANARY)
                    with patch.object(c,"current_head",return_value=failed), self.assertRaises(ValueError):
                        c.guard(set(jars))
                    with patch.object(c,"CANARY_MARKER","0"*40), self.assertRaises(ValueError):
                        c.guard(set(jars))
                    with patch.object(c,"RECOVERY_SUBJECT","different"), self.assertRaises(ValueError):
                        c.guard(set(jars))
                    with patch.dict(os.environ,GITHUB_ACTOR="other"), self.assertRaises(ValueError):
                        c.guard(set(jars))
                    with patch.dict(os.environ,GITHUB_RUN_ATTEMPT="2"), self.assertRaises(ValueError):
                        c.guard(set(jars))
                    mark(c.CANARY,c.RECOVERY_SUBJECT)
                    with self.assertRaises(ValueError):  # already consumed
                        c.guard(set(jars))
                os.environ["GITHUB_RUN_ATTEMPT"] = "2"
                with self.assertRaises(ValueError):
                    c.guard(set(jars))
                os.environ["GITHUB_RUN_ATTEMPT"] = "1"
                mark({})
                with self.assertRaises(ValueError):
                    c.guard(set(jars))
                mark({sorted(set(jars)-c.EXCLUDED)[0]:"AbCd1234"})
                with self.assertRaises(ValueError):
                    c.guard(set(jars))

if __name__ == "__main__":
    unittest.main()

