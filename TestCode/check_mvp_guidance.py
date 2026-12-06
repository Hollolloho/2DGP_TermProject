"""Stone phase dial, bundled type and the paused first-entry slab instruction."""
import ctypes
import math
from unittest.mock import patch
from SourceCode.maze_model import Game, PHASES
from SourceCode.game_view import PHASE_HUD_RECT, PATH_INTRO_CONFIRM_RECT, PHASE_SAMPLE, PHASE_BANDS
from SourceCode.world_path_room import ENTRY_PLANE, EXIT_PLANE
from SourceCode.puzzle_layout import room_screen



def check_pointer_image(app, actual):
    """The real atlas rotates about its centre and its visible tip stays forward."""
    import pico2d.pico2d as p
    from .check_boulder_render import picture,pixels
    view=app.view
    image=view.images['phase-hand']
    assert (image.w,image.h)==(208,104)
    pointer=view.phase_pointer
    try:
        for size in (104,187):
            for warning in (False,True):
                view.phase_pointer=(pointer[0],warning)
                with patch.object(p,'SDL_RenderCopyExF',wraps=p.SDL_RenderCopyExF) as rotate:
                    view.draw_phase_pointer(p.SDL_Rect(20,30,size,size))
                call=rotate.call_args
                assert rotate.call_count==1 and call.args[1]==image.texture
                source,destination,angle,center=call.args[2:6]
                assert (source.x,source.y,source.w,source.h)==(104 if warning else 0,0,104,104)
                assert (destination.x,destination.y,destination.w,destination.h)==(20,30,size,size)
                assert (center.x,center.y)==(size/2,size/2)
                assert math.isclose(angle,math.degrees(pointer[0]+math.pi/2),abs_tol=1e-9)
    finally:
        view.phase_pointer=pointer
    with patch.object(view,'draw_phase_pointer',lambda rect:None):
        picture(app);background=pixels(app)
    points=[]
    for y in range(4,108):
        for x in range(588,692):
            index=(y*1280+x)*4
            if actual[index:index+3]!=background[index:index+3]:
                points.append((x+.5-640,y+.5-56))
    assert len(points)>10,'phase-hand image has no visible pixels'
    dx,dy=math.cos(pointer[0]),math.sin(pointer[0])
    along=[dx*x+dy*y for x,y in points]
    across=[-dy*x+dx*y for x,y in points]
    assert 26<=min(along) and 40<=max(along)<=48,'hand pivot/tip or forward rotation changed'
    assert max(map(abs,across))<4 and abs(sum(across)/len(across))<1,'hand is off-centre'
    picture(app)
    print('PASS: phase-hand atlas, both source cells, exact even/odd-size pivot, rotation and visible forward tip.')



def run(app):
    import pico2d.pico2d as p
    from .check_boulder_render import press,picture,pixels,labels,keys
    from .check_game_render import regain_focus,inject_key,inject_mouse
    original,course=app.game,app.test_course
    view=app.view
    try:
        app.test_course=True
        for role,family in (('small',b'SUIT'),('font',b'SUIT'),('title',b'Noto Serif KR'),('big',b'Noto Serif KR')):
            font=getattr(view,role).font
            assert p.TTF_FontFaceFamilyName(font)==family
            assert all(p.TTF_GlyphIsProvided32(font,ord(ch)) for ch in '석판을이어두문양밝히세요탈출성공실패낮밤새벽')
        assert view.text_image('석판을 이어 두 문양을 밝히세요',(255,255,255),'title').w < 390
        tw,th,mode=ctypes.c_int(),ctypes.c_int(),ctypes.c_int()
        assert p.SDL_QueryTexture(view.phase_face,None,None,ctypes.byref(tw),ctypes.byref(th))==0
        assert (tw.value,th.value)==(52*PHASE_SAMPLE,)*2 and PHASE_SAMPLE>=4
        assert p.SDL_GetTextureScaleMode(view.phase_face,ctypes.byref(mode))==0
        assert mode.value==p.SDL_ScaleModeLinear
        assert p.SDL_GetTextureScaleMode(view.logical,ctypes.byref(mode))==0
        assert mode.value==p.SDL_ScaleModeNearest,'other HUD filtering changed'
        for name,size in (('phase-dial',(192,192)),('phase-hand',(208,104)),('maze-frame',(624,388)),('maze-stone',(256,256)),('rune-inlays',(256,64))):
            image=view.images[name]
            assert (image.w,image.h)==size
        for width,height in ((1280,800),(960,600),(1280,720)):
            p.SDL_SetWindowSize(p.window,width,height);regain_focus(app)
            for kind in ('explore','maze','choice','map'):
                app.game=g=Game(117,player_clips=view.player_catalog['clips'],test_course=True)
                app.release_input();g.guard_hp=0;g.banner_until=0.
                if kind in ('maze','choice'):
                    g.machine.set_state('puzzle',g);g.puzzle_tab=kind
                elif kind=='map':g.map_open=True
                picture(app);g.ui_time+=.4
                saved=(g.time,g.phase_time,set(g.observed),set(g.visited))
                with patch.object(view,'image',wraps=view.image) as images,patch.object(view,'hud_phase',wraps=view.hud_phase) as dial:
                    text=labels(app)
                assert dial.call_count==1,(kind,dial.call_count)
                assert not any(c.args[0]=='phase-dial' for c in images.call_args_list)
                expected=(6,2,52,52) if kind!='explore' else PHASE_HUD_RECT
                assert view.phase_rect==expected,view.phase_rect
                assert not any(t.startswith(('목표:','추천:')) for t in text)
                with patch.object(view,'text',wraps=view.text) as drawn:view.hud_phase(g)
                assert not drawn.called
                assert saved==(g.time,g.phase_time,set(g.observed),set(g.visited))
                if kind=='explore':
                    a=pixels(app)
                    g.phase_time=35.;picture(app);b=pixels(app)
                    cx,cy,cw,ch=PHASE_HUD_RECT
                    count=sum(a[(y*1280+x)*4:(y*1280+x)*4+3]!=b[(y*1280+x)*4:(y*1280+x)*4+3]
                              for y in range(cy*2,(cy+ch)*2) for x in range(cx*2,(cx+cw)*2))
                    assert count>20,'phase needle did not advance'
                    if width==1280:check_pointer_image(app,b)
                    colors=[]
                    for phase in range(3):
                        g.phase=phase;g.phase_time=0.;g.phase_warning=False
                        picture(app);plain=pixels(app)
                        g.phase_warning=True;picture(app);warning=pixels(app)
                        samples=[]
                        for sector in range(3):
                            angle=-math.pi/2+(sector+.5)*math.tau/3
                            px=round((cx+cw/2+math.cos(angle)*21.2)*2)
                            py=round((cy+ch/2+math.sin(angle)*21.2)*2)
                            offset=(py*1280+px)*4
                            sample=tuple(plain[offset:offset+3])
                            assert sample==PHASE_BANDS[sector][sector==phase],(phase,sector,sample)
                            assert sample==tuple(warning[offset:offset+3]),'warning recolored a phase band'
                            samples.append(sample)
                        assert samples[0][0]>samples[0][1]>samples[0][2]
                        assert samples[1][2]>samples[1][0]+20
                        assert samples[2][0]>samples[2][1]+30
                        colors.append(samples)
                    for sector in range(3):
                        assert sum(colors[sector][sector])>sum(colors[(sector+1)%3][sector])*1.2
                    g.phase=0;g.phase_time=0.;g.phase_warning=False


                if kind in ('maze','choice'):view.capture(app.output/f'stone-{kind}-{width}.png')
            for reverse in (False,True):
                app.game=g=Game(117,player_clips=view.player_catalog['clips'],test_course=True)
                g.guard_hp=0;g.path_completed=reverse;app.release_input()
                cell=g.path_exit if reverse else g.path_entry
                g.player.x,g.player.y=cell[0]+.43,cell[1]+.57
                entry=(g.player.x,g.player.y,g.player.direction,g.player.screen_facing)
                press(app,p.SDLK_f)
                for _ in range(21):app.update(.05)
                assert g.path_intro_open and g.world_path.stage=='active'
                assert g.player.screen_facing==('nw' if reverse else 'se')
                saved=(g.time,g.phase_time,g.world_path.elapsed,g.player.x,g.player.y,g.player.stamina)
                inject_key(p.SDLK_w);app.handle_events()
                for _ in range(24):app.update(.05)
                assert saved==(g.time,g.phase_time,g.world_path.elapsed,g.player.x,g.player.y,g.player.stamina)
                assert not g.pick_connection(0) and not g.rotate_connection()
                event=p.SDL_Event();event.type=p.SDL_WINDOWEVENT;event.window.event=p.SDL_WINDOWEVENT_FOCUS_LOST
                p.SDL_PushEvent(event);app.handle_events();press(app,p.SDLK_RETURN)
                assert g.path_intro_open
                app.update(.05)
                assert saved==(g.time,g.phase_time,g.world_path.elapsed,g.player.x,g.player.y,g.player.stamina)
                regain_focus(app)
                press(app,p.SDLK_RETURN);assert g.path_intro_seen and not g.path_intro_open
                position=g.player.x,g.player.y
                app.update(.05)
                assert (g.player.x,g.player.y)==position and g.time>saved[0] and not app.held
                inject_key(p.SDLK_w,False);app.handle_events()
                press(app,p.SDLK_BACKSPACE)
                assert (g.player.x,g.player.y,g.player.direction,g.player.screen_facing)==entry
                press(app,p.SDLK_f)
                for _ in range(21):app.update(.05)
                assert not g.path_intro_open
                press(app,p.SDLK_BACKSPACE)
            app.game=g=Game(117,player_clips=view.player_catalog['clips'],test_course=True);g.guard_hp=0
            g.player.x,g.player.y=g.path_entry[0]+.5,g.path_entry[1]+.5;app.release_input()
            press(app,p.SDLK_f)
            for _ in range(21):app.update(.05)
            press(app,p.SDLK_BACKSPACE);assert not g.path_intro_seen
            press(app,p.SDLK_f)
            for _ in range(21):app.update(.05)
            assert g.path_intro_open
            rect=PATH_INTRO_CONFIRM_RECT
            inject_mouse(p.SDL_MOUSEBUTTONDOWN,(rect[0]+rect[2]/2,rect[1]+rect[3]/2));app.handle_events()
            assert not g.path_intro_open
            inject_mouse(p.SDL_MOUSEMOTION,room_screen(-2.5,-.5));app.handle_events()
            inject_mouse(p.SDL_MOUSEBUTTONUP,room_screen(-2.5,-.5));app.handle_events()
            assert g.connection.held is None
            # R during the modal restarts; R after confirmation still rotates slabs.
            press(app,p.SDLK_BACKSPACE);press(app,p.SDLK_r)
            fresh=app.game;fresh.guard_hp=0
            fresh.player.x,fresh.player.y=fresh.path_entry[0]+.5,fresh.path_entry[1]+.5
            press(app,p.SDLK_f)
            for _ in range(21):app.update(.05)
            assert fresh.path_intro_open
            press(app,p.SDLK_r)
            assert app.game is not fresh and not app.game.path_intro_seen and not app.game.path_intro_open
            print(f'PASS: {width}x{height} one native smooth gold/navy/red dial with current band brightness and unchanged warning hues; no dial text/goal/recommendation/seconds, official fonts/assets; both entry facings and paused card, Enter/mouse/Backspace/re-entry/R without held-input leak.')
    finally:
        p.SDL_SetWindowSize(p.window,1280,800)
        app.game=original;app.test_course=course;app.release_input();regain_focus(app);picture(app)
