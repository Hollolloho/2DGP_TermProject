"""Frame pacing and elapsed-time conservation under slow rendering."""
import math
from unittest.mock import patch
from SourceCode.frame_timing import advance_frame, FramePacer
from .check_guardian_fsm import arena
from SourceCode.maze_model import WALK_TILES_PER_SECOND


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
        assert math.isclose(g.time,1.) and math.isclose(g.player.x-x,WALK_TILES_PER_SECOND)
    g=arena()
    for _ in range(6):
        advance_frame(g.update,.25)
    assert g.player.hp==85 and g.guard_state=='attack'
    assert math.isclose(g.time,1.5)
    g=arena();g.guard_hp=0
    advance_frame(g.update,120.)
    assert math.isclose(g.time,.25) and g.phase == 0
    pacer=FramePacer()
    with patch('SourceCode.frame_timing.time.perf_counter',return_value=.001), patch('SourceCode.frame_timing.time.sleep') as sleep:
        pacer.wait(0.)
        sleep.assert_called_once()
        assert math.isclose(sleep.call_args.args[0],1/144-.001)
    with patch('SourceCode.frame_timing.time.perf_counter',return_value=.02), patch('SourceCode.frame_timing.time.sleep') as sleep:
        pacer.wait(0.)
        sleep.assert_not_called()
    print('PASS: 30/60/120/144Hz and 100/200ms frames conserve time/movement and the 450ms hit; 250ms catch-up limit after 120s suspension, 144Hz pacing uses high-resolution sleep for the remaining budget.')


if __name__=='__main__':
    run()
