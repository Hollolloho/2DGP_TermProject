"""Repeatable safe routes using the same SDL input path as a player.

These are test directors, not automatic movement in the shipped game.
"""
from math import ceil
from SourceCode.maze_model import TRAP_PLANES, TRAP_LENGTH, TRAP_LATERAL, blade_position


def boulder_forward(room):
    return room.time >= .5 and (room.z < 17.5 or room.time >= 8.75)


def walk_boulder(app, p, fps):
    from .check_boulder_render import keys
    game=app.game;room=game.boulder_room;hp=game.player.hp
    for _ in range(ceil(16*fps)):
        if game.state != 'trap':break
        keys(app,(p.SDLK_w,) if boulder_forward(room) else ())
        app.update(1/fps)
    keys(app)
    assert game.state=='explore' and game.boulder_completed
    assert game.player.hp==hp and room.contacts==0


def walk_blade(app, p, fps):
    from .check_boulder_render import keys
    game=app.game;hp=game.player.hp;dt=1/fps
    assert game.trap_yaw==0.
    def until(condition,seconds):
        for _ in range(ceil(seconds*fps)+1):
            if condition():return
            assert game.state=='trap' and game.player.hp==hp
            app.update(dt)
        raise AssertionError('blade safe route timed out')
    for index,plane in enumerate(TRAP_PLANES):
        keys(app,(p.SDLK_w,))
        until(lambda:game.trap_progress*TRAP_LENGTH>=plane*TRAP_LENGTH-.65,5)
        keys(app)
        until(lambda:abs(game.trap_velocity)<1e-8,1)
        # Move to the farther wall, then watch the floor marker until its next
        # full crossing window stays away from this side for at least a second.
        side=-1 if blade_position(game.time,index)>0 else 1
        keys(app,(p.SDLK_a if side<0 else p.SDLK_d,))
        until(lambda:game.trap_x*side>=.96,3)
        keys(app)
        until(lambda:abs(game.trap_side_velocity)<1e-8,1)
        def clear():
            return min(abs(game.trap_x-blade_position(game.time+t/20,index))*TRAP_LATERAL
                       for t in range(21))>.66
        until(clear,5)
        keys(app,(p.SDLK_w,))
        until(lambda:game.trap_progress*TRAP_LENGTH>plane*TRAP_LENGTH+.55,3)
        keys(app)
    keys(app,(p.SDLK_w,))
    until(lambda:game.state!='trap',3)
    keys(app)
    assert game.state=='explore' and game.trap_completed and game.player.hp==hp
