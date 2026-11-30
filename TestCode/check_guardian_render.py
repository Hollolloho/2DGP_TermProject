"""Real SDL guardian frames, overhangs and 450ms hit synchronization."""
import os
import ctypes
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from SourceCode.maze_model import GUARD_WINDUP, GUARD_ATTACK_SECONDS
from .check_guardian_fsm import arena


def run(app):
    import pico2d.pico2d as p
    original, view = app.game, app.view
    try:
        for facing in ('sw','nw','se','ne'):
            walk = view.guardian_clips['walk_'+facing]
            attack = view.guardian_clips['attack_'+facing]
            assert sum(walk['durations_ms']) == walk['total_duration_ms'] == 500
            assert walk['cycle_distance_tiles'] == 1.
            assert sum(attack['durations_ms']) == attack['total_duration_ms'] == GUARD_ATTACK_SECONDS*1000
            assert attack['events'] == [{'name':'hit','frame':3,'at_ms':GUARD_WINDUP*1000}]
        texture = view.images['guardian']
        for item in view.atlases['guardian'].values():
            assert item['pivot'] == [32,54]
            for part in (item,*item.get('overhangs',())):
                x,y,w,h = part['rect']
                assert 0 <= x < x+w <= texture.w and 0 <= y < y+h <= texture.h

        def advance(seconds):
            for _ in range(count := max(1,math.ceil(seconds/.01))):
                app.update(seconds/count)

        def render(frame):
            with patch.object(view,'atlas',wraps=view.atlas) as atlas:
                app.render(.01)
            calls = [call for call in atlas.call_args_list if call.args[2] == 'guardian']
            assert len(calls) == 1 and calls[0].args[3] == frame
            sx,sy = view.world(app.game.guard_x,app.game.guard_y)
            rect = p.SDL_Rect(round(sx)-80,round(sy)-80,160,120)
            def pixels():
                p.SDL_SetRenderTarget(p.renderer,view.logical)
                data = (ctypes.c_ubyte*(160*120*4))()
                assert p.SDL_RenderReadPixels(p.renderer,rect,p.SDL_PIXELFORMAT_RGBA32,data,160*4) == 0
                p.SDL_SetRenderTarget(p.renderer,None)
                return bytes(data)
            actual = pixels()
            with patch.object(view,'guardian'):
                app.render(.01)
                assert pixels() != actual, ('no guardian pixels',frame)

        for direction, facing in enumerate(view.facing):
            app.game = g = arena()
            app.release_input()
            dx,dy = ((0,1),(-1,0),(1,0),(0,-1))[direction]
            g.player.x,g.player.y = g.guard_x+dx,g.guard_y+dy
            g.player.torch = True
            g.update_visibility();app.render(.01)
            advance(1.)
            assert g.guard_state == 'attack' and view.guardian_pose(g) == 'attack_'+facing+'_00'
            previous = 0.
            for elapsed,index in ((0.,0),(.21,1),(.36,2),(.45,3),(.525,4)):
                advance(elapsed-previous)
                previous = elapsed
                assert g.player.hp == (85 if elapsed >= .45 else 100)
                render('attack_'+facing+f'_{index:02}')
            advance(.65-previous)
            assert g.guard_state == 'detected' and g.guard_attack_at is None
            render('idle_'+facing)

        app.game = g = arena();app.release_input()
        g.player.x,g.player.y = 25.5,20.5
        seen = set()
        for _ in range(60):
            app.update(.01)
            seen.add(view.guardian_pose(g))
        assert len([name for name in seen if name.startswith('walk_')]) >= 8
        assert g.guard_state == 'patrol' and g.guard_stride > 1.
        print('PASS: four SDL guardian attacks: preparation/450ms hit/recovery, actual HP timing and pixels, pivots/overhangs, distance-driven patrol frames.')
    finally:
        app.game = original;app.release_input()


def main():
    os.environ['SDL_VIDEODRIVER']=os.environ['SDL_AUDIODRIVER']='dummy'
    import pico2d.pico2d as p
    from SourceCode.play_mode import PlayMode
    p.open_canvas(1280,800,sync=False)
    app = None
    with TemporaryDirectory(prefix='guardian-render-') as output:
        try:
            if not p.renderer:
                p.renderer = p.SDL_CreateRenderer(p.window,-1,p.SDL_RENDERER_SOFTWARE)
            args = SimpleNamespace(seed=117,smoke=True,overview=False,trap_preview=False)
            app = PlayMode(Path(__file__).resolve().parents[1],args,output=Path(output))
            run(app)
        finally:
            if app:
                app.finish()
            p.close_canvas()


if __name__ == '__main__':
    main()
