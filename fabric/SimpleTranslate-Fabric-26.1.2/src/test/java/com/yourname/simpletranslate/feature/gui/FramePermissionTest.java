package com.yourname.simpletranslate.feature.gui;

import com.yourname.simpletranslate.config.ModConfig.GuiTranslationMode;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class FramePermissionTest {
    @Test void cachedScreensAndHudDoNotImplicitlyGrantAnotherRequest() {
        assertTrue(GuiTranslationHelper.shouldOpenScreenFrame(false, true, GuiTranslationMode.SHORTCUT));
        for (boolean hud : new boolean[]{true, false}) {
            assertFalse(GuiTranslationHelper.shouldAutomaticallyRequest(hud, false, GuiTranslationMode.SHORTCUT));
            assertTrue(GuiTranslationHelper.shouldAutomaticallyRequest(hud, false, GuiTranslationMode.AUTO));
            assertFalse(GuiTranslationHelper.shouldAutomaticallyRequest(hud, true, GuiTranslationMode.AUTO));
        }
    }
}
