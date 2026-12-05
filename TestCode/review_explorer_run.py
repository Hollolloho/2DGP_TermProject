"""Review running cycles at the game's displayed resolution on an empty field."""
import ctypes
from pathlib import Path

import pico2d.pico2d as p

from SourceCode.frame_timing import open_unsynced_canvas
from SourceCode.game_audio import Audio
from SourceCode.game_framework import run_loop
from SourceCode.game_view import LH, LW, SCALE, View
from SourceCode.maze_model import COLS, ROWS, Game
from SourceCode.ui_layout import fit_viewport
from SourceCode.window_input import disable_text_input


ROOT = Path(__file__).resolve().parents[1]
MOVE_KEYS = (p.SDLK_w, p.SDLK_a, p.SDLK_s, p.SDLK_d)
SHIFT_KEYS = (p.SDLK_LSHIFT, p.SDLK_RSHIFT)


class FlatRunReview:
    def __init__(self):
        self.view = View(ROOT)
        self.audio = Audio(ROOT, presentation=self.view.presentation)
        self.running = True
        self.held = set()
        self.reset()

    def reset(self):
        self.held.clear()
        self.paused = False
        self.game = Game(player_clips=self.view.player_catalog['clips'], presentation=self.view.presentation)
        self.game.grid = [[0]*COLS for _ in range(ROWS)]
        self.game.guard_hp = 0
        self.game.player.x,self.game.player.y = COLS/2, ROWS/2

    def step_frame(self, delta):
        if self.paused and self.game.player.state == 'sprint':
            clip,index = self.view.player_pose(self.game)
            count = len(clip['frames'])
            offset = clip.get('phase_offset_frames',0)
            self.game.player.gait_phase = ((index+delta-offset) % count)/count

    def handle_events(self):
        event = p.SDL_Event()
        while p.SDL_PollEvent(ctypes.byref(event)):
            if event.type == p.SDL_QUIT:
                self.running = False
            elif event.type == p.SDL_WINDOWEVENT:
                if event.window.event == p.SDL_WINDOWEVENT_FOCUS_LOST:
                    self.held.clear()
                elif event.window.event == p.SDL_WINDOWEVENT_FOCUS_GAINED:
                    disable_text_input(p)
            elif event.type == p.SDL_KEYUP:
                self.held.discard(event.key.keysym.sym)
            elif event.type == p.SDL_KEYDOWN and not event.key.repeat:
                key = event.key.keysym.sym
                if key in MOVE_KEYS or key in SHIFT_KEYS:
                    self.held.add(key)
                elif key == p.SDLK_r:
                    self.reset()
                elif key == p.SDLK_SPACE:
                    self.paused = not self.paused
                elif key in (p.SDLK_LEFT,p.SDLK_RIGHT):
                    self.step_frame(1 if key == p.SDLK_RIGHT else -1)
                elif key == p.SDLK_ESCAPE:
                    self.running = False

    def update(self, dt):
        if self.paused:
            return
        dx = int(p.SDLK_s in self.held)-int(p.SDLK_w in self.held)
        dy = int(p.SDLK_a in self.held)-int(p.SDLK_d in self.held)
        # The preview keeps the field open and allows repeated sprint cycles.
        self.game.phase_time = 0.
        self.game.player.stamina = 100.
        self.game.update(dt,dx,dy,any(key in self.held for key in SHIFT_KEYS))
        self.audio.update(self.game)

    def render(self, dt):
        view,game = self.view,self.game
        if view.presentation.refresh():
            self.audio.reload_settings()
        p.SDL_SetRenderTarget(p.renderer,view.logical)
        view.clear((55,58,59,255))
        view.position_camera(game)
        x,y = view.world(game.player.x,game.player.y)
        clip,index = view.player_pose(game)
        rect = clip['frames'][index]['rect']
        px,py = view.player_catalog['pivot']
        view.image(clip.get('body_texture','player'),(x-px,y-py,rect[2],rect[3]),rect)
        label = '8프레임 달리기'
        if game.player.state == 'sprint':
            label += f'  {index:02d}/{len(clip["frames"])-1:02d}'
        view.text(label,12,8,size='small')
        view.text('WASD 이동 · Shift 달리기 · R 중앙',12,29,size='small')
        view.text('Space 일시정지 · ← → 프레임',12,47,size='small')
        p.SDL_SetRenderTarget(p.renderer,None)
        view.clear((0,0,0,255))
        viewport = p.SDL_Rect(*fit_viewport(*view.output_size()))
        if viewport.w and viewport.h:
            p.SDL_RenderCopy(p.renderer,view.logical,None,viewport)
        p.SDL_RenderPresent(p.renderer)

    def save_status(self):
        pass

    def finish(self):
        self.audio.close()
        self.view.close()


def main():
    open_unsynced_canvas(p,LW*SCALE,LH*SCALE)
    review = None
    try:
        disable_text_input(p)
        p.SDL_SetWindowTitle(p.window,b'2DGP | Flat Ground - Walk Reference Run')
        p.SDL_HideWindow(p.window)
        p.SDL_ShowWindow(p.window)
        p.SDL_RaiseWindow(p.window)
        review = FlatRunReview()
        run_loop(review,p)
    finally:
        if review is not None:
            review.finish()
        p.close_canvas()


if __name__ == '__main__':
    main()
