"""Fast checks for the independently built ports. Run with python -m unittest discover -s scripts."""
import json
from pathlib import Path
from zipfile import ZipFile
import tempfile
import unittest
from check_release import targets, verify, inspect_jar


class ClientMatrixTests(unittest.TestCase):
    def test_missing_build_and_manifest_entry_fail_release(self):
        expected = targets()
        self.assertIn("SimpleTranslate-NeoForge-1.20.5", {p.name for p in expected.values()})
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.assertIn("Missing SHA256SUMS.txt", verify(folder, expected))
            (folder / "SHA256SUMS.txt").write_text("")
            name = next(n for n in expected if "-1.20.5-neoforge-" in n)
            self.assertIn("Missing " + name, verify(folder, expected))
            (folder / name).write_bytes(b"invalid")
            self.assertTrue(inspect_jar(folder / name, name))
            self.assertIn("Bad digest for " + name, verify(folder, expected))

    def test_release_rejects_partial_fabric_classes(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = folder / "src/main/java/demo/Helper.java"
            source.parent.mkdir(parents=True)
            source.touch()
            jar = folder / "simple_translate-26.1.2-fabric-9.9.9.jar"
            with ZipFile(jar, "w") as archive:
                archive.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0")
                archive.writestr("fabric.mod.json", json.dumps({
                    "id": "simple_translate", "version": "9.9.9",
                    "depends": {"fabricloader": ">=0.18.4", "minecraft": "26.1.2"},
                    "entrypoints": {"client": ["demo.Client"], "modmenu": ["demo.Menu"]},
                    "mixins": ["simple_translate.mixins.json"]
                }))
                archive.writestr("demo/Client.class", b"")
            errors = inspect_jar(jar, jar.name, folder)
            self.assertIn("Missing project class demo/Helper.class", errors)
            self.assertTrue(any("demo/Menu.class" in error for error in errors))

    def test_stale_module_cannot_enter_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            title = "# SimpleTranslate 9.9.9\n"
            (root / "README.md").write_text(title)
            notes = root / "docs/publishing/9.9.9/github-release-notes.md"
            notes.parent.mkdir(parents=True)
            notes.write_text(title)
            module = root / "fabric/SimpleTranslate-Fabric-1.20.1"
            module.mkdir(parents=True)
            (module / "gradle.properties").write_text("minecraft_version=1.20.1\nmod_version=9.9.8\n")
            with self.assertRaisesRegex(ValueError, "must use mod_version"):
                targets(root)

    def test_render_contracts(self):
        for project in targets().values():
            with self.subTest(project=project.name):
                src = project / "src/main/java/com/yourname/simpletranslate"
                if project.name.endswith("-1.12.2"):
                    if "Fabric" in project.name:
                        runtime = (src / "legacy/LegacyFabricRuntime.java").read_text()
                        self.assertIn("WORKER.execute", runtime)
                        self.assertIn("RETRY_AT", runtime)
                    else:
                        self.assertNotIn("System.arraycopy", (src / "mixin/TileEntitySignRendererMixin.java").read_text())
                        self.assertIn("RenderTooltipEvent$Pre;getX", (src / "mixin/GuiScreenTooltipMixin.java").read_text())
                        self.assertNotIn("CONTENT_HUD_FRAME_ACTIVE", (src / "gui/GuiTranslationController.java").read_text())
                    continue
                gui = (src / "feature/gui/GuiTranslationHelper.java").read_text()
                self.assertNotIn("CONTENT_HUD_FRAME_ACTIVE", gui)
                self.assertIn("itemRequestStarted()", gui)
                sign = (src / "feature/sign/SignTranslationHelper.java").read_text()
                self.assertNotIn("LAST_STABLE_RESULTS", sign)
                self.assertIn("shouldThrottle(signStateKey)", sign)
                self.assertIn("style.hashCode()", sign)
                hover = (src / "mixin/HoverTooltipMixin.java").read_text()
                if project.name.endswith("-1.16.5"):
                    self.assertIn("renderComponentTooltip", hover)
                    continue
                self.assertNotIn("getMessage(i, false)", sign)
                self.assertNotIn("lastRowComponents", hover)
                self.assertIn("CUSTOM_ITEM_FRAME", hover)
                if "setTooltipForNextFrameInternal" in hover:
                    self.assertIn("deferredTooltip == null || replaceExisting", hover)
                    if "NeoForge" in project.name:
                        self.assertIn("hasStack ||", hover)
                        self.assertIn("ItemStack stack, CallbackInfo ci", hover.split("renderPendingTranslationGlow", 1)[1].split("{", 1)[0])
                else:
                    self.assertLess(hover.index("simple_translate$acceptImmediateRows(components);"),
                                    hover.index("boolean itemSubmission ="))
                    self.assertNotIn("commitAcceptedTooltipClassification", hover)
                    if "NeoForge" in project.name:
                        self.assertIn("!tooltipStack.isEmpty()", hover)


if __name__ == "__main__":
    unittest.main()
