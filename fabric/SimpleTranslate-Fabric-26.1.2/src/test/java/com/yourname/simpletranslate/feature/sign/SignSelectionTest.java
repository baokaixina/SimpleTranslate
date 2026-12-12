package com.yourname.simpletranslate.feature.sign;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class SignSelectionTest {
    @Test void changesInFormattingOrLinePlacementInvalidateSelection() {
        String green = SignTranslationHelper.createSelectionSignature(new String[]{"§aOpen", "", "", ""});
        String blue = SignTranslationHelper.createSelectionSignature(new String[]{"§bOpen", "", "", ""});
        String second = SignTranslationHelper.createSelectionSignature(new String[]{"", "§aOpen", "", ""});
        assertNotEquals(green, blue);
        assertNotEquals(green, second);
    }
}
