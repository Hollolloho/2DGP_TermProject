"""전체 폭 미로와 고정 HUD의 표시·상호작용·방문 지도 검사."""
from math import hypot
from unittest.mock import patch

import pico2d.pico2d as p
from SourceCode.maze_model import Game
from SourceCode.game_view import CENTER_COMPASS, MAP_RECT, PHASE_HUD_RECT, VITALS_HUD_RECT
from SourceCode import ui_theme as ui
from .check_boulder_render import press, step, labels, pixels


def run(app):
    original = app.game
    app.game = game = Game(117,player_clips=app.view.player_catalog['clips'])
    app.release_input()
    view = app.view
    try:
        game.player.hp,game.player.stamina = 73,42.
        view.draw(game)
        game.ui_time += .4
        with patch.object(view,'hud_panel',wraps=view.hud_panel) as panel:
            texts = labels(app)
        assert MAP_RECT == (0,0,640,400) and view.world_scale == 1
        assert not any(t in ('낮','밤','새벽') for t in texts)
        assert not any(call.args[0][0] < 153 and call.args[0][1] >= 318 for call in panel.call_args_list)
        assert '낮 · 60초' not in texts and ' 73' in texts and ' 42' in texts
        assert texts.count('횃불 획득') == 1
        assert texts.count('중앙') == 1
        assert not any(any(old in text for old in ('FPS','WASD','두 키 조합','F  상호작용','미궁 탐색')) for text in texts)
        for name,hp,stamina in (('full',100,100.),('partial',73,42.),('empty',0,0.)):
            game.player.hp,game.player.stamina = hp,stamina
            texts = labels(app)
            assert f'{hp:3d}' in texts and f'{int(stamina):3d}' in texts
            frame = pixels(app)
            def rgb(x,y):
                index = ((y*2)*1280+x*2)*4
                return tuple(frame[index:index+3])
            for y,height,value,color in ((356,6,hp,ui.HEALTH),(370,4,stamina,ui.STAMINA)):
                for row in range(y-height//2,y+height//2):
                    for x in range(40,124):
                        expected = color if x < 40+round(84*value/100) else (35,32,29)
                        assert rgb(x,row) == expected,(name,x,row)
                assert rgb(39,y) == (8,11,12) and rgb(124,y) == (8,11,12)
            view.capture(app.output/f'hud/vitals-{name}.png')
            with patch.object(view,'hud_vitals',lambda game:None):
                view.draw(game)
                baseline = pixels(app)
            changed = [index//4 for index in range(0,len(frame),4)
                       if frame[index:index+4] != baseline[index:index+4]]
            x,y,w,h = VITALS_HUD_RECT
            assert changed and len(changed) < 8000
            assert all(x*2 <= point%1280 < (x+w)*2 and y*2 <= point//1280 < (y+h)*2
                       for point in changed), 'vitals cover the former panel or spill outside their bounds'
        game.player.hp,game.player.stamina = 73,42.
        view.draw(game)
        a,b = view.world(0,0),view.world(1,0)
        assert (b[0]-a[0],b[1]-a[1]) == (32,16)
        view.capture(app.output/'hud/01-explore.png')
        check_compass(app)
        hurt = Game(117,player_clips=view.player_catalog['clips'])
        hurt_clip = view.player_catalog['clips'][hurt.locomotion_clip_name('hurt')]
        hurt.take_guard_hit()
        assert view.player_pose(hurt) == (hurt_clip,0)
        hurt.time = .151
        assert view.player_pose(hurt) == (hurt_clip,2)
        hurt.time = .4
        assert view.player_pose(hurt) == view.locomotion_pose(hurt,'idle')
        game.player.x,game.player.y = 9.5,4.9
        game.update_visibility()
        labels(app)
        assert view.interaction_prompt is None, 'F prompt outside interaction range'
        press(app,p.SDLK_m)
        before = game.time
        assert '방문 지도' not in labels(app) and view.tool_action == 'map'
        if 'map-ne' in view.player_catalog['clips']:
            assert view.player_pose(game) == view.tool_pose(game,'map')
        for _ in range(10):
            step(app,.05)
        assert game.map_open and game.time > before
        texts = labels(app)
        assert '방문 지도' in texts and '중앙' not in texts
        view.capture(app.output/'hud/02-map.png')
        press(app,p.SDLK_BACKSPACE)
        assert not game.map_open and app.running
        game.puzzle_reserved_phase = game.next_phase
        texts = labels(app)
        assert any('P 문 · 다음 밤 개방 예정' in text for text in texts) and '퍼즐' not in texts
        view.capture(app.output/'hud/04-puzzle-reserved.png')
        game.puzzle_reserved_phase,game.puzzle_open = None,True
        wall = game.puzzle_gate[0]
        game.grid[wall[1]][wall[0]] = 0
        texts = labels(app)
        assert any('P 문 개방' in text for text in texts) and '퍼즐' not in texts
        view.capture(app.output/'hud/05-puzzle-open.png')
        game.phase_time,game.phase_warning = 55.,True
        assert not any(t in ('낮','밤','새벽') or '초' in t for t in labels(app))
        view.capture(app.output/'hud/03-phase-warning.png')
        # 사용한 샘도 F 입력을 소비하므로 겹친 퍼즐 안내와 P 배지를 숨기지 않는다.
        app.game = overlap = Game(25,player_clips=view.player_catalog['clips'])
        overlap.player.x,overlap.player.y = 5.5,2.25
        overlap.player.torch,overlap.fountain_used = True,True
        overlap.update_visibility()
        assert overlap.puzzle_available() and overlap.close_to(overlap.fountain)
        with patch.object(view,'badge',wraps=view.badge) as badge:
            texts = labels(app)
        assert '퍼즐' not in texts
        assert any(call.args[0] == 'P' for call in badge.call_args_list)
        press(app,p.SDLK_f)
        assert overlap.state == 'explore' and overlap.banner == '이미 사용한 샘물입니다'
        print('PASS: frameless 84px HP/ST tracks at 6/4px, full/partial/zero values and fixed bounds; unoccupied scenery stays visible.')
        print('PASS: full-width 32/16 projection, phase HUD, contextual F, no sidebar/debug list and live M map.')
        print('PASS: used-fountain/puzzle overlap matches F input priority and preserves the P badge.')
        from .check_mvp_guidance import run as check_mvp_guidance
        check_mvp_guidance(app)
        from .check_interaction_prompt import run as check_interaction_prompt
        check_interaction_prompt(app)
    finally:
        app.game = original
        app.release_input()
        view.draw(original)


def check_compass(app):
    game, view = app.game, app.view
    player = game.player
    start = player.x,player.y
    ex,ey = game.exit
    cx,cy = CENTER_COMPASS
    try:
        for dx,dy in ((1,1),(1,0),(1,-1),(0,-1),(-1,-1),(-1,0),(-1,1),(0,1),(0,0)):
            player.x,player.y = ex+.5-dx,ey+.5-dy
            view.draw(game)
            frame = pixels(app)
            sx,sy = 32*(dx-dy),16*(dx+dy)
            length = hypot(sx,sy) or 1.
            x,y = round(2*(cx+6*sx/length)),round(2*(cy+6*sy/length))
            offset = 4*(1280*y+x)
            assert tuple(frame[offset:offset+3]) == ui.FOCUS, (dx,dy)
    finally:
        player.x,player.y = start
