package com.yourname.simpletranslate.compat;

import org.lwjgl.sdl.SDLMouse;

/** Minecraft 26.3 replaced GLFW with SDL3; mouse buttons are queried via SDL_GetMouseState. */
public final class Input26 {
    private Input26() {}

    /** Returns true while the given 1-based SDL mouse button is held. */
    public static boolean isMouseButtonDown(int button) {
        if (button < 1 || button > 32) return false;
        try {
            return (SDLMouse.SDL_GetMouseState(null, null) & (1 << (button - 1))) != 0;
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean isLeftMouseDown() {
        return isMouseButtonDown(1);
    }
}
