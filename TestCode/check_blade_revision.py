"""Blade volume, shared collision dimensions and an avoid/wait input route."""
from math import isclose, hypot, pi
from unittest.mock import patch
from SourceCode.maze_model import (Game, TRAP_PLANES, TRAP_LENGTH, TRAP_LATERAL,
                                  BLADE_RADIUS, PLAYER_RADIUS, BLADE_HALF_THICKNESS,
                                  blade_position, blade_contact)


def check_contact():
    for index,plane in enumerate(TRAP_PLANES):
        time=.7;cx=blade_position(time,index)*TRAP_LATERAL;z=plane*TRAP_LENGTH
        for sign in (-1,1):
            inside=(cx+sign*(BLADE_RADIUS+PLAYER_RADIUS-.001),z)
            outside=(cx+sign*(BLADE_RADIUS+PLAYER_RADIUS+.001),z)
            assert blade_contact(time,0,index,inside,inside)
            assert not blade_contact(time,0,index,outside,outside)
        assert not blade_contact(time,0,index,(cx,z+.23),(cx,z+.23))
        for hz in (30,60,120,144):
            assert blade_contact(time,1/hz,index,(cx-2,z),(cx+2,z))
            assert blade_contact(time,1/hz,index,(cx,z-2),(cx,z+2))
            assert not blade_contact(time,1/hz,index,(cx+2,z-2),(cx+2,z+2))


def run(app):
    import pico2d.pico2d as p
    from .check_boulder_render import press,picture,pixels,labels
    from .trap_routes import walk_blade
    original=app.game
    try:
        check_contact()
        def entered(seconds=0.):
            app.game=g=Game(117,player_clips=app.view.player_catalog['clips'],test_course=True)
            app.release_input();g.guard_hp=0;g.time=seconds;g.player.stamina=0.
            g.player.x,g.player.y=g.trap_cell[0]+.5,g.trap_cell[1]+.5
            g.update_visibility();press(app,p.SDLK_f)
            assert g.state=='trap' and g.trap_kind=='blade'
            return g
        g=entered()
        assert any('W/S' in t for t in labels(app))
        for _ in range(64):app.update(.05)
        assert not any('W/S' in t for t in labels(app))
        press(app,p.SDLK_BACKSPACE);press(app,p.SDLK_f)
        assert any('W/S' in t for t in labels(app))
        for hz in (30,60,120,144):
            for seconds in (0.,1.7,3.2,6.1):
                g=entered(seconds);walk_blade(app,p,hz)
                assert g.player.hp==100 and g.player.stamina==0.
            print(f'PASS: {hz} Hz four entry timings, normal SDL strafe/wait/W clears every blade without damage or sprint.')
        for name,progress,x,yaw in (('front',.1,0,0),('side',TRAP_PLANES[0],-1,pi/2),
                                    ('back',.9,0,pi),('oblique',.2,-.6,.7)):
            g=entered();g.trap_progress=progress;g.trap_x=x;g.trap_yaw=yaw
            picture(app)
            corridor=app.view.corridor
            assert len(corridor.blade_outline)==96
            assert isclose(max(hypot(x,y) for x,y,*_ in corridor.blade_outline),1.)
            for index,plane in enumerate(TRAP_PLANES):
                cx=blade_position(g.time,index)*TRAP_LATERAL;z=plane*TRAP_LENGTH
                mesh,triangles=corridor.blade_geometry(g,cx,1.45,z,g.time, (238,234,218))
                count=len(corridor.blade_outline)+1
                assert mesh[0][:3]==(cx,1.45,z-BLADE_HALF_THICKNESS)
                assert mesh[count][:3]==(cx,1.45,z+BLADE_HALF_THICKNESS)
                assert all(hypot(v[0]-cx,v[1]-1.45)<=BLADE_RADIUS+1e-9 for v in mesh)
                assert isclose(max(hypot(v[0]-cx,v[1]-1.45) for v in mesh),BLADE_RADIUS)
                assert all(abs(v[2]-z)<=BLADE_HALF_THICKNESS+1e-9 for v in mesh)
            g.ui_time+=.4;picture(app)
            assert len(set(pixels(app)[::4]))>20
            app.view.capture(app.output/f'blade-volume-{name}.png')
        print('PASS: front/back faces share collision centres, .34m radius and 5cm thickness; front/side/back/oblique SDL frames rendered.')
    finally:
        app.game=original;app.release_input();picture(app)
