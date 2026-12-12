package com.yourname.simpletranslate.mixin;

import com.yourname.simpletranslate.feature.sign.SignContextSelectionManager;
import net.minecraft.client.renderer.tileentity.TileEntitySignRenderer;
import net.minecraft.tileentity.TileEntitySign;
import net.minecraft.util.text.ITextComponent;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;

@Mixin(TileEntitySignRenderer.class)
public abstract class TileEntitySignRendererMixin {
    // In 14.23.5.2860 the first two reads check length and null. The third
    // supplies the line for wrapping. Never replace the block entity's array.
    @Redirect(method = "render(Lnet/minecraft/tileentity/TileEntitySign;DDDFIF)V",
            at = @At(value = "FIELD", ordinal = 2,
                    target = "Lnet/minecraft/tileentity/TileEntitySign;signText:[Lnet/minecraft/util/text/ITextComponent;"),
            require = 1)
    private ITextComponent[] simpletranslate$renderLines(TileEntitySign sign) {
        ITextComponent[] translated = SignContextSelectionManager.translatedForRender(sign);
        return translated != null && translated.length == sign.signText.length ? translated : sign.signText;
    }
}
