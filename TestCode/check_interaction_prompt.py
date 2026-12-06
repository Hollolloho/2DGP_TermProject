"""Shoulder prompt pixels and normal F events; outputs live only in a temporary directory."""
import math
from pathlib import Path
from unittest.mock import patch


def run(app):
    import pico2d.pico2d as p
    from SourceCode.maze_model import Game, WALK_SPEED, project, shortest_path
    from SourceCode.ui_layout import fit_viewport
    from .check_boulder_render import labels, picture, pixels, press, keys
    from .check_game_render import regain_focus
    original,course = app.game,app.test_course
    view = app.view
    app.test_course = True

    def fresh(kind):
        app.game=g=Game(117,player_clips=view.player_catalog['clips'],test_course=True)
        app.release_input();g.guard_hp=0;g.banner_until=0.
        if kind!='torch':
            g.player.torch=True
            cell={'blade':g.trap_cell,'boulder':g.boulder_entry,'slab':g.path_entry,
                  'puzzle':g.puzzle_gate[1],'choice':g.choice_start,
                  'fountain':g.fountain,'exit':g.exit}[kind]
            g.player.x,g.player.y=cell[0]+.5,cell[1]+.5
        if kind=='fountain':g.player.hp=45
        g.update_visibility();picture(app);g.ui_time+=.4
        return g

    def shown(action):
        with patch.object(p,'SDL_RenderCopyF',wraps=p.SDL_RenderCopyF) as copies:
            text=labels(app)
        assert text.count(action)==1 and not any(t.startswith('F ') for t in text)
        assert view.interaction_prompt[2]==action
        bounds=view.interaction_prompt_rect
        vx,vy,vw,vh=fit_viewport(*view.output_size());factor=vw/1280
        x,y,w,h=bounds
        assert vx+8*factor<=x and x+w<=vx+vw-8*factor
        assert vy+108*factor<=y and y+h<=vy+vh-112*factor
        key=[call.args[3] for call in copies.call_args_list
             if call.args[1]==view.images['interact-f-key'].texture]
        assert len(key)==1 and math.isclose(key[0].w,20*factor,abs_tol=.001)
        assert math.isclose(key[0].h,20*factor,abs_tol=.001)
        if action=='입장':assert 52<=w/factor<=62 and h/factor<=23
        assert not any('즉사' in value for value in text),'exploration danger text was duplicated'
        frame=pixels(app)
        bx,by,bw,bh=view.interaction_prompt_rect  # normalized F10/readback target
        with patch.object(view,'draw_interaction_prompt',lambda viewport:None):
            picture(app);background=pixels(app)
        changed=[i//4 for i in range(0,len(frame),4) if frame[i:i+3]!=background[i:i+3]]
        assert 20<len(changed)<bw*bh*.8,'missing prompt or a background box was added'
        assert all(bx-1<=i%1280<bx+bw+2 and by-1<=i//1280<by+bh+2 for i in changed)
        picture(app)
        return bounds

    try:
        key=view.images['interact-f-key']
        assert (key.w,key.h)==(64,64)
        assert p.TTF_FontFaceFamilyName(view.interact_font.font)==b'Pretendard'
        assert p.TTF_FontFaceStyleName(view.interact_font.font)==b'SemiBold'
        assert p.TTF_FontFaceFamilyName(view.passage_font.font)==b'Noto Serif KR'
        assert all(p.TTF_GlyphIsProvided32(view.passage_font.font,ord(c)) for c in '칼날통로통과돌방')
        assert all(p.TTF_GlyphIsProvided32(view.interact_font.font,ord(c)) for c in '입장횃불획득퍼즐숏컷비교샘물회복탈출')
        actions={'torch':'횃불 획득','blade':'입장','boulder':'입장','slab':'입장',
                 'puzzle':'퍼즐','choice':'숏컷 비교','fountain':'샘물 회복','exit':'탈출'}
        for width,height in ((1280,800),(960,600),(2560,1080)):
            p.SDL_SetWindowSize(p.window,width,height);regain_focus(app)
            for kind,action in actions.items():
                g=fresh(kind);shown(action)
                entry=(g.player.x,g.player.y,g.player.direction,g.player.screen_facing)
                press(app,p.SDLK_f);picture(app)
                if kind=='torch':assert g.player.torch
                elif kind in ('blade','boulder'):
                    assert g.state=='trap' and g.trap_kind==kind
                elif kind=='slab':assert g.state=='path_room'
                elif kind in ('puzzle','choice'):
                    assert g.state=='puzzle' and g.puzzle_tab==('maze' if kind=='puzzle' else 'choice')
                elif kind=='fountain':assert g.fountain_used and g.player.hp==80
                else:assert g.state=='clear'
                assert view.interaction_prompt is None
                if kind in ('blade','boulder','slab','puzzle','choice'):
                    press(app,p.SDLK_BACKSPACE);app.update(.01)
                    assert g.state=='explore',(kind,g.state,g.world_path.stage)
                    assert (g.player.x,g.player.y,g.player.direction,g.player.screen_facing)==entry
                    shown(action)
            # View-only extreme anchors exercise clamping independently of the
            # exploration camera dead zone; gameplay positions stay untouched.
            g=fresh('blade');vx,vy,vw,vh=fit_viewport(*view.output_size())
            for px,py in ((-20,-20),(660,-20),(-20,420),(660,420)):
                view.interaction_prompt=(px,py,'횃불 획득')
                view.draw_interaction_prompt((vx,vy,vw,vh))
                x,y,w,h=view.interaction_prompt_rect
                assert vx<=x and x+w<=vx+vw and vy<=y and y+h<=vy+vh
            g=fresh('blade');first=shown('입장')
            press(app,p.SDLK_m);picture(app)
            assert g.map_open and view.interaction_prompt is None
            press(app,p.SDLK_f);assert g.state=='explore' and g.map_open
            press(app,p.SDLK_BACKSPACE);shown('입장')
            route=shortest_path(g.grid,g.trap_cell,g.spawn)
            assert len(route)>2
            key_for_delta={(-1,0):p.SDLK_w,(1,0):p.SDLK_s,(0,-1):p.SDLK_d,(0,1):p.SDLK_a}
            seconds=math.hypot(*project(1,0))/WALK_SPEED
            for index,(a,b) in enumerate(zip(route,route[1:3])):
                key=key_for_delta[b[0]-a[0],b[1]-a[1]];keys(app,(key,))
                for _ in range(24):app.update(seconds/24)
                keys(app)
                if index==0:
                    moved=shown('입장');assert moved[:2]!=first[:2],'prompt did not follow the character'
            picture(app)
            assert view.interaction_prompt is None and not g.close_to(g.trap_cell)
            press(app,p.SDLK_f);assert g.state=='explore'
            print(f'PASS: {width}x{height} real keycap/font pixels, eight action/F results, hidden map/rooms/result, exact returns and walking shoulder/range.')

        # Find a real closed corner with a walkable player position inside the
        # nominal radius; distance alone must not make an interaction available.
        app.game=g=Game(117,player_clips=view.player_catalog['clips'])
        app.release_input();g.player.torch=True;g.guard_hp=0
        cell=g.trap_cell
        g.player.x,g.player.y=cell[0]-.5,cell[1]+1.2
        assert not g.solid(math.floor(g.player.x),math.floor(g.player.y))
        assert math.hypot(g.player.x-cell[0]-.5,g.player.y-cell[1]-.5)<1.25
        assert not g.line_of_sight(*cell) and view.interaction_hint(g) is None
        g.update_visibility();picture(app);g.ui_time+=.4;picture(app)
        assert view.interaction_prompt is None
        press(app,p.SDLK_f);assert g.state=='explore'
        print('PASS: real closed corner blocks F and its shoulder prompt inside the nominal distance.')
        check_compact_notices(app)
    finally:
        p.SDL_SetWindowSize(p.window,1280,800)
        app.game=original;app.test_course=course;app.release_input();regain_focus(app);picture(app)


def check_compact_notices(app):
    import pico2d.pico2d as p
    from SourceCode.maze_model import Game,RUN_SPEED,project,shortest_path,TRAP_ARRIVAL_SECONDS
    from .check_boulder_render import picture,labels,press,keys
    from .trap_routes import walk_blade,walk_boulder
    p.SDL_SetWindowSize(p.window,1280,800)
    app.game=g=Game(117,player_clips=app.view.player_catalog['clips'],test_course=True)
    app.release_input();g.guard_hp=0;g.player.torch=True
    g.player.x,g.player.y=g.trap_cell[0]+.5,g.trap_cell[1]+.5
    g.update_visibility();picture(app)
    press(app,p.SDLK_f);picture(app)
    walk_blade(app,p,60)
    assert g.banner=='칼날 통로 통과' and math.isclose(g.banner_until-g.time,TRAP_ARRIVAL_SECONDS)
    picture(app)
    key_for_delta={(-1,0):p.SDLK_w,(1,0):p.SDLK_s,(0,-1):p.SDLK_d,(0,1):p.SDLK_a}
    def step_cell(a,b):
        keys(app,(p.SDLK_LSHIFT,key_for_delta[b[0]-a[0],b[1]-a[1]]))
        for _ in range(24):app.update(math.hypot(*project(1,0))/RUN_SPEED/24)
        keys(app)
    route=shortest_path(g.grid,(math.floor(g.player.x),math.floor(g.player.y)),g.boulder_entry)
    for a,b in zip(route,route[1:]):
        step_cell(a,b)
        if g.boulder_available():break
    with patch.object(app.view,'hud_chip',wraps=app.view.hud_chip) as chips:
        text=labels(app)
    assert {'칼날 통로 통과','입장'}<=set(text) and not any('즉사' in t for t in text) and g.time<g.banner_until
    assert not any(c.args[0] in ('칼날 통로 통과','돌 접촉 즉사') for c in chips.call_args_list)
    assert not any('M 지도에서' in t or '여섯 경사 구간' in t for t in text)
    app.view.capture(app.output/'blade-passage-at-C.png')
    press(app,p.SDLK_m);picture(app)
    assert app.view.arrival_notice is None
    press(app,p.SDLK_BACKSPACE);picture(app)
    assert app.view.arrival_notice=='칼날 통로 통과'
    # One normal step away hides the F prompt while the passage title remains.
    a=(math.floor(g.player.x),math.floor(g.player.y));step_cell(a,(a[0]+1,a[1]));picture(app)
    assert not g.boulder_available()
    assert app.view.interaction_prompt is None and app.view.arrival_notice=='칼날 통로 통과'
    while g.banner_until-g.time>.051:app.update(.05)
    app.update(g.banner_until-g.time-.001);picture(app)
    assert app.view.arrival_notice=='칼날 통로 통과' and 0<app.view.arrival_opacity<.01
    app.update(.002);picture(app)
    assert app.view.arrival_notice is None
    route=shortest_path(g.grid,(math.floor(g.player.x),math.floor(g.player.y)),g.boulder_entry)
    for a,b in zip(route,route[1:]):step_cell(a,b)
    press(app,p.SDLK_f);picture(app)
    assert labels(app).count('돌에 닿으면 즉사하니 움직임을 보고 건너세요.')==1
    walk_boulder(app,p,60)
    assert g.banner=='돌방 통과' and math.isclose(g.banner_until-g.time,TRAP_ARRIVAL_SECONDS)
    picture(app)  # Start the existing return fade before advancing its frames.
    for _ in range(7):app.update(.05)
    text=labels(app)
    assert '돌방 통과' in text
    app.view.capture(app.output/'boulder-passage.png')
    # Cancellation continues to use its original message/panel.
    app.game=g=Game(117,player_clips=app.view.player_catalog['clips'],test_course=True)
    app.release_input();g.player.torch=True;g.guard_hp=0
    g.player.x,g.player.y=g.trap_cell[0]+.5,g.trap_cell[1]+.5
    press(app,p.SDLK_f);press(app,p.SDLK_BACKSPACE);app.update(.01)
    with patch.object(app.view,'hud_chip',wraps=app.view.hud_chip) as chips:labels(app)
    assert '입장 전 위치로 복귀' in g.banner and app.view.arrival_notice is None
    assert any(c.args[0]==g.banner for c in chips.call_args_list)
    print('PASS: normal SDL A→B→C and C→D show Noto passage titles without duplicate risk; 1.8s fade, map/range and cancel notices preserved.')



def main():
    import argparse,os
    from tempfile import TemporaryDirectory
    from types import SimpleNamespace
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native',action='store_true')
    args=parser.parse_args()
    if not args.native:os.environ['SDL_VIDEODRIVER']='dummy'
    os.environ['SDL_AUDIODRIVER']='dummy'
    import pico2d.pico2d as p
    from SourceCode.frame_timing import open_unsynced_canvas
    from SourceCode.play_mode import PlayMode
    create=p.SDL_CreateWindow
    def hidden(title,x,y,w,h,flags):
        return create(title,x,y,w,h,(flags & ~p.SDL_WINDOW_SHOWN)|p.SDL_WINDOW_HIDDEN)
    with patch.object(p,'SDL_CreateWindow',hidden):open_unsynced_canvas(p,1280,800)
    with TemporaryDirectory(prefix='shoulder-prompt-check-') as output:
        app=None
        try:
            app=PlayMode(Path(__file__).resolve().parents[1],SimpleNamespace(seed=117,test_course=True,
                smoke=True,overview=False,trap_preview=False),output=Path(output))
            # Exercise the shared key handler without taking the desktop cursor.
            with patch.object(app.mouse,'capture',lambda active:None):run(app)
        finally:
            if app:app.finish()
            p.close_canvas()


if __name__=='__main__':main()
