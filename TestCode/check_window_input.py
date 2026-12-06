"""Hidden Win32 message regression; does not simulate a human hearing test."""
import ctypes as c
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch


def main():
    if os.name != 'nt':
        print('SKIP: native Windows HWND regression')
        return
    os.environ['SDL_AUDIODRIVER'] = 'dummy'
    import pico2d.pico2d as p
    from SourceCode import window_input as inputs
    from SourceCode.frame_timing import open_unsynced_canvas
    from SourceCode.play_mode import PlayMode
    from SourceCode.title_menu import show_title_menu

    user = c.WinDLL('user32')
    common = c.WinDLL('comctl32')
    callback = c.WINFUNCTYPE(c.c_ssize_t,c.c_void_p,c.c_uint,c.c_size_t,c.c_ssize_t,c.c_size_t,c.c_size_t)
    common.SetWindowSubclass.argtypes = (c.c_void_p,callback,c.c_size_t,c.c_size_t)
    common.RemoveWindowSubclass.argtypes = (c.c_void_p,callback,c.c_size_t)
    common.DefSubclassProc.argtypes = (c.c_void_p,c.c_uint,c.c_size_t,c.c_ssize_t)
    common.DefSubclassProc.restype = c.c_ssize_t
    user.SendMessageW.argtypes = (c.c_void_p,c.c_uint,c.c_size_t,c.c_ssize_t)
    user.SendMessageW.restype = c.c_ssize_t
    user.PostMessageW.argtypes = (c.c_void_p,c.c_uint,c.c_size_t,c.c_ssize_t)
    user.MapVirtualKeyW.argtypes = (c.c_uint,c.c_uint)
    observed = []
    intercept_shortcuts = False
    marker = 0x4a52

    @callback
    def lower(window,message,key,flags,subclass_id,data):
        observed.append((window,message,key,flags))
        # Prove delegation without opening a real menu or switching windows.
        if intercept_shortcuts and (message in (0x0106,0x0120)
                                   or message == 0x0104 and key in (9,0x73)):
            return marker
        return common.DefSubclassProc(window,message,key,flags)

    def hwnd_for(window):
        info = p.SDL_SysWMinfo()
        p.SDL_GetVersion(c.byref(info.version))
        assert p.SDL_GetWindowWMInfo(window,c.byref(info))
        return info.info.win.window

    def post_key(hwnd,key,down=True,system=False):
        scan = user.MapVirtualKeyW(key,0)
        flags = 1 | scan<<16 | (0 if down else 3<<30)
        assert user.PostMessageW(hwnd,(0x0104 if system else 0x0100)+(not down),key,flags)

    create = p.SDL_CreateWindow
    with patch.object(p,'SDL_CreateWindow',lambda title,x,y,w,h,flags:
                      create(title,x,y,w,h,(flags & ~p.SDL_WINDOW_SHOWN)|p.SDL_WINDOW_HIDDEN)):
        open_unsynced_canvas(p,1280,800)
    assert not p.SDL_GetWindowFlags(p.window) & p.SDL_WINDOW_SHOWN
    hwnd = hwnd_for(p.window)
    app = other = None
    try:
        assert common.SetWindowSubclass(hwnd,lower,731,0)
        # Baseline: original SDL/DefWindowProc receives stray system characters.
        user.SendMessageW(hwnd,0x0106,ord('w'),1 | 0x11<<16)
        assert any(m == 0x0106 for _,m,_,_ in observed)
        observed.clear()
        inputs.disable_text_input(p)
        with patch.object(c,'WinDLL',side_effect=AssertionError('duplicate registration')):
            inputs._quiet_game_syschars(hwnd)
        assert hwnd in inputs._subclass_windows and not p.SDL_IsTextInputActive()
        intercept_shortcuts = True
        chars = [*map(ord,'wWazAZ019 !가'),13,27,0,0x1f642]
        for char in chars:
            assert user.SendMessageW(hwnd,0x0106,char,1) == 0
        assert not observed, 'non-Alt SYSCHAR reached the original procedure'
        for char in chars:
            assert user.SendMessageW(hwnd,0x0106,char,1 | 1<<29) == marker
        assert len(observed) == len(chars), 'real Alt character was consumed'
        # Alt+Space, Alt+Tab, Alt+F4 and MENUCHAR all retain their lower chain.
        assert user.SendMessageW(hwnd,0x0106,32,1 | 0x39<<16 | 1<<29) == marker
        for key in (9,0x73):
            assert user.SendMessageW(hwnd,0x0104,key,1 | 1<<29) == marker
        assert user.SendMessageW(hwnd,0x0120,ord('x'),0) == marker
        other = p.SDL_CreateWindow(b'Unfiltered hidden window',0,0,64,64,p.SDL_WINDOW_HIDDEN)
        other_hwnd = hwnd_for(other)
        assert common.SetWindowSubclass(other_hwnd,lower,731,0)
        assert user.SendMessageW(other_hwnd,0x0106,ord('w'),1) == marker
        p.SDL_DestroyWindow(other)
        other = None
        print('PASS: original procedure baseline; every non-Alt SYSCHAR consumed; real Alt/other HWND/menu delegated; registration once')

        root = Path(__file__).resolve().parents[1]
        with TemporaryDirectory(prefix='2dgp-window-input-') as output:
            present = p.SDL_RenderPresent
            sent = False
            def enter_title(renderer):
                nonlocal sent
                present(renderer)
                if not sent:
                    sent = True
                    post_key(hwnd,13,system=True)
                    post_key(hwnd,13,False,system=True)
            with patch.object(p,'SDL_RenderPresent',enter_title):
                assert show_title_menu(root)
            app = PlayMode(root,SimpleNamespace(seed=117,smoke=True,overview=False,trap_preview=False),
                           output=Path(output))
            app.mouse.capture = lambda *args: None
            g = app.game
            x,y = int(g.player.x),int(g.player.y)
            directions = ((1,0,0x53),(-1,0,0x57),(0,1,0x41),(0,-1,0x44))
            dx,dy,key = next((dx,dy,key) for dx,dy,key in directions if not g.solid(x+dx,y+dy))
            start = g.player.x,g.player.y
            for system in (False,True):
                post_key(hwnd,key,system=system)
                app.handle_events()
                assert key+32 in app.held
                for _ in range(6):app.update(.02)
                post_key(hwnd,key,False,system)
                app.handle_events()
                assert key+32 not in app.held
            assert abs((g.player.x-start[0])*dx+(g.player.y-start[1])*dy - 12*.02*g.presentation.data['movement']['walk_tiles_per_second']) < 1e-6
            g.player.x,g.player.y = g.trap_cell[0]+.5,g.trap_cell[1]+.5
            for key,system in ((0x46,True),(0x08,False)):
                post_key(hwnd,key,system=system);post_key(hwnd,key,False,system)
                app.handle_events();app.update(.02)
                assert g.state == ('trap' if key == 0x46 else 'explore')
            assert not app.held
            print('PASS: native SYSKEYDOWN/UP and plain keys keep SDL movement, title Enter, F entry and Backspace return')
            app.finish()
            app = None
        common.RemoveWindowSubclass(hwnd,lower,731)
    finally:
        if app:app.finish()
        if other:p.SDL_DestroyWindow(other)
        p.close_canvas()
    assert hwnd not in inputs._subclass_windows, 'destroyed HWND retained its subclass'
    print('PASS: WM_NCDESTROY removes the game subclass; temporary session cleaned')


if __name__ == '__main__':
    main()
