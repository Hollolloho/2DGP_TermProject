"""Display and mixer preferences shared by the title and play menus."""
import ctypes
from dataclasses import asdict, dataclass, replace
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import pico2d.pico2d as p


@dataclass(frozen=True)
class Options:
    resolution: tuple
    fullscreen: bool
    music: int
    sfx: int

    @classmethod
    def parse(cls, data):
        size = tuple(data['resolution'])
        if len(size) != 2 or not all(type(x) is int and 320 <= x <= 16384 for x in size):
            raise ValueError('Invalid resolution')
        if type(data['fullscreen']) is not bool or not all(
                type(data[k]) is int and 0 <= data[k] <= 100 for k in ('music', 'sfx')):
            raise ValueError('Invalid preferences')
        return cls(size, data['fullscreen'], data['music'], data['sfx'])


class UserSettings:
    def __init__(self, project, profile=None):
        defaults = json.loads((project/'config/preferences.json').read_text(encoding='utf-8'))
        self.window_sizes = [tuple(size) for size in defaults['window_sizes']]
        self.path = profile or project/'output/settings.json'
        self.current = Options.parse(defaults)
        try:
            self.current = Options.parse(json.loads(self.path.read_text(encoding='utf-8')))
        except (OSError, TypeError, KeyError, ValueError):
            pass

    def save(self, value):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = None
        try:
            with NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.path.parent,
                                    prefix='.settings-', suffix='.tmp', delete=False) as stream:
                temp = Path(stream.name)
                json.dump(asdict(value), stream, indent=2)
                stream.write('\n')
            os.replace(temp, self.path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
        self.current = value


def fullscreen_modes():
    display = max(0, p.SDL_GetWindowDisplayIndex(p.window))
    desktop = p.SDL_DisplayMode()
    if p.SDL_GetDesktopDisplayMode(display, ctypes.byref(desktop)) < 0:
        raise RuntimeError('화면 정보를 읽을 수 없습니다.')
    modes = {}
    for i in range(p.SDL_GetNumDisplayModes(display)):
        mode = p.SDL_DisplayMode()
        if p.SDL_GetDisplayMode(display, i, ctypes.byref(mode)) < 0:
            continue
        size = mode.w, mode.h
        if min(size) < 480:
            continue
        if size not in modes or abs(mode.refresh_rate-desktop.refresh_rate) < abs(modes[size].refresh_rate-desktop.refresh_rate):
            modes[size] = mode
    modes.setdefault((desktop.w, desktop.h), desktop)
    return modes, (desktop.w, desktop.h)


def set_display(value, *, startup=False):
    """Select an actual monitor mode. Keep the existing renderer and game textures."""
    if value.fullscreen:
        modes, native = fullscreen_modes()
        size = value.resolution
        if size not in modes:
            if not startup:
                raise RuntimeError('이 모니터에서 사용할 수 없는 해상도입니다.')
            size = native
        if p.SDL_SetWindowDisplayMode(p.window, ctypes.byref(modes[size])) < 0:
            raise RuntimeError('전체화면 해상도를 변경할 수 없습니다.')
        if p.SDL_SetWindowFullscreen(p.window, p.SDL_WINDOW_FULLSCREEN) < 0:
            raise RuntimeError('전체화면으로 전환할 수 없습니다.')
        return replace(value, resolution=size)
    if p.SDL_SetWindowFullscreen(p.window, 0) < 0:
        raise RuntimeError('창 모드로 전환할 수 없습니다.')
    p.SDL_SetWindowSize(p.window, *value.resolution)
    return value
