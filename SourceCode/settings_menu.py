"""Stone menu for display and sound. Coordinates use the title's 1280×800 canvas."""
import ctypes
from dataclasses import replace

import pico2d.pico2d as p
from . import ui_theme as ui
from .user_settings import fullscreen_modes, set_display


class MenuPanel:
    def __init__(self, project):
        self.panel = p.load_image(str(project/ui.ART_DIR/'puzzle-frame.png'))
        self.font = p.load_font(str(project/'sprite/fonts/Pretendard/Pretendard-SemiBold.otf'), 24)
        self.heading = p.load_font(str(project/'sprite/fonts/NotoSerifKR/NotoSerifKR.ttf'), 36)
        self.labels = {}

    @staticmethod
    def rect(x,y,w,h,color):
        p.SDL_SetRenderDrawColor(p.renderer,*color[:3],color[3] if len(color)==4 else 255)
        p.SDL_RenderFillRect(p.renderer,p.SDL_Rect(x,y,max(0,w),h))

    def text(self, value, x, y, color=ui.TEXT, *, heading=False, center=False):
        key = value,color,heading
        if key not in self.labels:
            font = self.heading if heading else self.font
            surface = p.TTF_RenderUTF8_Blended(font.font,value.encode('utf-8'),p.SDL_Color(*color,255))
            if not surface: return
            try:
                self.labels[key] = p.Image(p.SDL_CreateTextureFromSurface(p.renderer,surface))
            finally:
                p.SDL_FreeSurface(surface)
        label = self.labels[key]
        p.SDL_RenderCopy(p.renderer,label.texture,None,p.SDL_Rect(x-label.w//2 if center else x,y-label.h//2,label.w,label.h))

    def draw(self):
        w,h=ctypes.c_int(),ctypes.c_int()
        p.SDL_RenderGetLogicalSize(p.renderer,ctypes.byref(w),ctypes.byref(h))
        p.SDL_RenderSetLogicalSize(p.renderer,1280,800)
        try:
            p.SDL_SetRenderDrawBlendMode(p.renderer,p.SDL_BLENDMODE_BLEND)
            self.rect(0,0,1280,800,(0,0,0,170))
            p.SDL_RenderCopy(p.renderer,self.panel.texture,None,p.SDL_Rect(319,138,642,489))
            self.contents()
        finally:
            p.SDL_RenderSetLogicalSize(p.renderer,w.value,h.value)


class SettingsMenu(MenuPanel):
    row_y = (259, 326, 393, 460)
    left, right = 591, 861

    def __init__(self, project, preferences, audio=None):
        super().__init__(project)
        self.preferences = preferences
        self.draft = preferences.current
        self.audio = audio
        self.focus = 0
        self.drag = None
        self.error = ''
        self.modes, self.desktop = fullscreen_modes()

    def sizes(self):
        if self.draft.fullscreen:
            return sorted(self.modes)
        return sorted(set((*self.preferences.window_sizes, self.draft.resolution)))

    def level(self, index, value):
        key = ('music', 'sfx')[index-2]
        self.draft = replace(self.draft, **{key:max(0, min(100, value))})
        if self.audio:
            self.audio.set_levels(self.draft.music, self.draft.sfx)

    def adjust(self, direction):
        self.error = ''
        if self.focus == 0:
            self.draft = replace(self.draft, fullscreen=not self.draft.fullscreen)
            if self.draft.fullscreen and self.draft.resolution not in self.modes:
                self.draft = replace(self.draft, resolution=self.desktop)
        elif self.focus == 1:
            sizes = self.sizes()
            idx = sizes.index(self.draft.resolution) if self.draft.resolution in sizes else 0
            self.draft = replace(self.draft, resolution=sizes[(idx+direction)%len(sizes)])
        elif self.focus in (2,3):
            self.level(self.focus, getattr(self.draft, ('music','sfx')[self.focus-2])+direction*5)

    def cancel(self):
        if self.audio:
            self.audio.set_levels(self.preferences.current.music, self.preferences.current.sfx)
        return True

    def apply(self):
        previous = self.preferences.current
        display_changed = (previous.fullscreen,previous.resolution) != (self.draft.fullscreen,self.draft.resolution)
        try:
            if display_changed:
                set_display(self.draft)
            self.preferences.save(self.draft)
        except (OSError, RuntimeError):
            if display_changed:
                try:
                    set_display(previous, startup=True)
                except RuntimeError:
                    pass
            self.error = '설정을 적용할 수 없습니다. 다른 값을 선택해 주세요.'
            return False
        return True

    def event(self, event, point=None):
        if event.type == p.SDL_KEYDOWN and not event.key.repeat:
            key = event.key.keysym.sym
            if key in (p.SDLK_ESCAPE, p.SDLK_F2):
                return self.cancel()
            if key in (p.SDLK_UP, p.SDLK_DOWN, p.SDLK_TAB):
                previous = key == p.SDLK_UP or (key == p.SDLK_TAB and event.key.keysym.mod & p.KMOD_SHIFT)
                self.focus = (self.focus+(-1 if previous else 1))%6
            elif key in (p.SDLK_LEFT,p.SDLK_RIGHT):
                self.adjust(-1 if key == p.SDLK_LEFT else 1)
            elif key in (p.SDLK_RETURN,p.SDLK_KP_ENTER,p.SDLK_SPACE):
                if self.focus == 4: return self.apply()
                if self.focus == 5: return self.cancel()
                self.adjust(1)
        if event.type == p.SDL_WINDOWEVENT and event.window.event == p.SDL_WINDOWEVENT_FOCUS_LOST:
            self.drag = None
        if event.type == p.SDL_MOUSEBUTTONUP and event.button.button == p.SDL_BUTTON_LEFT:
            self.drag = None
        if point is None:
            return False
        x,y = point
        if event.type == p.SDL_MOUSEMOTION and self.drag is not None:
            self.level(self.drag, round((x-self.left)*100/(self.right-self.left)))
            return False
        clicked = event.type == p.SDL_MOUSEBUTTONDOWN and event.button.button == p.SDL_BUTTON_LEFT
        if not clicked and event.type != p.SDL_MOUSEMOTION:
            return False
        if 367 <= x < 913:
            for i, cy in enumerate(self.row_y):
                if abs(y-cy) <= 24:
                    self.focus = i
                    if clicked and i < 2:
                        self.adjust(-1 if x < (self.left+self.right)/2 else 1)
                    elif clicked:
                        self.drag = i
                        self.level(i, round((x-self.left)*100/(self.right-self.left)))
                    return False
        if 529 <= y <= 583 and 574 <= x <= 893:
            self.focus = 4 if x < 730 else 5
            if clicked: return self.apply() if self.focus==4 else self.cancel()
        return False

    def contents(self):
        self.text('설정',375,192,heading=True)
        values = ('전체화면' if self.draft.fullscreen else '창 모드',
                  ' × '.join(map(str,self.draft.resolution)), self.draft.music, self.draft.sfx)
        for i,(label,cy) in enumerate(zip(('화면 모드','해상도','배경음','효과음'),self.row_y)):
            col = ui.FOCUS if self.focus == i else ui.TEXT
            if self.focus == i: self.rect(353,cy-14,3,28,ui.BRASS)
            self.text(label,378,cy,col)
            if i<2:
                self.text('‹',self.left,cy,col,center=True)
                self.text(values[i],(self.left+self.right)//2,cy,col,center=True)
                self.text('›',self.right,cy,col,center=True)
            else:
                end=round((self.right-self.left)*values[i]/100)
                self.rect(self.left,cy-2,self.right-self.left,4,ui.RULE)
                self.rect(self.left,cy-2,end,4,ui.BRASS)
                self.rect(self.left+end-3,cy-8,6,16,col)
                self.text(str(values[i]),905,cy,col,center=True)
        for i,(x,label) in enumerate(((640,'적용'),(815,'취소')),4):
            self.text(label,x,554,ui.FOCUS if i==self.focus else ui.TEXT,center=True)
            if i==self.focus:self.rect(x-33,575,66,2,ui.BRASS)
        if self.error:self.text(self.error,640,600,ui.DANGER,center=True)


class ChoiceMenu(MenuPanel):
    def __init__(self, project, title, items):
        super().__init__(project)
        self.title = title
        self.items = items
        self.focus = 0
        self.top = 384 - (len(items)-1)*28

    @classmethod
    def exit_prompt(cls, project):
        return cls(project, '게임을 종료할까요?', [('back','취소'),('exit','게임 종료')])

    def event(self, event, point=None):
        if event.type == p.SDL_KEYDOWN and not event.key.repeat:
            key = event.key.keysym.sym
            if key == p.SDLK_ESCAPE: return 'back'
            if key in (p.SDLK_RETURN,p.SDLK_KP_ENTER,p.SDLK_SPACE):
                return self.items[self.focus][0]
            if key in (p.SDLK_UP,p.SDLK_DOWN,p.SDLK_TAB):
                back = key==p.SDLK_UP or (key==p.SDLK_TAB and event.key.keysym.mod & p.KMOD_SHIFT)
                self.focus = (self.focus+(-1 if back else 1))%len(self.items)
        if point is not None and 426 <= point[0] < 854:
            for i,(action,_) in enumerate(self.items):
                if abs(point[1]-(self.top+i*56)) <= 22:
                    self.focus = i
                    if event.type == p.SDL_MOUSEBUTTONDOWN and event.button.button==p.SDL_BUTTON_LEFT:
                        return action
        return None

    def contents(self):
        self.text(self.title,640,216,heading=True,center=True)
        for i,(_,label) in enumerate(self.items):
            y = self.top+i*56
            if i==self.focus:
                self.rect(426,y-21,428,42,(78,73,56,130))
                self.rect(426,y-20,3,40,ui.BRASS)
            self.text(label,640,y,ui.FOCUS if i==self.focus else ui.TEXT,center=True)


def close_requested(event):
    return (event.type==p.SDL_QUIT
            or (event.type==p.SDL_WINDOWEVENT and event.window.event==p.SDL_WINDOWEVENT_CLOSE)
            or (event.type==p.SDL_KEYDOWN and not event.key.repeat and event.key.keysym.sym==p.SDLK_x))
