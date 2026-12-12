package com.yourname.simpletranslate.mixin;

import com.yourname.simpletranslate.SimpleTranslateForge1122;
import com.yourname.simpletranslate.feature.tooltip.TooltipTranslationGlowRenderer;
import com.yourname.simpletranslate.translation.TranslationEngine;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.FontRenderer;
import net.minecraft.item.ItemStack;
import net.minecraftforge.fml.client.config.GuiUtils;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyVariable;

import java.util.List;

/** Forge forwards the current stack to this overload, also for decorated lists. */
@Mixin(value = GuiUtils.class, remap = false)
public abstract class GuiScreenTooltipMixin {
    // After the cancellable Pre event, before line measurement and wrapping.
    @ModifyVariable(method = "drawHoveringText(Lnet/minecraft/item/ItemStack;Ljava/util/List;IIIIILnet/minecraft/client/gui/FontRenderer;)V",
            at = @At(value = "INVOKE", target = "Lnet/minecraftforge/client/event/RenderTooltipEvent$Pre;getX()I"),
            argsOnly = true, index = 1, require = 1)
    private static List<String> simpletranslate$translateItemTooltip(
            List<String> lines, ItemStack stack, List<String> original, int x, int y,
            int width, int height, int maxWidth, FontRenderer font) {
        if (stack == null || stack.isEmpty() || lines == null || lines.isEmpty()) return lines;
        TranslationEngine engine = SimpleTranslateForge1122.getEngine();
        if (engine == null || !engine.isConfigured()) return lines;
        List<String> translated = engine.translateTooltipLines(lines);
        TooltipTranslationGlowRenderer.renderPending(Minecraft.getMinecraft().currentScreen,
                font, translated, x, y);
        return translated;
    }
}
