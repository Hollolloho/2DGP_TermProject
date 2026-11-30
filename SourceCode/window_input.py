"""Keep movement keys out of text composition in the game's SDL window."""
import ctypes


_SUBCLASS_ID = 0x32444750
_subclass_callback = None
_subclass_windows = set()


def _quiet_game_syschars(hwnd):
    """Consume stray system characters without swallowing real Alt shortcuts."""
    global _subclass_callback
    if hwnd in _subclass_windows:
        return
    common = ctypes.WinDLL('comctl32', use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_uint,
                                      ctypes.c_size_t, ctypes.c_ssize_t,
                                      ctypes.c_size_t, ctypes.c_size_t)
    common.SetWindowSubclass.argtypes = (ctypes.c_void_p, callback_type, ctypes.c_size_t, ctypes.c_size_t)
    common.RemoveWindowSubclass.argtypes = (ctypes.c_void_p, callback_type, ctypes.c_size_t)
    common.DefSubclassProc.argtypes = (ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t)
    common.DefSubclassProc.restype = ctypes.c_ssize_t
    if _subclass_callback is None:
        @callback_type
        def procedure(window, message, char, flags, subclass_id, data):
            # Physical plain keys were observed as SYSCHAR with no Alt context.
            # Key down/up and real Alt (bit 29) keep their original SDL/Win32 path.
            if message == 0x0106 and not flags & (1 << 29):
                return 0
            elif message == 0x0082:  # WM_NCDESTROY
                common.RemoveWindowSubclass(window, _subclass_callback, subclass_id)
                _subclass_windows.discard(window)
            return common.DefSubclassProc(window, message, char, flags)
        # Native Windows calls outlive disable_text_input and focus callbacks.
        _subclass_callback = procedure
    if not common.SetWindowSubclass(hwnd, _subclass_callback, _SUBCLASS_ID, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    _subclass_windows.add(hwnd)


def disable_text_input(p):
    p.SDL_StopTextInput()
    if p.SDL_GetCurrentVideoDriver() != b'windows':
        return
    # SDL2 stops the IME on its keyboard-focus window. At startup that
    # window can still be null while our HWND already has an input context.
    info = p.SDL_SysWMinfo()
    p.SDL_GetVersion(ctypes.byref(info.version))
    if p.SDL_GetWindowWMInfo(p.window, ctypes.byref(info)) and info.subsystem == p.SDL_SYSWM_WINDOWS:
        associate = ctypes.windll.imm32.ImmAssociateContext
        associate.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
        associate.restype = ctypes.c_void_p
        associate(info.info.win.window, None)
        _quiet_game_syschars(info.info.win.window)
