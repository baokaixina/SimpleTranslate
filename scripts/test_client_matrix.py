"""Fast checks for the independently built ports. Run with python -m unittest discover -s scripts."""
from pathlib import Path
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
