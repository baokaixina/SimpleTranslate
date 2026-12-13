"""Run with python3 -I scripts/test_cf222.py ASSETS. No network or real credentials."""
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
import cf222 as c

folder = Path(sys.argv.pop(1)).resolve()
jars = c.verify(folder)
versions = sorted({n.split("-")[1] for n in jars})
rows = [dict(name=n, id=i, gameVersionTypeID=75125) for i, n in enumerate(versions, 100000)]
rows += [dict(name=n, id=i, gameVersionTypeID=68441) for n, i in
         (("Forge", 7498), ("Fabric", 7499), ("NeoForge", 10150))]
rows += [dict(name="Client", id=9638, gameVersionTypeID=75208),
         dict(name="1.19.2", id=9560, gameVersionTypeID=1),
         dict(name="1.19.2", id=9551, gameVersionTypeID=615)]

class Tests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.tmp = Path(d.name)
        self.calls = []
        self.done = {}
        self.log = StringIO()
        self.summary = self.tmp / "summary"
        self.env = {"CURSEFORGE_UPLOAD_TOKEN": "OFFLINE-ONLY",
                    "GITHUB_STEP_SUMMARY": str(self.summary)}
        block = patch("socket.socket.connect", side_effect=AssertionError("Offline only"))
        block.start()
        self.addCleanup(block.stop)

    def fake(self, token, upload=None):
        self.assertEqual(token, "OFFLINE-ONLY")
        if not upload:
            return rows
        body, kind = upload
        msg = BytesParser(policy=default).parsebytes(b"Content-Type: " + kind.encode() + b"\r\n\r\n" + body)
        meta, file = list(msg.iter_parts())
        self.assertEqual(meta.get_param("name", header="content-disposition"), "metadata")
        self.assertEqual(file.get_param("name", header="content-disposition"), "file")
        name = file.get_filename()
        self.assertEqual(file.get_payload(decode=True), jars[name])
        self.calls.append((name, json.loads(meta.get_payload(decode=True))))
        return {"id": 1000 + len(self.calls)}

    def run_mock(self, fn):
        with patch.dict(os.environ, self.env, clear=True), patch.object(c, "api", fn), \
                patch.object(c, "guard", return_value=self.done), patch.object(c.time, "sleep"), \
                patch.object(c, "verify", return_value=jars), contextlib.redirect_stdout(self.log):
            c.main(["publish", str(folder)])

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
        self.run_mock(self.fake)
        self.assertEqual(len(self.calls), 54)
        self.assertEqual({n for n, _ in self.calls}, set(jars))
        self.assertFalse(any("-26.1.2-" in n for n, _ in self.calls))
        self.assertEqual(len(self.summary.read_text().splitlines()), 54)
        self.assertNotIn("OFFLINE-ONLY", self.log.getvalue())
        for n, m in self.calls:
            _, mc, loader, _ = n.split("-")
            self.assertEqual(m["gameVersions"], [100000 + versions.index(mc),
                {"forge":7498, "fabric":7499, "neoforge":10150}[loader], 9638])
            self.assertEqual(m["releaseType"], "release")
            self.assertFalse(m["isMarkedForManualRelease"])
            rel = m.get("relations", {}).get("projects", [])
            slug = "fabric-api" if loader == "fabric" and mc != "1.12.2" else (
                "mixin-booter" if loader == "forge" and mc == "1.12.2" else None)
            self.assertEqual(rel, [{"slug":slug, "type":"requiredDependency"}] if slug else [])

    def test_ambiguous(self):
        def fail(token, upload=None):
            result = self.fake(token, upload)
            if len(self.calls) == 2:
                raise TimeoutError(token)
            return result
        with self.assertRaises(SystemExit):
            self.run_mock(fail)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(len(self.summary.read_text().splitlines()), 1)
        self.assertNotIn("OFFLINE-ONLY", self.log.getvalue())

    def test_resume(self):
        self.done = {n:i for i,n in enumerate(sorted(jars)[:-1], 1)}
        self.run_mock(self.fake)
        self.assertEqual([n for n,_ in self.calls], [sorted(jars)[-1]])

    def test_bad_id(self):
        with self.assertRaises(SystemExit):
            self.run_mock(lambda token, upload=None: rows if not upload else {"id": "wrong"})
        self.assertFalse(self.summary.exists())

    def test_ambiguous_mapping(self):
        with self.assertRaises(ValueError):
            self.run_mock(lambda token: rows + [rows[-4]])
        with self.assertRaises(ValueError):
            self.run_mock(lambda token: rows[:-3])

    def test_digest(self):
        with self.assertRaises(ValueError):
            c.parse((folder / c.MANIFEST).read_bytes() + b"\n")

    def test_no_redirect(self):
        with patch.object(c.http.client, "HTTPSConnection") as conn:
            conn.return_value.getresponse.return_value.status = 302
            with self.assertRaises(ValueError):
                c.api("OFFLINE-ONLY", (b"bytes", "multipart/form-data"))
            conn.assert_called_once_with("minecraft.curseforge.com", timeout=90)
            req = conn.return_value.request
            self.assertEqual(req.call_count, 1)
            self.assertEqual(req.call_args.args[:2], ("POST", "/api/projects/1588450/upload-file"))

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
            def mark(done):
                before = git("rev-parse","HEAD")
                p.write_text(json.dumps(dict(confirm="1588450/v2.2.2/automatic-release",
                                             before=before,submitted=done)))
                git("add",c.MARKER)
                git("commit","-qm","marker")
                after = git("rev-parse","HEAD")
                os.environ["GITHUB_SHA"] = after
                event.write_text(json.dumps(dict(before=before,after=after,forced=False,
                                                 created=False,deleted=False)))
            with patch.dict(os.environ,dict(GITHUB_ACTIONS="true",GITHUB_REPOSITORY=c.REPO,
                    GITHUB_REF="refs/heads/"+c.BRANCH,GITHUB_EVENT_NAME="push",
                    GITHUB_RUN_ATTEMPT="1",GITHUB_EVENT_PATH=str(event))):
                mark({})
                self.assertEqual(c.guard(set(jars)), {})
                os.environ["GITHUB_RUN_ATTEMPT"] = "2"
                with self.assertRaises(ValueError):
                    c.guard(set(jars))
                os.environ["GITHUB_RUN_ATTEMPT"] = "1"
                mark({})
                with self.assertRaises(ValueError):
                    c.guard(set(jars))
                mark({sorted(jars)[0]:12345})
                self.assertEqual(len(c.guard(set(jars))), 1)

if __name__ == "__main__":
    unittest.main()

