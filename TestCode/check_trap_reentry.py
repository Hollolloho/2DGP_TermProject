"""Blade re-entry resets yaw/hurt flash through actual SDL F/Backspace/mouse/W."""
from math import pi
from SourceCode.maze_model import Game, TRAP_PLANES, blade_position
from .check_boulder_render import press, keys, move_mouse


def run(app):
    import pico2d.pico2d as p
    original = app.game
    try:
        app.game = g = Game(117,player_clips=app.view.player_catalog['clips'])
        app.release_input()
        x,y = g.trap_cell
        g.player.x,g.player.y = x+.5,y+.5
        g.player.torch = True;g.update_visibility()
        press(app,p.SDLK_f)
        assert g.state == 'trap' and g.trap_kind == 'blade'
        # Reproduce a real hit, then look backwards and cancel.
        g.trap_progress = TRAP_PLANES[0]
        g.trap_x = blade_position(g.time+.01,0)
        app.update(.01)
        assert g.player.hp == 80 and g.trap_hit_at == g.time
        move_mouse(app,8000);move_mouse(app,1200)
        assert abs(abs(g.trap_yaw)-pi) < 1e-9
        keys(app,(p.SDLK_w,))
        press(app,p.SDLK_BACKSPACE)
        outside = g.player.x,g.player.y
        assert not app.held
        app.update(.01)
        assert (g.player.x,g.player.y) == outside
        press(app,p.SDLK_f)
        assert g.trap_progress == g.trap_x == g.trap_yaw == g.trap_movement_yaw == 0.
        assert g.trap_hit_at < g.time-.22 and g.trap_velocity == g.trap_side_velocity == 0.
        move_mouse(app,8000)
        assert g.trap_yaw == 0.
        keys(app,(p.SDLK_w,))
        for _ in range(30):
            app.update(1/144)
        keys(app)
        assert g.trap_progress > 0 and g.trap_velocity > 0 and g.player.hp == 80
        print('PASS: SDL blade hit -> mouse half-turn -> Backspace/F re-entry resets both yaws and flash; first delta suppressed, 144Hz W advances.')
    finally:
        app.game = original;app.release_input();app.sync_mouse()
