"""키보드·마우스 입력을 현재 게임에 전달하는 플레이 모드."""
import ctypes
import json
import pico2d.pico2d as p
from .maze_model import Game
from .game_view import View, LW, LH, PUZZLE_OFFSET_X, CHOICE_CARD_RECTS, CHOICE_CONFIRM_RECT, RESULT_RESTART_RECT
from .game_view import MAP_CONTROL_RECT
from .game_audio import Audio
from .first_person import MouseLook, turned_yaw
from .window_input import disable_text_input
from .presentation import Presentation
from .puzzle_layout import connection_cell, connection_piece_at, on_loose_floor
from .ui_layout import window_to_logical
from .game_view import PATH_INTRO_CONFIRM_RECT


class PlayMode:
    def __init__(self, project, args, *, output=None):
        self.seed, self.smoke = args.seed, args.smoke
        self.test_course = getattr(args, 'test_course', False)
        self.output = project / "output/topdown" if output is None else output
        self.output.mkdir(parents=True, exist_ok=True)
        from .user_settings import UserSettings
        self.project = project
        self.preferences = getattr(args, 'preferences', None) or UserSettings(
            project, profile=self.output.parent/'settings.json' if output is not None else None)
        self.presentation = Presentation(project)
        self.view = View(project, course_entrances=self.test_course, presentation=self.presentation)
        self.game = self.new_game()
        self.game.reveal_all = args.overview
        if args.trap_preview:
            self.game.player.x,self.game.player.y=self.game.trap_cell[0]+.5,self.game.trap_cell[1]+.5
            self.game.player.torch=True
            self.game.interact()
        self.held = set()
        self.puzzle_mouse_held = False
        self.choice_owner = None
        self.focused = self.smoke or bool(p.SDL_GetWindowFlags(p.window) & p.SDL_WINDOW_INPUT_FOCUS)
        self.mouse_inside = self.smoke or bool(p.SDL_GetWindowFlags(p.window) & p.SDL_WINDOW_MOUSE_FOCUS)
        self.mouse = MouseLook(p)
        self.running = True
        self.audio = Audio(project, presentation=self.presentation)
        self.audio.set_levels(self.preferences.current.music,self.preferences.current.sfx)

    def new_game(self, run_number=0):
        return Game(self.seed, run_number, self.view.player_catalog['clips'],
                    test_course=self.test_course, presentation=self.presentation)

    def restart(self):
        self.game = self.new_game(self.game.run_number+1)
        self.release_input()
        self.sync_mouse()

    def release_input(self):
        self.held.clear()
        self.game.cancel_puzzle_drag()
        self.game.choice_confirm_requested = False
        self.view.connection_pointer = None
        self.puzzle_mouse_held = False
        self.game.boulder_return_requested = self.game.boulder_exit_requested = False
        self.view.choice_hover = None
        self.view.map_hover = False

    def toggle_map(self):
        self.game.map_open = not self.game.map_open
        self.game.map_opened_at = self.game.ui_time if self.game.map_open else None
        self.held.clear()

    def over_map_control(self, point):
        x,y,w,h = MAP_CONTROL_RECT
        return (self.game.state == 'explore' and point is not None
                and x <= point[0] < x+w and y <= point[1] < y+h)

    def sync_choice_focus(self):
        owner = self.game if self.game.state == 'puzzle' and self.game.puzzle_tab == 'choice' else None
        if owner is not self.choice_owner:
            self.choice_owner = owner
            preview = owner.shortcut_choice.preview if owner is not None else None
            self.view.choice_focus, self.view.choice_hover = preview if preview is not None else 0, None

    @staticmethod
    def choice_control_at(point):
        if point is not None:
            for index,(x,y,w,h) in enumerate((*CHOICE_CARD_RECTS,CHOICE_CONFIRM_RECT)):
                if x <= point[0] < x+w and y <= point[1] < y+h:return index
        return None

    def choice_key(self, key, modifiers):
        if self.choice_owner is None or key not in (p.SDLK_LEFT,p.SDLK_RIGHT,p.SDLK_UP,p.SDLK_DOWN,
                                                   p.SDLK_TAB,p.SDLK_RETURN,p.SDLK_KP_ENTER):
            return False
        if self.game.choice_confirm_requested:return True
        focus = self.view.choice_focus
        if key == p.SDLK_TAB:
            focus = (focus+(-1 if modifiers & p.KMOD_SHIFT else 1)) % 3
        elif key in (p.SDLK_LEFT,p.SDLK_RIGHT):
            focus = (0 if key == p.SDLK_LEFT else 1) if focus == 2 else 1-focus
        elif key == p.SDLK_UP:
            focus = self.game.shortcut_choice.preview if self.game.shortcut_choice.preview is not None else 0
        elif key == p.SDLK_DOWN:focus = 2
        elif focus < 2:self.game.select_shortcut(focus)
        else:self.game.request_shortcut_confirmation()
        self.view.choice_focus, self.view.choice_hover = focus, None
        return True

    def sync_mouse(self):
        self.mouse.capture(self.running and self.focused and self.mouse_inside and self.game.state == 'trap')

    def handle_events(self):
        self.sync_mouse()
        event = p.SDL_Event()
        while p.SDL_PollEvent(ctypes.byref(event)):
            self.sync_choice_focus()
            if event.type == p.SDL_QUIT:
                self.running = False
            elif event.type == p.SDL_WINDOWEVENT and event.window.event == p.SDL_WINDOWEVENT_FOCUS_LOST:
                self.focused = False
                self.sync_mouse()
                self.release_input()
            elif event.type == p.SDL_WINDOWEVENT and event.window.event == p.SDL_WINDOWEVENT_FOCUS_GAINED:
                disable_text_input(p)
                self.focused = True
                self.sync_mouse()
            elif event.type == p.SDL_WINDOWEVENT and event.window.event in (p.SDL_WINDOWEVENT_ENTER,p.SDL_WINDOWEVENT_LEAVE):
                self.mouse_inside = event.window.event == p.SDL_WINDOWEVENT_ENTER
                if not self.mouse_inside:
                    self.view.choice_hover = None
                    self.view.map_hover = False
                if not self.mouse_inside and self.game.state == 'trap':
                    self.release_input()
                self.sync_mouse()
            elif not self.focused:
                continue
            elif event.type == p.SDL_KEYUP:
                self.held.discard(event.key.keysym.sym)
            elif event.type == p.SDL_KEYDOWN:
                if event.key.repeat:
                    continue
                key = event.key.keysym.sym
                if self.game.state == 'path_room' and self.game.path_intro_open:
                    self.held.clear()
                    if key in (p.SDLK_RETURN,p.SDLK_KP_ENTER,p.SDLK_SPACE,p.SDLK_f):
                        self.game.confirm_path_intro()
                    elif key == p.SDLK_ESCAPE:
                        self.game.return_from_path()
                    elif key == p.SDLK_r:
                        self.restart()
                    continue
                if self.game.state in ('clear','failed') and key in (p.SDLK_RETURN,p.SDLK_KP_ENTER):
                    self.restart()
                    continue
                if self.choice_key(key,event.key.keysym.mod):
                    continue
                if key == p.SDLK_r and self.game.state == 'path_room':
                    self.game.rotate_connection()
                    continue
                if (self.game.state == 'path_room' and self.game.world_path.stage == 'entering'
                        and key not in (p.SDLK_ESCAPE,p.SDLK_F10)):
                    continue
                # 변형과 퍼즐 중 이동 키를 보관하지 않는다.
                if self.game.state in ('shifting', 'puzzle') and key not in (p.SDLK_r, p.SDLK_ESCAPE, p.SDLK_F10):
                    continue
                self.held.add(key)
                if key == p.SDLK_ESCAPE:
                    previous = self.game.state
                    if self.game.map_open:
                        self.toggle_map()
                    elif self.game.state == 'path_room':
                        self.game.return_from_path()
                    elif self.game.state == 'puzzle':
                        self.game.close_puzzle()
                    elif self.game.state == 'trap':
                        if self.game.trap_kind == 'boulder':
                            self.game.request_boulder_return()
                        else:
                            self.game.return_from_trap()
                            self.sync_mouse()
                    else:
                        self.running = False
                    if previous != self.game.state:
                        self.held.clear()
                elif key == p.SDLK_f:
                    previous = self.game.state
                    self.game.interact()
                    self.sync_mouse()
                    if previous != 'explore' or self.game.state != 'explore':
                        self.held.clear()
                elif key == p.SDLK_m and self.game.state == 'explore':
                    self.toggle_map()
                elif key == p.SDLK_v and self.game.state == 'explore':
                    self.game.reveal_all = not self.game.reveal_all
                elif key == p.SDLK_r:
                    self.restart()
                elif key == p.SDLK_F10:
                    self.view.capture(self.output/'manual.png')
                    self.game.message('output/topdown/manual.png 저장')
            elif event.type == p.SDL_MOUSEBUTTONDOWN and event.button.button == p.SDL_BUTTON_LEFT:
                point = self.mouse_point(event.button)
                if self.game.state == 'path_room' and self.game.path_intro_open:
                    x,y,w,h = PATH_INTRO_CONFIRM_RECT
                    if point is not None and x <= point[0] < x+w and y <= point[1] < y+h:
                        self.game.confirm_path_intro()
                    self.held.clear()
                    self.puzzle_mouse_held = True
                    continue
                if self.choice_owner is not None:
                    control = self.choice_control_at(point)
                    if control is not None and not self.game.choice_confirm_requested:
                        self.view.choice_focus = control
                    self.view.choice_hover = control
                if point is None:
                    self.puzzle_mouse_held = True
                    continue
                if self.over_map_control(point):
                    if not self.puzzle_mouse_held:
                        self.toggle_map()
                    self.puzzle_mouse_held = True
                elif self.game.state in ('clear','failed'):
                    x,y,w,h = RESULT_RESTART_RECT
                    if x <= point[0] < x+w and y <= point[1] < y+h:self.restart()
                    self.puzzle_mouse_held = True
                elif self.game.state in ('puzzle','path_room'):
                    if not self.puzzle_mouse_held:
                        if self.game.state == 'path_room':
                            self.view.connection_pointer = point
                            index = connection_piece_at(self.game.connection,point)
                            if index is not None:
                                self.game.pick_connection(index)
                        elif self.game.puzzle_tab == 'choice':
                            if control in (0,1):self.game.select_shortcut(control)
                            elif control == 2:self.game.request_shortcut_confirmation()
                        else:
                            self.game.puzzle.press(point)
                    self.puzzle_mouse_held = True
                elif not self.puzzle_mouse_held:
                    contact = self.game.attack(self.movement_axes())
                    if contact is not None:
                        self.audio.play_slash(contact)
            elif event.type == p.SDL_MOUSEBUTTONUP and event.button.button == p.SDL_BUTTON_LEFT:
                point = self.mouse_point(event.button)
                if point is None:
                    self.game.cancel_puzzle_drag()
                    self.view.connection_pointer = None
                if self.game.state == 'path_room' and self.puzzle_mouse_held and not self.game.path_intro_open:
                    if point is not None:
                        self.game.drop_connection(connection_cell(point),shelf=on_loose_floor(point))
                self.game.puzzle.release()
                self.puzzle_mouse_held = False
            elif event.type == p.SDL_MOUSEMOTION:
                if self.game.state == 'path_room' and self.game.path_intro_open:
                    continue
                if self.game.state == 'explore':
                    self.view.map_hover = self.over_map_control(self.mouse_point(event.motion))
                if self.choice_owner is not None:
                    self.view.choice_hover = self.choice_control_at(self.mouse_point(event.motion))
                if self.game.state == 'trap':
                    delta = self.mouse.delta(event.motion)
                    if self.game.trap_kind == 'boulder':
                        room = self.game.boulder_room
                        room.yaw = turned_yaw(room.yaw, delta)
                    else:
                        self.game.trap_yaw = turned_yaw(self.game.trap_yaw, delta)
                elif not event.motion.state & p.SDL_BUTTON_LMASK:
                    self.game.cancel_puzzle_drag()
                    self.puzzle_mouse_held = False
                elif self.game.state in ('puzzle','path_room'):
                    point = self.mouse_point(event.motion)
                    if self.game.state == 'path_room':
                        self.view.connection_pointer = point
                    elif point is not None and self.game.puzzle_tab == 'maze':
                        self.game.drag_puzzle(point)

        if not self.smoke and not p.SDL_GetWindowFlags(p.window) & p.SDL_WINDOW_INPUT_FOCUS:
            self.focused = False
            self.release_input()
        self.sync_mouse()
        self.sync_choice_focus()

    def mouse_point(self, event):
        width, height = ctypes.c_int(), ctypes.c_int()
        p.SDL_GetWindowSize(p.window, ctypes.byref(width), ctypes.byref(height))
        point = window_to_logical((event.x,event.y),(width.value,height.value),self.view.output_size())
        if point is None:return None
        offset = PUZZLE_OFFSET_X if self.game.state == 'puzzle' and self.game.puzzle_tab == 'maze' else 0
        return point[0]-offset,point[1]

    def movement_axes(self):
        horizontal = int(p.SDLK_d in self.held)-int(p.SDLK_a in self.held)
        vertical = int(p.SDLK_s in self.held)-int(p.SDLK_w in self.held)
        if self.game.state in ('explore','path_room'):
            return vertical, -horizontal
        return horizontal, vertical

    def update(self, dt):
        dx, dy = self.movement_axes()
        previous = self.game.state
        self.game.update(dt,dx,dy,bool(self.held & {p.SDLK_LSHIFT,p.SDLK_RSHIFT}))
        if self.game.state == 'path_room' and self.game.path_intro_open:
            self.held.clear()
        if previous!=self.game.state:
            self.held.clear()
            self.view.map_hover = False
        self.sync_choice_focus()
        self.sync_mouse()
        if not self.smoke:
            self.audio.update(self.game)

    def save_status(self):
        self.output.mkdir(parents=True,exist_ok=True)
        g=self.game
        (self.output/'session.json').write_text(json.dumps({'mode':g.state,'player':[round(g.player.x,3),round(g.player.y,3)],
            'spawn':g.spawn,'trap':g.trap_cell,'phase':g.phase,'layout_phase':g.layout_phase,
            'layout_revision':g.layout_revision,'run':g.run_number,'torch':g.player.torch,
            'map_open':g.map_open,'full_view':g.reveal_all,'visited':len(g.visited),
            'player_fsm':g.player.state,'time':round(g.time,2)},indent=2),encoding='utf-8')


    def render(self, dt):
        if self.presentation.refresh():
            self.audio.reload_settings()
        self.view.compass_held = p.SDLK_c in self.held
        self.view.draw(self.game, 1 / max(.001, dt))
        p.SDL_RenderPresent(p.renderer)

    def finish(self):
        self.running = False
        self.sync_mouse()
        self.audio.close()
        self.view.close()
