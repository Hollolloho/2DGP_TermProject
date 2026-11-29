"""Frame pacing and bounded simulation steps shared by the game loops."""
import ctypes
import math
import time

TARGET_FPS = 144
MAX_UPDATE_SECONDS = .05
MAX_CATCHUP_SECONDS = .25


def open_unsynced_canvas(sdl, width, height):
    # Override inherited SDL_RENDER_VSYNC before pico2d's first two presents.
    sdl.SDL_SetHintWithPriority(b'SDL_RENDER_VSYNC', b'0', sdl.SDL_HINT_OVERRIDE)
    sdl.open_canvas(width, height, sync=False)
    if not sdl.renderer:
        sdl.renderer = sdl.SDL_CreateRenderer(sdl.window, -1, sdl.SDL_RENDERER_SOFTWARE)
    assert sdl.renderer, sdl.SDL_GetError()
    assert sdl.SDL_RenderSetVSync(sdl.renderer, 0) == 0, sdl.SDL_GetError()
    info = sdl.SDL_RendererInfo()
    assert sdl.SDL_GetRendererInfo(sdl.renderer, ctypes.byref(info)) == 0
    assert not info.flags & sdl.SDL_RENDERER_PRESENTVSYNC
    print(f'[SDL] renderer={info.name.decode()} flags={info.flags:#x} '
          f'vsync=OFF target_fps={TARGET_FPS}', flush=True)


def advance_frame(update, seconds):
    seconds = min(MAX_CATCHUP_SECONDS,max(0.,seconds))
    count = max(1, math.ceil(seconds/MAX_UPDATE_SECONDS))
    for _ in range(count):
        update(seconds/count)


class FramePacer:
    def __init__(self):
        self.next_frame = None

    def wait(self, started):
        period = 1/TARGET_FPS
        if self.next_frame is None or started > self.next_frame+period:
            self.next_frame = started
        self.next_frame += period
        remaining = self.next_frame-time.perf_counter()
        if remaining > 0:
            time.sleep(remaining)
