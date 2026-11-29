"""Guardian FSM timing, actual pathing, hit checks and game-state boundaries."""
import math
from SourceCode.maze_model import Game, GUARD_DETECT_SECONDS, GUARD_LOST_SECONDS
from SourceCode.maze_model import GUARD_WINDUP, GUARD_COOLDOWN, PHASE_SECONDS
from SourceCode.mouse_maze import START_CELL, cell_center
from .check_waypoint_maze import SOLUTION_CORNERS


def arena():
    g = Game(117)
    g.grid = [[int(x in (0,30) or y in (0,22)) for x in range(31)] for y in range(23)]
    g.guard_home = (10,10)
    g.guard = g.guard_home
    g.guard_patrol_route = ((10,10),(11,10))
    g.player.x,g.player.y = 12.5,10.5
    g.reset_guard()
    return g


def advance(g, seconds, hz):
    for _ in range(count := max(1, math.ceil(seconds*hz))):
        g.update(seconds/count)
        assert g.can_stand(g.guard_x,g.guard_y), ('guardian entered wall', g.guard)
    return g


def attack(g, hz):
    advance(g, GUARD_DETECT_SECONDS-.01, hz)
    assert g.guard_state == 'detected' and g.guard_attack_at is None
    advance(g, .01, hz)
    assert g.guard_state == 'attack' and g.guard_attack_at is not None
    assert math.isclose(g.guard_attack_at-g.guard_attack_started, GUARD_WINDUP)


def check(hz):
    g = arena()
    g.player.x,g.player.y = 25.5,20.5
    advance(g,.3,hz)
    assert g.guard_state == 'patrol' and (g.guard_x,g.guard_y) != (10.5,10.5)

    g = arena()
    attack(g,hz)
    advance(g,GUARD_WINDUP-.01,hz)
    assert g.player.hp == 100
    advance(g,.01,hz)
    assert g.player.hp == 85 and g.guard_state == 'attack'
    advance(g,GUARD_COOLDOWN-.01,hz)
    assert g.guard_attack_at is None and g.player.hp == 85
    advance(g,.02,hz)
    assert g.guard_state == 'attack'

    # Actual walk behind a locked +X swing during its 450ms windup.
    g = arena()
    g.player.x,g.player.y = g.guard_x+.50,g.guard_y+.35
    attack(g,hz)
    locked = g.guard_direction
    for _ in range(count := math.ceil(GUARD_WINDUP*hz)):
        g.update(GUARD_WINDUP/count, -1, 0)
    assert g.guard_direction == locked == 2 and g.player.x < g.guard_x
    assert g.player.hp == 100 and g.guard_attack_at is None

    g = arena()
    g.grid[10][13] = 1
    advance(g,.2,hz)
    last = g.guard_last_seen
    g.player.x = 14.5
    advance(g,GUARD_LOST_SECONDS-.05,hz)
    assert g.guard_state == 'detected' and g.guard_last_seen == last
    assert g.guard_x <= last[0]+.5
    g.player.x = 12.5
    advance(g,.01,hz)
    assert g.guard_hidden_seconds == 0 and 0 < g.guard_visible_seconds < GUARD_DETECT_SECONDS
    g.player.x = 14.5
    advance(g,GUARD_LOST_SECONDS,hz)
    assert g.guard_state == 'patrol' and g.guard_last_seen is None and g.guard_attack_at is None

    g = arena()
    attack(g,hz)
    g.player.x = 20.5
    advance(g,GUARD_WINDUP,hz)
    assert g.player.hp == 100 and g.guard_attack_at is None

    for block_before in (False,True):
        g = arena()
        g.player.x,g.player.y = 11.3,11.3
        if not block_before:
            attack(g,hz)
        g.grid[10][11] = g.grid[11][10] = 1
        advance(g,2 if block_before else GUARD_WINDUP,hz)
        assert g.player.hp == 100 and g.guard_attack_at is None
        if block_before:
            assert g.guard_state == 'patrol'

    g = arena()
    attack(g,hz)
    g.phase_time = PHASE_SECONDS-.01
    advance(g,.02,hz)
    assert g.state == 'shifting' and g.guard_state == 'patrol'
    assert g.guard_attack_at is None and g.guard_visible_seconds == 0
    position = g.guard_x,g.guard_y
    advance(g,.1,hz)
    assert (g.guard_x,g.guard_y) == position and g.player.hp == 100

    for room in ('blade','path_room'):
        g = arena()
        attack(g,hz)
        if room == 'blade':
            g._enter_trap('blade')
        else:
            g.player.x,g.player.y = g.path_entry[0]+.5,g.path_entry[1]+.5
            assert g.enter_path_room()
        assert g.guard_state == 'patrol' and g.guard_attack_at is None
        position = g.guard_x,g.guard_y
        advance(g,.3,hz)
        assert (g.guard_x,g.guard_y) == position and g.player.hp == 100

    g = Game(117)
    near = g.puzzle_gate[1]
    g.player.x,g.player.y = near[0]+.5,near[1]+.5
    g.guard = near
    g.update_visibility();g.interact()
    assert g.state == 'puzzle'
    g.puzzle.press(cell_center(*START_CELL))
    for node in SOLUTION_CORNERS[:4]:
        g.drag_puzzle(cell_center(*node))
    saved = g.puzzle.path[:], g.puzzle.progress
    attack(g,hz)
    advance(g,GUARD_WINDUP,hz)
    assert g.player.hp == 85 and g.state == 'explore'
    g.interact()
    assert g.state == 'puzzle' and (g.puzzle.path,g.puzzle.progress) == saved

    g = arena()
    attack(g,hz)
    g.player.hp = 0
    g.fail()
    assert g.guard_state == 'patrol' and g.guard_attack_at is None
    fresh = Game(117,run_number=1)
    assert fresh.guard_state == 'patrol' and fresh.guard_last_seen is None
    print(f'PASS: {hz} Hz patrol/detected/attack, continuous 1s/2s timers, reacquisition, last-position tracking, hit/wall/reach/cooldown, phase/room/death/reset and puzzle interruption/resume.')


if __name__ == '__main__':
    for hz in (30,60,120,144):
        check(hz)
