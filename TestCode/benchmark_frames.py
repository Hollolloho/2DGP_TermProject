"""Repeatable SDL scene fixtures. Reports draw+present and full CPU frame latency.

Use --native for a separate hidden Windows window and --software for the
dummy software renderer. All runs force VSync off, including inherited hints. Fixture
preparation and asset loading are excluded. Present includes deferred SDL work.
Human input latency and visible-window VSync behavior require separate play.
"""
import argparse
import ctypes
import json
import math
import os
from pathlib import Path
import statistics
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from unittest.mock import patch


def summary(values):
    ordered = sorted(values)
    return {'median_ms':round(statistics.median(values),3),
            'p95_ms':round(ordered[math.ceil(len(ordered)*.95)-1],3),
            'max_ms':round(max(values),3)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native',action='store_true')
    parser.add_argument('--scenes',default='',help='Optional comma-separated scene names')
    parser.add_argument('--software',action='store_true')
    parser.add_argument('--samples',type=int,default=96)
    parser.add_argument('--sizes',default='1280x800,2560x1440')
    parser.add_argument('--output',type=Path)
    args = parser.parse_args()
    if args.samples < 8:parser.error('at least 8 samples are required')
    if args.software or not args.native:os.environ['SDL_VIDEODRIVER']='dummy'
    os.environ['SDL_AUDIODRIVER']='dummy'
    import pico2d.pico2d as p
    from SourceCode.play_mode import PlayMode
    from SourceCode.frame_timing import FramePacer, open_unsynced_canvas
    from SourceCode.maze_model import Game
    from SourceCode.six_lane_trap import SixLaneTrap
    from SourceCode.title_menu import show_title_menu
    from SourceCode.game_framework import show_school_credit
    from BoulderPractice.boulder_practice import View as PracticeView, Practice
    root = Path(__file__).resolve().parents[1]
    sizes = [tuple(map(int,size.split('x'))) for size in args.sizes.split(',')]
    create = p.SDL_CreateWindow
    def hidden(title,x,y,w,h,flags):
        return create(title,x,y,w,h,(flags & ~p.SDL_WINDOW_SHOWN)|p.SDL_WINDOW_HIDDEN)
    with patch.object(p,'SDL_CreateWindow',hidden):
        open_unsynced_canvas(p,*sizes[0])
    if not p.renderer:p.renderer=p.SDL_CreateRenderer(p.window,-1,p.SDL_RENDERER_SOFTWARE)
    assert p.renderer
    info=p.SDL_RendererInfo();p.SDL_GetRendererInfo(p.renderer,ctypes.byref(info))
    report={'renderer':info.name.decode(),'flags':info.flags,'vsync_requested':False,
            'hidden_window':True,'samples':args.samples,'results':{},
            'vsync_flag':bool(info.flags & p.SDL_RENDERER_PRESENTVSYNC),
            'measurement':'scripted fixture; full work is events+update+audio+draw+present; loop_frame adds pacing'}
    display=p.SDL_DisplayMode()
    if p.SDL_GetCurrentDisplayMode(0,ctypes.byref(display)) == 0:
        report['desktop_mode']=[display.w,display.h,display.refresh_rate]
    report['internal_display']=[1280,800]
    pacer=FramePacer()
    mode=None;practice_view=None
    with TemporaryDirectory(prefix='frame-benchmark-') as output:
        try:
            startup=time.perf_counter()
            mode=PlayMode(root,SimpleNamespace(seed=117,smoke=True,overview=False,trap_preview=False),
                          output=Path(output))
            report['startup_ms']=round((time.perf_counter()-startup)*1000,3)
            def fresh():
                mode.game=g=Game(117,player_clips=mode.view.player_catalog['clips'],test_course=True)
                mode.release_input();g.player.torch=True;g.ui_time=10.
                g.update_visibility()
                return g
            def sample(name,render,update=lambda:None,events=lambda:None,*,audio=True):
                if args.scenes and name.split('/')[-1] not in args.scenes.split(','):
                    return
                draw=[];whole=[];paced=[];first_frame=None
                for frame in range(args.samples+8):
                    begin=time.perf_counter();events();update()
                    if audio:mode.audio.update(mode.game)
                    started=time.perf_counter();render();p.SDL_RenderPresent(p.renderer)
                    end=time.perf_counter()
                    if frame == 0:first_frame=(end-begin)*1000
                    pacer.wait(begin)
                    loop_end=time.perf_counter()
                    if frame>=8:
                        draw.append((end-started)*1000);whole.append((end-begin)*1000)
                        paced.append((loop_end-begin)*1000)
                report['results'][name]={'draw_present':summary(draw),'frame':summary(whole),
                                         'loop_frame':summary(paced),'first_frame_ms':round(first_frame,3)}
            for width,height in sizes:
                p.SDL_SetWindowSize(p.window,width,height)
                prefix=f'{width}x{height}/'
                def play(name):
                    sample(prefix+name,lambda:mode.view.draw(mode.game,144),
                           lambda:mode.update(1/144),mode.handle_events)
                for name in ('quarter','walking','combat','shift','map','mouse','choice','slabs','clear','failed'):
                    g=fresh()
                    g.guard_hp=0
                    if name=='walking':mode.held={p.SDLK_s}
                    if name=='combat':
                        mode.held={p.SDLK_s};g.attack()
                    if name=='shift':
                        g.phase_time=59.99;g.update(.02)
                    if name=='map':g.map_open=True
                    if name in ('mouse','choice'):
                        g.enter_puzzle();g.puzzle_tab='maze' if name=='mouse' else 'choice'
                    if name=='slabs':
                        g.player.x,g.player.y=g.path_entry[0]+.5,g.path_entry[1]+.5
                        g.enter_path_room();g.world_path.stage='active'
                        g.player.x,g.player.y=-2.3,1.5
                    if name=='clear':g.escape()
                    if name=='failed':g.fail()
                    # Freeze the chosen UI state while exercising actual input/update/render.
                    desired=g.state
                    def update():
                        g.machine.set_state(desired,g)
                        mode.update(1/144)
                        g.machine.set_state(desired,g)
                    sample(prefix+name,lambda:mode.view.draw(g,144),update,mode.handle_events)

                for name,progress,yaw in (('blade_entry',0.,0.),('blade_near',.86,0.),
                                           ('blade_oblique',.7,.6),('blade_back',.7,math.pi)):
                    g=fresh();g._enter_trap('blade')
                    g.trap_progress=progress;g.trap_yaw=g.trap_movement_yaw=yaw
                    play(name)
                for name,z,seconds,yaw in (('stone_entry',0.,3.3,0.),('stone_near',2.,4.24,0.),
                                          ('stone_middle',7.5,4.24,0.),('stone_side',7.5,3.94,math.pi/2),
                                          ('stone_turn',7.5,4.24,.7),
                                          ('stone_walk',2.,4.24,0.),('stone_rotation',7.5,4.24,.7)):
                    g=fresh();g.enter_room();g.trap_kind='boulder'
                    g.boulder_room=room=SixLaneTrap(g.player)
                    frame=[0]
                    moving=name in ('stone_walk','stone_rotation')
                    def pose():
                        elapsed=frame[0]/144 if moving else 0.
                        room.state='crossing';room.z=z+2.55*elapsed;room.time=seconds+elapsed
                        room.yaw=yaw+(.65*elapsed if name=='stone_rotation' else 0.)
                        room.vx=0.;room.vz=2.55 if moving else 0.
                        room.stride=2.55*elapsed;room.hit_until=0.
                        g.machine.set_state('trap',g);g.player.hp=100
                    def update():
                        pose();mode.update(1/144);frame[0]+=1;pose()
                    sample(prefix+name,lambda:mode.view.draw(g,144),update,mode.handle_events)
                    if prefix+name in report['results']:
                        report['results'][prefix+name]['visible_stones']=len(mode.view.boulder_scene.visible_stones)
                        report['results'][prefix+name]['triangles']=mode.view.boulder_scene.last_triangles
                practice_view=PracticeView(p,width,height)
                for name,back in (('practice_front',False),('practice_rock',True),('practice_roll',True)):
                    g=Practice();g.release();g.time=9.;g.z=12.;g.ball_z=5.;g.ball_distance=8.
                    g.ball_speed=3.7;g.yaw=math.pi if back else 0.
                    sample(prefix+name,lambda:practice_view.draw(g),
                           (lambda:g.update(1/144)) if name=='practice_roll' else (lambda:None),audio=False)
                practice_view.close();practice_view=None

                # Sample the real title/help/credit loops, retaining their pacing.
                for name in ('title','help','credit'):
                    if args.scenes and name not in args.scenes.split(','):
                        continue
                    whole=[];draw=[];previous=None;drawing=None;count=0
                    present,wait=p.SDL_RenderPresent,FramePacer.wait
                    class Done(Exception):pass
                    def present_menu(renderer):
                        nonlocal previous,drawing,count
                        present(renderer);now=time.perf_counter()
                        if previous is not None and count>=8:
                            whole.append((now-previous)*1000)
                            draw.append((now-(drawing or previous))*1000)
                        previous=now;count+=1
                        if name=='help' and count==1:
                            for key in (p.SDLK_DOWN,p.SDLK_RETURN):
                                event=p.SDL_Event();event.type=p.SDL_KEYDOWN;event.key.keysym.sym=key
                                p.SDL_PushEvent(event)
                        if len(whole)>=args.samples:raise Done()
                    def wait_menu(pacer,started):
                        nonlocal drawing
                        wait(pacer,started);drawing=time.perf_counter()
                    try:
                        with patch.object(p,'SDL_RenderPresent',present_menu),patch.object(FramePacer,'wait',wait_menu):
                            if name=='credit':show_school_credit(p,root,width,height)
                            else:show_title_menu(root)
                    except Done:pass
                    assert len(whole)==args.samples,(name,len(whole))
                    report['results'][prefix+name]={'draw_present':summary(draw),'frame':summary(whole)}
            values=[]
            for _ in range(24):
                started=time.perf_counter();mode.save_status()
                values.append((time.perf_counter()-started)*1000)
            report['status_write']=summary(values)
            # F10 uses the current internal display PNG, independent of the window fit.
            from TestCode.check_boulder_render import press
            press(mode,p.SDLK_F10)
            import struct
            report['f10_png_size']=list(struct.unpack('>II',(Path(output)/'manual.png').read_bytes()[16:24]))
            print(json.dumps(report,indent=2))
            if args.output:
                args.output.write_text(json.dumps(report,indent=2),encoding='utf-8')
        finally:
            if practice_view:practice_view.close()
            if mode:mode.finish()
            p.close_canvas()


if __name__=='__main__':
    main()
