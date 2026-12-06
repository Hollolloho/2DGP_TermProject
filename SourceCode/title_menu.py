"""게임 시작 전 타이틀과 조작법 화면."""
import ctypes
import json
from .window_input import disable_text_input
from .frame_timing import FramePacer
from . import ui_theme as theme
from time import perf_counter

import pico2d.pico2d as p
from .title_atmosphere import TitleTorch, draw_dust


BUTTONS = (('start','게임 시작'), ('controls','조작법'), ('settings','설정'), ('exit','종료'))
TITLE_SIZE = (1280,800)
CREAM = (249, 232, 204)
GOLD = (228, 180, 114)
MUTED = (211, 190, 162)
CONTROLS = (
    ('W / A / S / D', '통로 이동  ↖ / ↙ / ↘ / ↗'),
    ('Shift + 이동', '달리기'),
    ('좌클릭', '단검 한 번 베기'),
    ('좌클릭 드래그', '누른 채 움직여 마우스 미로 풀기'),
    ('F', '상호작용'),
    ('M / 지도 클릭', '방문 지도 열기·닫기'),
    ('C 길게', '정지 중 나침반 들기'),
    ('Esc / X', '일시정지 / 게임 종료 확인'),
    ('R', '새 회차 시작'),
    ('F2', '설정 열기'),
)


def contains(rect, x, y):
    return rect.x <= x < rect.x + rect.w and rect.y <= y < rect.y + rect.h


def discard_startup_input():
    # 로딩 중 누른 키·버튼은 비우고 창 닫기 이벤트는 남긴다.
    p.SDL_PumpEvents()
    p.SDL_FlushEvents(p.SDL_KEYDOWN, p.SDL_KEYUP)
    p.SDL_FlushEvents(p.SDL_MOUSEBUTTONDOWN, p.SDL_MOUSEBUTTONUP)


def show_title_menu(project, preferences=None, *, confirm_exit=False):
    from .user_settings import UserSettings
    if preferences is None:
        preferences = UserSettings(project)
    width,height = ctypes.c_int(),ctypes.c_int()
    p.SDL_RenderGetLogicalSize(p.renderer,ctypes.byref(width),ctypes.byref(height))
    assert p.SDL_RenderSetLogicalSize(p.renderer,*TITLE_SIZE) == 0
    try:
        return title_menu(project/theme.ART_DIR, preferences, project, confirm_exit)
    finally:
        p.SDL_RenderSetLogicalSize(p.renderer,width.value,height.value)


def title_menu(art, preferences, project, confirm_exit):
    from .settings_menu import ChoiceMenu, SettingsMenu, close_requested
    settings = None
    exit_menu = ChoiceMenu.exit_prompt(project) if confirm_exit else None
    scene = json.loads((art/'title-flame.json').read_text(encoding='utf-8'))
    background = p.load_image(str(art/scene['background']))
    plate = p.load_image(str(art/'title-button.png'))
    icons = p.load_image(str(art/'icons.png'))
    help_panel = p.load_image(str(art/'puzzle-frame.png'))
    torch = TitleTorch(art, scene)
    for image in (plate, icons, help_panel, background):
        p.SDL_SetTextureBlendMode(image.texture, p.SDL_BLENDMODE_BLEND)
        p.SDL_SetTextureScaleMode(image.texture, p.SDL_ScaleModeLinear)
    fonts = {size: p.load_font(f'C:/Windows/Fonts/{filename}', size) for size,filename in (
        (20,'malgun.ttf'),(27,'malgunbd.ttf'),(40,'batang.ttc'),(58,'batang.ttc'),(46,'malgunbd.ttf'))}
    labels = {}

    def text(value, x, y, size, color=CREAM):
        key = (value, size, color)
        if key not in labels:
            surface = p.TTF_RenderUTF8_Blended(fonts[size].font, value.encode('utf-8'), p.SDL_Color(*color, 255))
            assert surface, p.SDL_GetError()
            try:
                texture = p.SDL_CreateTextureFromSurface(p.renderer, surface)
                assert texture, p.SDL_GetError()
                labels[key] = p.Image(texture)
            finally:
                p.SDL_FreeSurface(surface)
        label = labels[key]
        p.SDL_RenderCopy(p.renderer, label.texture, None, p.SDL_Rect(x, y, label.w, label.h))

    def draw_button(rect, icon, label, focused):
        x, y, w, h = rect.x, rect.y, rect.w, rect.h
        shade = 255 if focused else 160
        p.SDL_SetTextureColorMod(plate.texture,shade,shade,shade)
        p.SDL_RenderCopy(p.renderer,plate.texture,None,rect)
        if icon == 'settings':
            for offset, stop in ((-8,6),(0,18),(8,10)):
                p.SDL_SetRenderDrawColor(p.renderer,*GOLD,255)
                p.SDL_RenderFillRect(p.renderer,p.SDL_Rect(x+23,y+h//2+offset,27,2))
                p.SDL_RenderFillRect(p.renderer,p.SDL_Rect(x+23+stop,y+h//2+offset-3,4,8))
        else:
            p.SDL_RenderCopy(p.renderer,icons.texture,p.SDL_Rect(*theme.ICONS[icon]),p.SDL_Rect(x+22,y+(h-32)//2,32,32))
        if focused:
            p.SDL_SetRenderDrawColor(p.renderer,*GOLD,255)
            p.SDL_RenderFillRect(p.renderer,p.SDL_Rect(x+8,y+13,2,h-26))
        text(label,x+66,y+(h-36)//2,27,CREAM if focused else MUTED)

    buttons = [p.SDL_Rect(86, 332+index*80, 330, 65) for index in range(len(BUTTONS))]
    back = p.SDL_Rect(86, 625, 235, 59)
    selected = 0
    help_open = False
    event = p.SDL_Event()
    discard_startup_input()
    started = perf_counter()
    pacer = FramePacer()

    while True:
        frame_started = perf_counter()
        choice = None
        # 화면 전환을 고른 뒤 같은 입력 묶음은 소비하고, 창 닫기는 끝까지 처리한다.
        while p.SDL_PollEvent(ctypes.byref(event)):
            if event.type == p.SDL_WINDOWEVENT and event.window.event == p.SDL_WINDOWEVENT_FOCUS_GAINED:
                disable_text_input(p)
            if close_requested(event):
                if exit_menu is None:
                    exit_menu = ChoiceMenu.exit_prompt(project)
                    choice = 'opening_confirmation'
                continue
            if choice is not None:
                continue
            if exit_menu is not None or settings is not None:
                point = None
                if event.type == p.SDL_MOUSEMOTION: point = (event.motion.x,event.motion.y)
                if event.type == p.SDL_MOUSEBUTTONDOWN: point = (event.button.x,event.button.y)
                if exit_menu is not None:
                    selected_exit = exit_menu.event(event,point)
                    if selected_exit=='exit':
                        return False
                    if selected_exit=='back':
                        exit_menu = None
                        choice = 'dismissed'
                elif settings.event(event,point):
                    settings = None
                    choice = 'dismissed'
                continue
            if event.type == p.SDL_KEYDOWN and not event.key.repeat:
                key = event.key.keysym.sym
                if key == p.SDLK_ESCAPE:
                    choice = 'back' if help_open else None
                elif key in (p.SDLK_RETURN, p.SDLK_KP_ENTER):
                    choice = 'back' if help_open else selected
                elif not help_open and key in (p.SDLK_UP, p.SDLK_DOWN):
                    selected = (selected + (1 if key == p.SDLK_DOWN else -1)) % len(buttons)
            elif event.type == p.SDL_MOUSEMOTION and not help_open:
                for index, rect in enumerate(buttons):
                    if contains(rect, event.motion.x, event.motion.y):
                        selected = index
                        break
            elif event.type == p.SDL_MOUSEBUTTONDOWN and event.button.button == p.SDL_BUTTON_LEFT:
                if help_open:
                    if contains(back, event.button.x, event.button.y):
                        choice = 'back'
                else:
                    for index, rect in enumerate(buttons):
                        if contains(rect, event.button.x, event.button.y):
                            choice = index
                            break

        if choice == 0:
            return True
        if choice == 3:
            exit_menu = ChoiceMenu.exit_prompt(project)
        if choice == 2:
            settings = SettingsMenu(project,preferences)
        if choice == 1:
            help_open = True
            selected = 1
        elif choice == 'back':
            help_open = False

        p.SDL_SetRenderDrawColor(p.renderer,0,0,0,255)
        p.SDL_RenderClear(p.renderer)
        p.SDL_RenderCopy(p.renderer,background.texture,None,None)
        elapsed = perf_counter() - started
        torch.draw(elapsed)
        p.SDL_SetRenderDrawBlendMode(p.renderer, p.SDL_BLENDMODE_BLEND)
        draw_dust(elapsed)
        if help_open:
            p.SDL_RenderCopy(p.renderer,help_panel.texture,None,p.SDL_Rect(48,42,686,701))
            text('조작법',86,91,46)
            for index, (keys, description) in enumerate(CONTROLS):
                y = 152+index*43
                text(keys, 86, y, 20, GOLD)
                text(description, 254, y, 20)
            text('함정방',86,575,20,GOLD)
            text('W/S 전후 · A/D 좌우 · 마우스 시선 회전',254,575,20)
            text('칼날방 A → B / 돌방 C → D',254,605,20,MUTED)
            draw_button(back,'exit','뒤로',True)
            text('Enter / Esc',344,644,20,MUTED)
        else:
            text('초보자를 위한',86,152,40,GOLD)
            text('미로 탈출 안내서',84,207,58)
            for index, ((icon,label),rect) in enumerate(zip(BUTTONS,buttons)):
                draw_button(rect,icon,label,selected==index)
            text('↑ ↓ 이동    Enter 선택',86,670,20,MUTED)

        if exit_menu is not None:
            exit_menu.draw()
        elif settings is not None:
            settings.draw()
        p.SDL_RenderPresent(p.renderer)
        pacer.wait(frame_started)
