package com.yourname.simpletranslate;

import com.yourname.simpletranslate.config.ModConfig;
import com.yourname.simpletranslate.core.ComponentListTranslationResult;
import com.yourname.simpletranslate.feature.gui.GuiTranslationHelper;
import com.yourname.simpletranslate.feature.sign.SignTranslationHelper;
import com.yourname.simpletranslate.keybind.ModKeyBindings;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import net.minecraft.client.Minecraft;
import net.minecraft.network.chat.Component;

public class Smoke {
  static int calls, ticks;
  static List<String> lastRows = List.of();

  public static CompletableFuture<ComponentListTranslationResult> mock(
      List<Component> rows, String surface) {
    if (surface.startsWith("hud.visible_frame.") || surface.contains("tooltip")) {
      calls++;
      lastRows = rows.stream().map(Component::getString).toList();
    }
    System.out.println("SMOKE request " + surface + " " + rows);
    return CompletableFuture.completedFuture(
        new ComponentListTranslationResult(
            rows.stream().map(c -> (Component) Component.literal("测试译文")).toList(), true, true));
  }

  static void frame(String s) {
    GuiTranslationHelper.beginHudFrame();
    GuiTranslationHelper.translateVisible(Component.literal(s));
    GuiTranslationHelper.endHudFrame(null);
  }

  static void run() {
    var mc = Minecraft.getInstance();
    if (mc.level == null || mc.getOverlay() != null || mc.screen != null || ++ticks != 40) return;
    try {
      ModConfig.GLOBAL_ENABLED.set(true);
      ModConfig.CONTENT_GUI_ENABLED.set(true);
      ModConfig.CONTENT_GUI_MODE.set(ModConfig.GuiTranslationMode.SHORTCUT);
      ModConfig.CONTENT_HUD_FRAME_ACTIVE.set(true);
      GuiTranslationHelper.clearLocalState();
      for (int i = 0; i < 100; i++) frame("Changing weather " + i);
      System.out.println("SMOKE idle=" + calls);
      if (calls != 0
          || !ModKeyBindings.handleTranslateGuiKey(
              new net.minecraft.client.input.KeyEvent(75, 0, 0)))
        throw new AssertionError("idle or K");
      frame("Ancient stone castle");
      if (calls != 1) throw new AssertionError("key");
      for (int i = 0; i < 100; i++) frame("Changed weather " + i);
      if (calls != 1) throw new AssertionError("continued");
      System.out.println("SMOKE HUD PASS 0/1/1");
      ModConfig.TOOLTIP_ITEM_ENABLED.set(true);
      ModConfig.TOOLTIP_ITEM_TRIGGER_MODE.set(ModConfig.TooltipTriggerMode.SHORTCUT);
      var stack = new net.minecraft.world.item.ItemStack(net.minecraft.world.item.Items.DIAMOND);
      var rows = new java.util.ArrayList<Component>();
      rows.add(Component.literal("Ancient crystal"));
      for (int i = 0; i < 4; i++) {
        var graphics =
            new net.minecraft.client.gui.GuiGraphicsExtractor(
                mc, new net.minecraft.client.renderer.state.gui.GuiRenderState(), 100, 100);
        if (i == 1 || i == 3)
          com.yourname.simpletranslate.feature.tooltip.TooltipTranslationTriggerState
              .armShortcutRequest();
        if (i == 2) rows.add(Component.literal("Expanded power bonus"));
        if (i < 2)
          graphics.setTooltipForNextFrame(
              mc.font, rows, java.util.Optional.empty(), stack, 100, 100);
        else graphics.setComponentTooltipForNextFrame(mc.font, rows, 100, 100, stack);
        graphics.extractDeferredElements(100, 100, 0f);
        if (calls != 1 + (i + 1) / 2) throw new AssertionError("tooltip " + i + " calls " + calls);
      }
      if (!lastRows.equals(List.of("Ancient crystal", "Expanded power bonus")))
        throw new AssertionError("expanded rows " + lastRows);
      System.out.println("SMOKE TOOLTIP PASS 0/1/1/2");
      var custom =
          new net.minecraft.client.gui.screens.inventory.tooltip.ClientTooltipComponent() {
            public int getWidth(net.minecraft.client.gui.Font font) {
              return 70;
            }

            public int getHeight(net.minecraft.client.gui.Font font) {
              return 10;
            }

            public void extractText(
                net.minecraft.client.gui.GuiGraphicsExtractor g,
                net.minecraft.client.gui.Font font,
                int x,
                int y) {
              g.text(font, Component.literal("Custom mana"), x, y, -1);
            }
          };
      var graphics =
          new net.minecraft.client.gui.GuiGraphicsExtractor(
              mc, new net.minecraft.client.renderer.state.gui.GuiRenderState(), 100, 100);
      com.yourname.simpletranslate.feature.tooltip.TooltipTranslationTriggerState
          .armShortcutRequest();
      graphics.tooltip(
          mc.font,
          List.of(custom),
          100,
          100,
          net.minecraft.client.gui.screens.inventory.tooltip.DefaultTooltipPositioner.INSTANCE,
          null,
          stack);
      if (calls != 4 || !lastRows.equals(List.of("Custom mana"))) throw new AssertionError("custom calls " + calls);
      System.out.println("SMOKE CUSTOM PASS");
      ModConfig.CONTENT_SIGN_CONTEXT_MODE.set(ModConfig.SignContextMode.AUTO);
      var sign =
          new net.minecraft.world.level.block.entity.SignBlockEntity(
              net.minecraft.core.BlockPos.ZERO,
              net.minecraft.world.level.block.Blocks.OAK_SIGN.defaultBlockState()) {
            net.minecraft.world.level.block.entity.SignText text =
                new net.minecraft.world.level.block.entity.SignText()
                    .setMessage(0, Component.literal("Ancient tower"));

            @Override
            public net.minecraft.world.level.block.entity.SignText getText(boolean front) {
              return text;
            }
          };
      var first = SignTranslationHelper.getTranslatedLinesWithState(sign, true, mc.level);
      var second = SignTranslationHelper.getTranslatedLinesWithState(sign, true, mc.level);
      if (!first.isTranslating || second.isTranslating || second.lines != null)
        throw new AssertionError("failure throttle");
      sign.text =
          sign.text.setMessage(
              0, Component.literal("Ancient tower").withStyle(net.minecraft.ChatFormatting.GREEN));
      if (!SignTranslationHelper.getTranslatedLinesWithState(sign, true, mc.level).isTranslating)
        throw new AssertionError("style");
      if (!SignTranslationHelper.getTranslatedLinesWithState(sign, false, mc.level).isTranslating)
        throw new AssertionError("side");
      System.out.println("SMOKE SIGN PASS cooldown/style/side");
    } catch (Throwable t) {
      System.out.println("SMOKE FAIL " + t);
      t.printStackTrace();
    } finally {
      mc.stop();
    }
  }
}
