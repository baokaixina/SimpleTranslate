"""Create an isolated NeoForge 26.1.2 client with a recording translation double.

Run python scripts/client_smoke/prepare.py NEW_FOLDER, then run the copy's
Gradle runClient task using JDK 25. Create a temporary single-player world.
Only the last SMOKE ... PASS marker plus absence of SMOKE FAIL indicates
success. The client exits after the checks. Never reuse a player profile.
"""
from pathlib import Path
import shutil
import sys

here = Path(__file__).resolve().parent
project = here.parents[1] / "neoforge/SimpleTranslate-NeoForge-26.1.2"
dest = Path(sys.argv[1]).resolve()
dest.mkdir(parents=True, exist_ok=False)
for name in ("gradle", "src"):
    shutil.copytree(project / name, dest / name)
for name in ("build.gradle", "settings.gradle", "gradlew", "gradlew.bat", "gradle.properties"):
    shutil.copy2(project / name, dest / name)

package = dest / "src/main/java/com/yourname/simpletranslate"
shutil.copy2(here / "Smoke.java", package / "Smoke.java")


def replace(name, old, new):
    path = package / name
    source = path.read_text(encoding="utf-8")
    if source.count(old) != 1:
        raise RuntimeError(f"Check test insertion point in {path}")
    path.write_text(source.replace(old, new), encoding="utf-8")


tick = "private static void onClientTick(ClientTickEvent.Post event) {"
replace("SimpleTranslateClientBootstrap.java", tick, tick + "\n        Smoke.run();")
replace("core/DirectSurfaceTranslator.java",
        'return translateComponentsAsync(components, surface, role, fixedLayout, context, "", "");',
        "return com.yourname.simpletranslate.Smoke.mock(components, surface);")
