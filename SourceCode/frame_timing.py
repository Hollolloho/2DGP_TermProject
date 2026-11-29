"""Frame pacing and bounded simulation steps shared by the game loops."""
import ctypes
import math
import time

TARGET_FPS = 144
MAX_UPDATE_SECONDS = .05
MAX_CATCHUP_SECONDS = .25


def advance_frame(update, seconds):
    seconds = min(MAX_CATCHUP_SECONDS,max(0.,seconds))
    count = max(1, math.ceil(seconds/MAX_UPDATE_SECONDS))
    for _ in range(count):
        update(seconds/count)


class FramePacer:
    def __init__(self, sdl):
        self.sdl = sdl
        self.next_frame = None
        info = sdl.SDL_RendererInfo()
        assert sdl.SDL_GetRendererInfo(sdl.renderer, ctypes.byref(info)) == 0
        self.vsync = bool(info.flags & sdl.SDL_RENDERER_PRESENTVSYNC
                          and info.flags & sdl.SDL_RENDERER_ACCELERATED)

    def wait(self, started):
        if self.vsync:
            return
        period = 1/TARGET_FPS
        if self.next_frame is None or started > self.next_frame+period:
            self.next_frame = started
        self.next_frame += period
        remaining_ms = int((self.next_frame-time.perf_counter())*1000)
        if remaining_ms > 0:
            self.sdl.SDL_Delay(remaining_ms)
