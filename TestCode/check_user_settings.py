"""Exercise title and in-game preferences with real SDL events and an isolated profile."""
import ctypes
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import pico2d.pico2d as p
from SourceCode.frame_timing import open_unsynced_canvas
from SourceCode.play_mode import PlayMode
from SourceCode.title_menu import show_title_menu
from SourceCode.user_settings import UserSettings


def key(code):
    for kind in (p.SDL_KEYDOWN, p.SDL_KEYUP):
        event = p.SDL_Event()
        event.type = kind
        event.key.keysym.sym = code
        assert p.SDL_PushEvent(ctypes.byref(event)) == 1


def click(x,y):
    for kind in (p.SDL_MOUSEBUTTONDOWN, p.SDL_MOUSEBUTTONUP):
        event = p.SDL_Event()
        event.type = kind
        event.button.button = p.SDL_BUTTON_LEFT
        event.button.x,event.button.y = x,y
        assert p.SDL_PushEvent(ctypes.byref(event)) == 1


def run():
    project = Path(__file__).resolve().parents[1]
    with TemporaryDirectory() as temp:
        profile = Path(temp)/'settings.json'
        prefs = UserSettings(project, profile)
        assert prefs.current.fullscreen and prefs.current.resolution == (1920,1080)
        open_unsynced_canvas(p,1280,800)
        present = p.SDL_RenderPresent
        stage = 0

        def title_frame(renderer):
            nonlocal stage
            present(renderer)
            stage += 1
            if stage == 1:
                key(p.SDLK_DOWN); key(p.SDLK_DOWN); key(p.SDLK_RETURN)
            elif stage == 2:
                key(p.SDLK_RIGHT)  # windowed
                key(p.SDLK_DOWN); key(p.SDLK_LEFT)  # 1600×900
                key(p.SDLK_DOWN); key(p.SDLK_LEFT)
                key(p.SDLK_DOWN); key(p.SDLK_LEFT); key(p.SDLK_LEFT)
                key(p.SDLK_DOWN); key(p.SDLK_RETURN)
            elif stage == 3:
                key(p.SDLK_UP); key(p.SDLK_UP); key(p.SDLK_RETURN)
            assert stage < 12

        try:
            with patch.object(p,'SDL_RenderPresent',title_frame):
                assert show_title_menu(project,prefs)
            saved = UserSettings(project,profile).current
            assert saved == prefs.current and saved.resolution == (1600,900) and not saved.fullscreen
            assert (saved.music,saved.sfx) == (95,90)
            w,h=ctypes.c_int(),ctypes.c_int()
            p.SDL_GetWindowSize(p.window,ctypes.byref(w),ctypes.byref(h))
            assert (w.value,h.value) == saved.resolution
            args=SimpleNamespace(seed=117,smoke=True,overview=False,trap_preview=False,test_course=True,preferences=prefs)
            app = PlayMode(project,args,output=Path(temp)/'session')
            try:
                key(p.SDLK_F2); app.handle_events()
                assert app.settings_menu is not None
                now=app.game.time
                app.update(1.0)
                assert app.game.time==now
                app.render(1/60)
                # At 1600×900 the 1280×800 menu occupies 1440×900, centered at x=80.
                click(80+round(591*1.125),round(393*1.125))
                app.handle_events()
                assert app.audio.music.get_volume()==0 and app.audio.hit.get_volume()==round(66*.9)
                click(80+round(591*1.125),round(460*1.125))
                app.handle_events()
                assert app.audio.hit.get_volume()==0 and app.audio.roll.get_volume()==0
                key(p.SDLK_ESCAPE); key(p.SDLK_w); app.handle_events()
                assert app.settings_menu is None and app.running and not app.held
                assert app.audio.music.get_volume()==round(22*.95) and app.audio.hit.get_volume()==round(66*.9)
                key(p.SDLK_F2);app.handle_events()
                click(80+round(726*1.125),round(393*1.125))
                app.handle_events()
                expect=app.settings_menu.draft.music
                assert 49<=expect<=51
                click(80+round(640*1.125),round(554*1.125));app.handle_events()
                assert app.settings_menu is None and UserSettings(project,profile).current.music==expect
                key(p.SDLK_m);app.handle_events()
                app.render(1/60)
                assert app.view.tool_action=='map'
                for _ in range(24): app.update(1/60)
                app.render(1/60)
                assert app.view.map_visible
                key(p.SDLK_ESCAPE);app.handle_events()
                assert app.pause_menu and app.game.map_open
                key(p.SDLK_DOWN); key(p.SDLK_RETURN);app.handle_events()
                assert not app.game.map_open and app.menu is None
                key(p.SDLK_ESCAPE);app.handle_events()
                key(p.SDLK_DOWN);key(p.SDLK_RETURN);app.handle_events()
                assert app.settings_menu and app.pause_menu
                key(p.SDLK_ESCAPE);app.handle_events()
                assert app.menu is app.pause_menu
                key(p.SDLK_ESCAPE);app.handle_events()
                assert app.menu is None
                for close_kind in ('x','window','quit','menu'):
                    if close_kind=='x':key(p.SDLK_x)
                    elif close_kind=='menu':
                        key(p.SDLK_ESCAPE);app.handle_events();key(p.SDLK_UP);key(p.SDLK_RETURN)
                    else:
                        event=p.SDL_Event()
                        event.type=p.SDL_WINDOWEVENT if close_kind=='window' else p.SDL_QUIT
                        if close_kind=='window':event.window.event=p.SDL_WINDOWEVENT_CLOSE
                        p.SDL_PushEvent(ctypes.byref(event))
                    app.handle_events()
                    assert app.running and app.exit_menu
                    now=app.game.time;app.update(.25);assert app.game.time==now
                    key(p.SDLK_RETURN);app.handle_events()  # default is cancel
                    assert app.running and not app.exit_menu
                assert app.menu is app.pause_menu
                key(p.SDLK_UP);key(p.SDLK_RETURN);app.handle_events()
                assert not app.running and app.return_to_title
                print('PASS: settings, saved resize and mixer levels, map book, Esc pause, return to title and cancel all four quit paths.')
            finally:
                app.finish()
        finally:
            p.close_canvas()


if __name__ == '__main__':
    run()
