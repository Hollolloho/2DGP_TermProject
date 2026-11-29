"""Frame pacing and elapsed-time conservation under slow rendering."""
import math
from unittest.mock import patch
from SourceCode.frame_timing import advance_frame, FramePacer
from .check_guardian_fsm import arena
from SourceCode.maze_model import WALK_SPEED


def run():
    for seconds in (0.,.001,.05,.1,.2,.451,1.25,120.):
        steps=[]
        advance_frame(steps.append,seconds)
        assert steps and max(steps)<=.05 and math.isclose(sum(steps),min(seconds,.25))
    for step in (1/30,1/60,1/120,1/144,.1,.2):
        g=arena();g.guard_hp=0
        x=g.player.x
        for _ in range(n:=round(1/step)):
            advance_frame(lambda dt:g.update(dt,1,0),1/n)
        assert math.isclose(g.time,1.) and math.isclose(g.player.x-x,2.5)
    g=arena()
    for _ in range(6):
        advance_frame(g.update,.25)
    assert g.player.hp==85 and g.guard_state=='attack'
    assert math.isclose(g.time,1.5)
    g=arena();g.guard_hp=0
    advance_frame(g.update,120.)
    assert math.isclose(g.time,.25) and g.phase == 0
    # A renderer with real VSync supplies its own pacing.
    pacer=object.__new__(FramePacer);pacer.vsync=True
    with patch('SourceCode.frame_timing.time.perf_counter',side_effect=AssertionError('extra VSync delay')):
        pacer.wait(0.)
    class SDL:
        def __init__(self):self.delays=[]
        def SDL_Delay(self,ms):self.delays.append(ms)
    pacer.sdl=SDL();pacer.vsync=False;pacer.next_frame=None
    with patch('SourceCode.frame_timing.time.perf_counter',return_value=.001):
        pacer.wait(0.)
    assert pacer.sdl.delays==[5]
    with patch('SourceCode.frame_timing.time.perf_counter',return_value=.02):
        pacer.wait(0.)
    assert pacer.sdl.delays==[5]
    print('PASS: 30/60/120/144Hz and 100/200ms frames conserve time/movement and the 450ms hit; 250ms catch-up limit after 120s suspension, VSync has no extra wait, unsynced pacing uses remaining budget.')


if __name__=='__main__':
    run()
