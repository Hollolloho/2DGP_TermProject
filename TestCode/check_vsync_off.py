"""Check real entry-point presents with a hostile inherited SDL VSync hint.

Default: dummy SDL. --native: separate hidden Windows renderer, no user window.
"""
import argparse
from collections import Counter
import ctypes
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch


def run(native=False):
    settings = {'SDL_RENDER_VSYNC':'1', 'SDL_AUDIODRIVER':'dummy'}
    if not native:
        settings['SDL_VIDEODRIVER'] = 'dummy'
    root = Path(__file__).resolve().parents[1]
    with patch.dict(os.environ, settings), TemporaryDirectory(prefix='vsync-off-') as output:
        import pico2d.pico2d as p
        from SourceCode import game_framework, play_mode
        seen, flags = Counter(), set()
        create, present = p.SDL_CreateWindow, p.SDL_RenderPresent
        def hidden(title,x,y,w,h,options):
            return create(title,x,y,w,h,(options & ~p.SDL_WINDOW_SHOWN)|p.SDL_WINDOW_HIDDEN)
        def key(code):
            event=p.SDL_Event();event.type=p.SDL_KEYDOWN;event.key.keysym.sym=code
            assert p.SDL_PushEvent(event)==1
        def submit(renderer):
            if not renderer:
                # pico2d attempts two no-op presents before the dummy fallback.
                return present(renderer)
            info=p.SDL_RendererInfo()
            assert p.SDL_GetRendererInfo(renderer,ctypes.byref(info))==0
            assert not info.flags & p.SDL_RENDERER_PRESENTVSYNC, (info.name,info.flags)
            flags.add((info.name.decode(),info.flags))
            stage='creation'
            frame=sys._getframe(1)
            while frame:
                module=frame.f_globals.get('__name__')
                if frame.f_code.co_name=='show_school_credit':
                    stage='logo';break
                if module=='SourceCode.title_menu' and 'help_open' in frame.f_locals:
                    stage='help' if frame.f_locals['help_open'] else 'title';break
                if module=='SourceCode.play_mode' and frame.f_code.co_name=='render':
                    stage='play';break
                if module=='BoulderPractice.boulder_practice' and frame.f_code.co_name=='main':
                    stage='practice';break
                frame=frame.f_back
            present(renderer);seen[stage]+=1
            assert sum(seen.values())<60, seen
            if stage=='logo' and seen[stage]==2:key(p.SDLK_RETURN)
            if stage=='title' and seen[stage]==2:
                key(p.SDLK_DOWN);key(p.SDLK_RETURN)
            if stage=='help' and seen[stage]==2:key(p.SDLK_ESCAPE)
            if stage=='title' and seen[stage]==4:
                key(p.SDLK_UP);key(p.SDLK_RETURN)
        original_init=play_mode.PlayMode.__init__
        def init(self,*args,**kwargs):
            kwargs['output']=Path(output)/'game'
            original_init(self,*args,**kwargs)
        def play(mode,sdl):
            for _ in range(3):
                mode.handle_events();mode.update(1/144);mode.render(1/144)
        with patch.object(p,'SDL_CreateWindow',hidden), patch.object(p,'SDL_RenderPresent',submit), \
             patch.object(p,'SDL_ShowWindow'), patch.object(p,'SDL_RaiseWindow'), \
             patch.object(play_mode.PlayMode,'__init__',init), patch.object(game_framework,'run_loop',play):
            p.SDL_SetHintWithPriority(b'SDL_RENDER_VSYNC',b'1',p.SDL_HINT_OVERRIDE)
            with patch.object(sys,'argv',['game','--seed','117']):game_framework.run()
            with patch.dict(os.environ,{'BOULDER_OUTPUT':str(Path(output)/'practice')}):
                from BoulderPractice import boulder_practice as practice
                event_loop=practice.App.events
                ticks=0
                def events(app):
                    nonlocal ticks
                    event_loop(app);ticks+=1
                    if ticks>=4:app.running=False
                p.SDL_SetHintWithPriority(b'SDL_RENDER_VSYNC',b'1',p.SDL_HINT_OVERRIDE)
                with patch.object(practice,'OUTPUT',Path(output)/'practice'), \
                     patch.object(practice.App,'events',events), \
                     patch.object(sys,'argv',['practice','--width','1280','--height','800']):
                    practice.main()
        for stage in (('creation',) if native else ()) + ('logo','title','help','play','practice'):
            assert seen[stage]>=2, seen
        print(f'PASS: inherited SDL_RENDER_VSYNC=1; actual presents {dict(seen)}, renderer/flags {sorted(flags)}; all VSync OFF.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native',action='store_true')
    run(parser.parse_args().native)
