"""Quarter-view exploration and fixed-front 2D-perspective trap rendering."""
from bisect import bisect_right
from functools import lru_cache
import ctypes
from itertools import accumulate
import json
import math
from pathlib import Path
import pico2d.pico2d as p
from .maze_model import BASE_SIGHT_RADIUS, TORCH_SIGHT_RADIUS, COLS, ROWS, PHASES, TRAP_LENGTH
from .maze_model import PHASE_SECONDS, SHIFT_SECONDS, SHIFT_SWAP_AT
from .maze_model import ATTACK_FORWARD, DEFAULT_ATTACK_HIT_MS, HALF_TILE_W, HALF_TILE_H, project
from .trap_view import Corridor, VERTEX
from .mouse_maze import BOARD, MAZE, WAYPOINTS, GOAL_CELL, cell_center, cell_rect
from .path_connection import DIRECTIONS as CONNECTION_DIRECTIONS, RUNES
from .puzzle_layout import ROOM_ORIGIN, ROOM_SCALE, room_point, connection_cell, on_loose_floor
from .world_path_room import FIXED_FLOOR, LOOSE_POSITIONS, ENTER_SECONDS
from .ui_layout import LOGICAL_WIDTH,LOGICAL_HEIGHT,fit_viewport
from .presentation import Presentation
from . import ui_theme as ui

LW, LH, SCALE = LOGICAL_WIDTH, LOGICAL_HEIGHT, 2
MAP_RECT = (0, 0, LW, LH)
PHASE_HUD_RECT = (294, 2, 52, 52)
CENTER_COMPASS = (LW-ui.SAFE-16, 27)
PHASE_BANDS = (((145,119,76),(188,158,100)),
               ((64,78,97),(89,108,132)),
               ((119,69,57),(160,95,76)))
PHASE_FRAME = (27, 29, 31)
PHASE_EDGE = (104, 94, 76)
PHASE_SAMPLE = 8
PATH_INTRO_CONFIRM_RECT = (240, 229, 160, 30)
VITALS_HUD_RECT = (6, 348, 147, 44)
ACTION_HUD_Y = 351
MAP_CONTROL_RECT = (LW-ui.SAFE-100, ACTION_HUD_Y, 100, 22)
PUZZLE_OFFSET_X = 60
BOULDER_SIGN_SCALE = .125
BOULDER_SIGN_HEIGHT = 20
CHOICE_CARD_RECTS = ((40,108,272,174),(328,108,272,174))
CHOICE_CONFIRM_RECT = (220,292,200,28)
RESULT_RESTART_RECT = (200,268,240,36)
WALL_NEIGHBORS = ((0, -1, 1), (1, 0, 2), (0, 1, 4), (-1, 0, 8))
MEMORY_LIGHT = .32
LIGHT_FADE_SECONDS = .20
TORCH_MOUNT_HEIGHT = 24
PLAYER_ATLAS_DIR = Path('sprite/quarter/player_explorer_attack_v2')
PLAYER_ACTIONS_DIR = PLAYER_ATLAS_DIR.parent/'player_explorer_actions_v1'


class View:
    def __init__(self, root, *, course_entrances=False, presentation=None):
        self.root = Path(root)
        self.presentation = Presentation(root) if presentation is None else presentation
        self.course_entrances = course_entrances
        self.images, self.effects = {}, {}
        self.text_cache={}
        self.atlases = {}
        self.small = p.load_font(str(self.root/'sprite/fonts/SUIT/SUIT-Regular.ttf'), 10)
        self.font = p.load_font(str(self.root/'sprite/fonts/SUIT/SUIT-Regular.ttf'), 12)
        self.hud_font = p.load_font(str(self.root/'sprite/fonts/SUIT/SUIT-Regular.ttf'), 13)
        self.title = p.load_font(str(self.root/'sprite/fonts/NotoSerifKR/NotoSerifKR.ttf'), 17)
        self.big = p.load_font(str(self.root/'sprite/fonts/NotoSerifKR/NotoSerifKR.ttf'), 46)
        self.interact_font = p.load_font(str(self.root/'sprite/fonts/Pretendard/Pretendard-SemiBold.otf'), 36)
        self.passage_font = p.load_font(str(self.root/'sprite/fonts/NotoSerifKR/NotoSerifKR.ttf'), 48)
        player = PLAYER_ATLAS_DIR
        self.player_catalog = json.loads((self.root/player/'explorer.json').read_text(encoding='utf-8'))
        directions = self.player_catalog['world_direction_to_screen']
        self.facing = tuple(directions[name] for name in ('down', 'left', 'right', 'up'))
        self.images['player'] = self.load(player/self.player_catalog['image'], pixel=True)
        if layer_image := self.player_catalog.get('moving_attack_image'):
            self.images['moving-attack'] = self.load(player/layer_image, pixel=True)
        self.attack_leg_clips = self.player_catalog['clips'].copy()
        player_settings = json.loads((self.root/'config/explorer.json').read_text(encoding='utf-8'))
        self.load_original_explorer(player_settings)
        self.load_player_actions()
        self.load_single_slashes(player_settings['slash'])
        for name, folder in (('terrain', 'terrain_v1'), ('props', 'props_v1'),
                             ('guardian', 'guardian_motion_v1'), ('shortcuts', 'shortcuts_v1')):
            directory = Path('sprite/quarter')/folder
            data = json.loads((self.root/directory/'catalog.json').read_text(encoding='utf-8'))
            self.images[name] = self.load(directory/data['image'], pixel=True)
            self.atlases[name] = data['frames']
            if name == 'guardian':
                self.guardian_clips = data['clips']
        if course_entrances:
            directory = Path('sprite/quarter/course_entrances_v1')
            data = json.loads((self.root/directory/'catalog.json').read_text(encoding='utf-8'))
            self.images['course-entrances'] = self.load(directory/data['image'], pixel=True)
            self.atlases['course-entrances'] = data['frames']
        torch = Path('sprite/topdown/effects/torch')
        self.effects['torch'] = json.loads((self.root/torch.with_suffix('.json')).read_text())
        self.images['torch'] = self.load(torch.with_suffix('.png'), pixel=True)
        dagger_dir = Path('sprite/quarter/effects')
        self.dagger_fx = json.loads((self.root/dagger_dir/'dagger-slash.json').read_text(encoding='utf-8'))
        self.dagger_frame_starts_ms = tuple(self.dagger_fx['frame_starts_ms'])
        self.dagger_end_ms = self.dagger_fx['start_ms']+self.dagger_fx['duration_ms']
        self.images['dagger-slash'] = self.load(dagger_dir/self.dagger_fx['image'], pixel=True)
        for name, filename in (('ui-puzzle', 'puzzle-frame.png'), ('ui-map', 'map-frame.png'),
                               ('ui-surface', 'slate-surface.png'), ('ui-icons', 'icons.png')):
            self.images[name] = self.load(ui.ART_DIR/filename)
        for name,filename in (('phase-dial','phase-dial.png'),('phase-hand','phase-hand.png'),('interact-f-key','interact-f-key.png'),('maze-frame','mouse-maze-frame.png'),
                              ('maze-stone','mouse-maze-stone.png'),('rune-inlays','rune-inlays.png')):
            self.images[name] = self.load(ui.ART_DIR/filename)
        self.images['boulder-warning-wall'] = self.load('sprite/quarter/props_v1/boulder-warning-wall-east.png')
        self.logical = self.target(LW, LH)
        self.display = self.target(LW*SCALE, LH*SCALE)
        self.display_ready = False
        # Only the dial is supersampled; world/HUD texture filtering is unchanged.
        self.phase_face = self.target(52*PHASE_SAMPLE, 52*PHASE_SAMPLE)
        p.SDL_SetTextureScaleMode(self.phase_face, p.SDL_ScaleModeLinear)
        self.phase_rect = None
        self.center_bearing = None
        self.compass_held = False
        self.tool_action = None
        self.tool_started_at = 0.
        self.map_visible = False
        self.interaction_prompt = self.interaction_prompt_rect = None
        self.arrival_notice = None
        self.arrival_opacity = 1.
        self.native_trap = False
        self.phase_light = 1.
        self.corridor = Corridor(self)
        # Share opaque stone textures and prepare the room before the game loop.
        # Entering C no longer decodes six large PNGs in a visible frame.
        from .six_lane_view import SixLaneView
        self.boulder_scene = SixLaneView(p, LW*SCALE, LH*SCALE, top=30*SCALE,
            images={name:self.images['raw_'+name] for name in ('wall','floor','ceiling')},
            exit_art=self.course_exit_art('boulder'))
        self.connection_pointer = None
        self.choice_focus, self.choice_hover = 0, None
        self.map_hover = False
        self.origin, self.world_scale = (0, 0), 1
        self.camera, self.camera_game = None, None
        self.light_game, self.light_time, self.torch_light = None, 0., 0.
        self.discovery, self.exposure = {}, {}
        self.light_revision = -1
        self.last_mode, self.mode_changed = None, -10
        self.last_trap_kind = None
        self.mode_game = None
        self.mode_fade_strength = 1.

    def load_original_explorer(self, settings):
        folder = Path(settings['base_atlas'])
        original = json.loads((self.root/folder/'explorer.json').read_text(encoding='utf-8'))
        if any(original[key] != self.player_catalog[key] for key in ('pivot', 'frame_size')):
            raise ValueError('Incompatible explorer atlas')
        self.images['explorer-original'] = self.load(folder/original['image'], pixel=True)
        for name, source in original['clips'].items():
            state, facing = name.split('-')
            if state == 'attack':
                continue
            clip = self.player_catalog['clips'][name]
            clip.update(frames=source['frames'], body_texture='explorer-original')
            if state in settings['gait']:
                gait = settings['gait'][state]
                first, second = gait['contact_frames'][facing]
                count = len(clip['frames'])
                if not (0 <= first < second < count and second-first == count//2
                        and gait['cycle_distance_px'] > 0):
                    raise ValueError(f'Invalid foot contacts for {name}')
                clip.update(cycle_distance_px=gait['cycle_distance_px'],
                            phase_offset_frames=first,
                            step_events=[{'frame':first}, {'frame':second}],
                            idle_entry_frames=[(first+count//4)%count, (second+count//4)%count])

    def load_player_actions(self):
        path = self.root/PLAYER_ACTIONS_DIR/'catalog.json'
        if not path.is_file():
            return
        data = json.loads(path.read_text(encoding='utf-8'))
        self.load_player_action_pack(PLAYER_ACTIONS_DIR, data)
        for pack in data.get('packs', ()):
            self.load_player_action_pack(PLAYER_ACTIONS_DIR/pack)

    def load_single_slashes(self, take):
        # Retain the original standing, moving and torch art. Only the playback changes.
        clips = self.player_catalog['clips']
        for facing in ATTACK_FORWARD:
            key = 'attack-'+facing
            source = clips[key]
            frames, durations = take['source_frames'], take['durations_ms']
            if not frames or len(frames) != len(durations) or any(ms <= 0 for ms in durations):
                raise ValueError(f'Invalid single slash timing for {facing}')
            clip = source.copy()
            for field in ('frames', 'upper_layer_rects', 'torch_mounts', 'visual_root_offsets'):
                if field in source:
                    clip[field] = [source[field][i] for i in frames]
            clip.update(durations_ms=durations, frame_ends_ms=tuple(accumulate(durations)),
                        source_frames=frames, events=[{'name':'hit','at_ms':0,'frame':0}])
            clips[key] = clip

    def load_player_action_pack(self, directory, data=None):
        if data is None:
            data = json.loads((self.root/directory/'catalog.json').read_text(encoding='utf-8'))
        if any(data[key] != self.player_catalog[key] for key in ('pivot','frame_size')):
            raise ValueError(f'{directory}/catalog.json has incompatible player geometry')
        image_keys = {}

        def load_texture(image):
            if image not in image_keys:
                texture = f'player-action-{image}'
                self.images[texture] = self.load(directory/image, pixel=True)
                image_keys[image] = texture
            return image_keys[image]

        for name,clip in data['clips'].items():
            clip['body_texture'] = load_texture(clip.get('image') or data['image'])
            if 'upper_layer_image' in clip:
                clip['upper_layer_texture'] = load_texture(clip['upper_layer_image'])
            if 'durations_ms' in clip:
                clip['frame_ends_ms'] = tuple(accumulate(clip['durations_ms']))
            self.player_catalog['clips'][name] = clip

    def load(self, path, pixel=False):
        image = p.load_image(str(self.root/path))
        p.SDL_SetTextureScaleMode(image.texture, p.SDL_ScaleModeNearest if pixel else p.SDL_ScaleModeLinear)
        p.SDL_SetTextureBlendMode(image.texture, p.SDL_BLENDMODE_BLEND)
        return image

    def atlas(self, x, y, name, frame, tint=(255, 255, 255), opacity=1., *, scale=None):
        item = self.atlases[name][frame]
        sx, sy, w, h = item['rect']
        px, py = item['pivot']
        scale = self.world_scale if scale is None else scale
        self.image(name, (x-px*scale, y-py*scale, w*scale, h*scale),
                   (sx, sy, w, h), tint, alpha=round(255*opacity))

    @staticmethod
    def target(w, h):
        texture = p.SDL_CreateTexture(p.renderer, p.SDL_PIXELFORMAT_RGBA8888, p.SDL_TEXTUREACCESS_TARGET, w, h)
        assert texture, p.SDL_GetError()
        p.SDL_SetTextureScaleMode(texture, p.SDL_ScaleModeNearest)
        p.SDL_SetTextureBlendMode(texture, p.SDL_BLENDMODE_BLEND)
        return texture

    @staticmethod
    def rectangle(x, y, w, h, color):
        p.SDL_SetRenderDrawBlendMode(p.renderer, p.SDL_BLENDMODE_BLEND)
        p.SDL_SetRenderDrawColor(p.renderer, *color[:3], color[3] if len(color)>3 else 255)
        p.SDL_RenderFillRect(p.renderer, p.SDL_Rect(round(x), round(y), round(w), round(h)))

    @staticmethod
    def line(x1, y1, x2, y2, color):
        p.SDL_SetRenderDrawColor(p.renderer, *color, 255)
        p.SDL_RenderDrawLine(p.renderer, round(x1), round(y1), round(x2), round(y2))

    @staticmethod
    def clear(color=(9, 13, 17, 255)):
        p.SDL_SetRenderDrawColor(p.renderer, *color)
        p.SDL_SetRenderDrawBlendMode(p.renderer, p.SDL_BLENDMODE_NONE)
        p.SDL_RenderClear(p.renderer)

    def image(self, name, rect, source=None, tint=(255, 255, 255), angle=0, flip=False, alpha=255):
        if not alpha:
            return
        image = self.images[name]
        p.SDL_SetTextureColorMod(image.texture, *tint)
        if alpha != 255:
            p.SDL_SetTextureAlphaMod(image.texture, alpha)
        dst = p.SDL_Rect(*(round(v) for v in rect))
        src = p.SDL_Rect(*source) if source else None
        if angle or flip:
            p.SDL_RenderCopyEx(p.renderer, image.texture, src, dst, angle, None, p.SDL_FLIP_HORIZONTAL if flip else p.SDL_FLIP_NONE)
        else:
            p.SDL_RenderCopy(p.renderer, image.texture, src, dst)
        if alpha != 255:
            p.SDL_SetTextureAlphaMod(image.texture, 255)

    def text_image(self, text, color, size):
        key=(text,color,size)
        image=self.text_cache.get(key)
        if image is None:
            surface=p.TTF_RenderUTF8_Blended(getattr(self,size).font,text.encode('utf-8'),p.SDL_Color(*color,255))
            assert surface
            try:
                texture=p.SDL_CreateTextureFromSurface(p.renderer,surface)
                assert texture
                image=p.Image(texture)
            finally:
                p.SDL_FreeSurface(surface)
            self.text_cache[key]=image
            if len(self.text_cache)>512:
                self.text_cache.pop(next(iter(self.text_cache)))
        return image

    def text(self, text, x, y, color=ui.TEXT, size='small', center=False, right=False, native_scale=None, native_opacity=1.):
        image = self.text_image(text,color,size)
        if native_scale is not None:
            w,h = image.w*native_scale,image.h*native_scale
            x = x-w/2 if center else x-w if right else x
            p.SDL_SetTextureScaleMode(image.texture,p.SDL_ScaleModeLinear)
            try:
                # Only this native prompt gets a one-pixel shadow, without a box.
                p.SDL_SetTextureColorMod(image.texture,0,0,0)
                p.SDL_SetTextureAlphaMod(image.texture,round(180*native_opacity))
                d = 2*native_scale
                assert p.SDL_RenderCopyF(p.renderer,image.texture,None,p.SDL_FRect(x+d,y-h/2+d,w,h))==0
                level = round(255*self.phase_light)
                p.SDL_SetTextureColorMod(image.texture,level,level,level)
                p.SDL_SetTextureAlphaMod(image.texture,round(255*native_opacity))
                assert p.SDL_RenderCopyF(p.renderer,image.texture,None,p.SDL_FRect(x,y-h/2,w,h))==0
            finally:
                p.SDL_SetTextureColorMod(image.texture,255,255,255)
                p.SDL_SetTextureAlphaMod(image.texture,255)
            return
        image.draw(x if center else x-image.w/2 if right else x+image.w/2,LH-y)

    def attack_frame_index(self, game):
        clip = self.player_catalog['clips'].get(game.attack_clip)
        if clip is not None:
            for index, end_ms in enumerate(accumulate(clip['durations_ms'])):
                if game.attack_time < end_ms/1000:
                    return index
        return None

    def player_frame(self, game):
        clip, index = self.player_pose(game)
        return clip['frames'][index]['rect']

    def player_pose(self, game):
        clips = self.player_catalog['clips']
        if self.tool_action == 'map' and (pose := self.tool_pose(game,'map')):
            return pose
        attack_index = self.attack_frame_index(game)
        if attack_index is not None:
            return clips[game.attack_clip], attack_index
        if game.player_hurt_at is not None:
            elapsed_ms = (game.time-game.player_hurt_at)*1000
            hurt = clips.get(game.locomotion_clip_name('hurt'))
            if hurt:
                index = bisect_right(tuple(accumulate(hurt['durations_ms'])),elapsed_ms)
                if index < len(hurt['frames']):
                    return hurt,index
        if self.tool_action == 'compass' and (pose := self.tool_pose(game,'compass')):
            return pose
        state = {'walk': 'walk', 'sprint': 'run'}.get(game.player.state, 'idle')
        return self.locomotion_pose(game, state)

    def tool_pose(self, game, action):
        clips = self.player_catalog['clips']
        if (clip := clips.get(game.locomotion_clip_name(action))) is None:
            return None
        elapsed_ms = (game.ui_time-self.tool_started_at)*1000
        index = min(len(clip['frames'])-1,bisect_right(clip['frame_ends_ms'],elapsed_ms))
        return clip,index

    def locomotion_pose(self, game, state):
        name = game.locomotion_clip_name(state)
        clip = self.player_catalog['clips'][name]
        if state == 'idle':
            return clip, clip.get('still_frame', 0)

        # 거리 위상과 클립별 접지 오프셋으로 보행 프레임을 선택한다.
        offset = clip.get('phase_offset_frames', int(name == 'walk-nw'))
        count = len(clip['frames'])
        index = int(game.player.gait_phase*count+1e-9)
        return clip, (index+offset) % count

    def dagger_frame(self, game, x, y, body, attack_index):
        if body.get('slash_in_frames'):
            return None
        # 각 타격에서 같은 검격 효과를 재생하고, 효과의 타격 포즈를 이벤트에 맞춘다.
        time = game.attack_time
        for hit_ms in game.attack_hits_ms:
            offset_ms = hit_ms-DEFAULT_ATTACK_HIT_MS
            start = (self.dagger_frame_starts_ms[0]+offset_ms)/1000
            end = (self.dagger_end_ms+offset_ms)/1000
            if start <= time < end:
                break
        else:
            return None
        clip = self.dagger_fx['clips'][body['direction']]
        index = bisect_right(self.dagger_frame_starts_ms, time, key=lambda ms: (ms+offset_ms)/1000)-1
        rect = clip['frames'][index]['rect']
        scale = self.world_scale
        # Follow the dagger pose currently shown in the body atlas, including the recovery.
        source_index = body['source_frames'][attack_index] if 'source_frames' in body else attack_index
        tip_x, tip_y = clip['tip_px'][source_index]
        px, py = self.player_catalog['pivot']
        anchor_x, anchor_y = clip['anchor_px'][index]
        dst = (x+(tip_x-px-anchor_x)*scale, y+(tip_y-py-anchor_y)*scale,
               rect[2]*scale, rect[3]*scale)
        return clip['draw_layer'], dst, rect

    def player(self, x, y, game):
        scale = self.world_scale
        clip, index = self.player_pose(game)
        frame = clip['frames'][index]['rect']
        px, py = self.player_catalog['pivot']
        left, top = x-px*scale, y-py*scale
        mounts = clip.get('torch_mounts') if game.player.torch else None
        mount_index = index
        if game.player.torch and not mounts and clip.get('state') == 'hurt':
            idle, mount_index = self.locomotion_pose(game,'idle')
            mounts = idle.get('torch_mounts')
        torch = None
        if mounts:
            ax, ay = mounts[mount_index]
            torch = (left+ax*scale, top+ay*scale, game.time, .22*scale)
        torch_in_front = clip.get('direction') in ('n', 'ne', 'e', 'nw')

        attacking = clip is self.player_catalog['clips'].get(game.attack_clip)
        dagger = self.dagger_frame(game, x, y, clip, index) if attacking else None
        if dagger and dagger[0] == 'back':
            self.image('dagger-slash', dagger[1], dagger[2])
        if torch and not torch_in_front:
            self.effect('torch', *torch)
        destination = (left, top, frame[2]*scale, frame[3]*scale)
        self.player_body(game, clip, index, destination)
        if torch and torch_in_front:
            self.effect('torch', *torch)
        if dagger and dagger[0] == 'front':
            self.image('dagger-slash', dagger[1], dagger[2])

    def player_body(self, game, clip, index, destination, alpha=255):
        blend = {'alpha': alpha} if alpha != 255 else {}
        movement = {'walk': 'walk', 'sprint': 'run'}.get(game.player.state)
        if movement and 'upper_layer_rects' in clip:
            layer_texture = clip.get('upper_layer_texture', 'moving-attack')
            legs = self.moving_attack_legs(game, movement, clip)
            self.image(layer_texture, destination, legs, **blend)
            self.image(layer_texture, destination, clip['upper_layer_rects'][index], **blend)
        else:
            self.image(clip.get('body_texture', 'player'), destination, clip['frames'][index]['rect'], **blend)

    def player_silhouette(self, x, y, game):
        clip, index = self.player_pose(game)
        _, _, width, height = clip['frames'][index]['rect']
        px, py = self.player_catalog['pivot']
        occlusion = self.presentation.data['occlusion']
        alpha = occlusion['book_player_alpha'] if self.tool_action == 'map' else occlusion['player_alpha']
        self.player_body(game, clip, index, (x-px, y-py, width, height),
                         alpha=alpha)

    def moving_attack_legs(self, game, state, attack):
        # Keep the view of the legs aligned to the locked upper body. Backward
        # movement plays the same distance-based stride in reverse.
        facing = attack['direction']
        name = state+'-'+facing
        if 'movement_legs' in attack:
            clip = attack['movement_legs'][state]
        else:
            # The legacy sheet has diagonal run legs and cardinal walk legs.
            if name not in self.attack_leg_clips:
                name = 'walk-'+facing
            clip = self.attack_leg_clips[name]
        frames = clip['leg_layer_rects']
        ax, ay = ATTACK_FORWARD[facing]
        mx, my = ATTACK_FORWARD.get(game.player.screen_facing, (ax, ay))
        # Use the same frame boundary in either playback direction.
        tick = int(game.player.gait_phase*len(frames)+1e-9)
        # Undo the screen's 2:1 ground projection before testing direction.
        if ax*mx/HALF_TILE_W**2 + ay*my/HALF_TILE_H**2 < 0:
            tick = -tick
        index = tick + clip.get('phase_offset_frames', int(name == 'walk-nw'))
        return frames[index % len(frames)]

    def guardian_pose(self, game):
        facing = self.facing[game.guard_direction]
        if game.guard_state == 'attack':
            clip = self.guardian_clips['attack_'+facing]
            elapsed = max(0., game.time-game.guard_attack_started)*1000
        elif game.guard_moving:
            clip = self.guardian_clips['walk_'+facing]
            elapsed = game.guard_stride/clip['cycle_distance_tiles']*clip['total_duration_ms']
            elapsed %= clip['total_duration_ms']
        else:
            return 'idle_'+facing
        index = bisect_right(tuple(accumulate(clip['durations_ms'])), round(elapsed, 8))
        return clip['frames'][min(index,len(clip['frames'])-1)]

    def guardian(self, x, y, game, tint, *, silhouette=False):
        frame = self.guardian_pose(game)
        alpha = self.presentation.data['occlusion']['guardian_alpha'] if silhouette else 255
        self.atlas(x, y, 'guardian', frame, tint, opacity=alpha/255)
        item = self.atlases['guardian'][frame]
        px,py = item['pivot']
        for part in item.get('overhangs', ()):
            ox,oy = part['offset']
            sx,sy,w,h = part['rect']
            scale = self.world_scale
            self.image('guardian',(x+(ox-px)*scale,y+(oy-py)*scale,w*scale,h*scale),
                       (sx,sy,w,h),tint,alpha=alpha)

    def guardian_status(self, x, y, game):
        if game.guard_attack_at is not None:
            self.text('!', x-3, y-68*self.world_scale, (255,204,112), size='font')
        if game.time < game.guard_alert_until:
            scale = self.world_scale
            self.rectangle(x-12*scale, y-56*scale, 24*scale, 2*scale, (36,29,26))
            self.rectangle(x-12*scale, y-56*scale, 8*game.guard_hp*scale, 2*scale, (155,75,59))

    def prop(self, x, y, frame, tint, game):
        scale = self.world_scale
        if frame.startswith('torch_wall_'):
            y -= TORCH_MOUNT_HEIGHT*scale
        self.atlas(x, y, 'props', frame, tint)
        wick = self.atlases['props'][frame].get('wick_anchor')
        if wick is not None and not game.player.torch:
            px, py = self.atlases['props'][frame]['pivot']
            flame_scale = self.presentation.data['wall_brazier']['flame_scale']
            self.effect('torch', x+(wick[0]-px)*scale, y+(wick[1]-py)*scale, game.time, flame_scale*scale)

    def world(self, x, y):
        sx, sy = project(x, y)
        return self.origin[0]+sx*self.world_scale, self.origin[1]+sy*self.world_scale

    def position_camera(self, game):
        left, top, width, height = MAP_RECT
        center_x, center_y = left+width/2, top+height/2
        if game.reveal_all:
            self.world_scale = .25
            mid_x, mid_y = project(COLS/2, ROWS/2)
            # Center the full ground bounds with room for the walls above them.
            self.origin = (round(center_x-mid_x*.25), round(center_y-(mid_y-32)*.25))
            return
        self.world_scale = 1
        px, py = project(game.player.x, game.player.y)
        if self.camera_game is not game or self.last_mode in ('trap','path_room'):
            self.camera_game = game
            self.camera = (center_x-px, center_y-py)
        cx, cy = self.camera
        self.camera = (min(center_x+84-px, max(center_x-84-px, cx)),
                       min(center_y+56-py, max(center_y-56-py, cy)))
        self.origin = tuple(round(coordinate) for coordinate in self.camera)

    def badge(self, label, x, y, color):
        self.rectangle(x-5,y-6,11,12,(17,22,23,230))
        self.rectangle(x-5,y-6,11,1,color)
        self.text(label,x-3,y,color)

    @staticmethod
    def shortcut_mount(game, cell):
        # Prefer a rear wall so the opening faces the camera.
        for dx,dy,facing in ((0,-1,'south'),(-1,0,'east')):
            if game.solid(cell[0]+dx,cell[1]+dy):
                return cell[0]+.5+dx*.48,cell[1]+.5+dy*.48,facing
        for dx,dy,facing in ((1,0,'west'),(0,1,'north')):
            if game.solid(cell[0]+dx,cell[1]+dy):
                return cell[0]+.5,cell[1]+.5,facing
        return cell[0]+.5,cell[1]+.5,'south'

    def course_exit_art(self, kind):
        if self.course_entrances:
            return (self.images['course-entrances'],
                    self.atlases['course-entrances'][kind+'_front_open'])

    def entrance_frame(self, kind, opened, facing):
        state = 'open' if opened else 'closed'
        if self.course_entrances:
            facing = self.presentation.data['doors']['course_facing'].get(facing,facing)
            return 'course-entrances', f'{kind}_{state}_{facing}'
        return 'shortcuts', f'puzzle_{state}_{facing}'

    def gate(self, x, y, kind, opened, facing, tint):
        settings = self.presentation.data['doors']
        scale = self.world_scale*settings['gate_scale']
        atlas, name = self.entrance_frame(kind,opened,facing)
        if not (self.course_entrances and opened):
            self.atlas(x,y,atlas,name,tint,scale=scale)
            return
        left,right,top_l,top_r,bottom_l,bottom_r = settings['maze_aperture' if kind == 'maze' else 'route_aperture']
        if facing in ('east','west'):
            top_l,top_r,bottom_l,bottom_r = top_r,top_l,bottom_r,bottom_l
        frame = self.atlases[atlas][name]
        sx,sy,width,height = frame['rect']
        px,py = frame['pivot']
        strips = (((0,0),(left,0),(left,height),(0,height)),
                  ((right,0),(width,0),(width,height),(right,height)),
                  ((left,0),(right,0),(right,top_r),(left,top_l)),
                  ((left,bottom_l),(right,bottom_r),(right,height),(left,height)))
        image = self.images[atlas]
        vertices = bytearray()
        for strip in strips:
            for index in (0,1,2,0,2,3):
                u,v = strip[index]
                vertices.extend(VERTEX.pack(x+(u-px)*scale,y+(v-py)*scale,*tint,255,
                                            (sx+u)/image.w,(sy+v)/image.h))
        buffer = ctypes.create_string_buffer(bytes(vertices))
        assert p.SDL_RenderGeometry(p.renderer,image.texture,ctypes.cast(buffer,ctypes.POINTER(p.SDL_Vertex)),24,None,0) == 0

    def shortcut(self, x, y, facing, arrival, tint, kind='blade'):
        if self.course_entrances:
            atlas, frame = self.entrance_frame(kind, True, facing)
        else:
            atlas, frame = 'shortcuts', ('trap_arrival_' if arrival else 'trap_entry_')+facing
        self.atlas(x, y, atlas, frame, tint)

    def path_door(self, x, y, facing, opened, tint):
        self.atlas(x,y,*self.entrance_frame('slab',opened,facing),tint)

    def room_portal(self, x, y, atlas, frame, tint):
        scale = self.world_scale*self.presentation.data['doors']['slab_portal_scale']
        self.atlas(x,y,atlas,frame,tint,scale=scale)

    @staticmethod
    def boulder_sign_mount(game):
        if game.boulder_entry is None:
            return None
        x,y = game.boulder_entry
        wall = x-1,y+1
        if not game.solid(*wall) or game.solid(x,y+1):
            return None
        return x+.02,y+1.5,wall

    def boulder_sign(self, x, y, tint, brightness):
        scale = BOULDER_SIGN_SCALE*self.world_scale
        # 동향 면 투영이 들어간 원본을 균일 축소하고 리벳을 벽 높이에 고정한다.
        self.image('boulder-warning-wall',
                   (x-95*scale,y-BOULDER_SIGN_HEIGHT*self.world_scale-171*scale,192*scale,240*scale),
                   tint=tuple(round(channel*brightness) for channel in tint))

    def update_lighting(self, game):
        if game is not self.light_game or self.light_revision != game.layout_revision:
            self.light_game = game
            self.light_revision = game.layout_revision
            self.light_time = game.ui_time
            self.torch_light = float(game.player.torch)
            # 다른 시간대 캐시로 새 벽 너머나 미방문 칸이 드러나지 않게 초기화한다.
            self.discovery = dict.fromkeys(game.observed, 1.)
            self.exposure = dict.fromkeys(game.visible, 1.)
        step = min(1., max(0., game.ui_time-self.light_time)/LIGHT_FADE_SECONDS)
        self.light_time = game.ui_time
        self.torch_light = min(1., self.torch_light+step) if game.player.torch else max(0., self.torch_light-step)
        for cell in game.observed:
            self.discovery[cell] = min(1., self.discovery.get(cell, 0.)+step)
            exposure = self.exposure.get(cell, 0.)
            self.exposure[cell] = min(1., exposure+step) if cell in game.visible else max(0., exposure-step)

    def terrain_light(self, game, x, y):
        reach = BASE_SIGHT_RADIUS+(TORCH_SIGHT_RADIUS-BASE_SIGHT_RADIUS)*self.torch_light
        distance = math.hypot(x+.5-game.player.x, y+.5-game.player.y)
        # Smoothstep across the outer 60% of the radius, with a full-light center.
        edge = max(0., min(1., (reach-distance)/(.6*reach)))
        radial = edge*edge*(3.-2.*edge)
        light = radial*self.exposure.get((x, y), 0.)
        brightness = self.discovery.get((x, y), 0.)*(MEMORY_LIGHT+(1.-MEMORY_LIGHT)*light)
        if game.reveal_all:
            brightness = 1. if (x, y) in game.visible else .8
        phase_tint=((.94,.96,1.),(.70,.79,.94),(.82,.90,.96))[game.phase]
        if self.torch_light:
            phase_tint = tuple(min(1., c+warm*light*self.torch_light) for c, warm in zip(phase_tint, (.30,.13,0.)))
        return tuple(round(255*c) for c in phase_tint), brightness

    def tile_tint(self, game, x, y):
        tint, brightness = self.terrain_light(game, x, y)
        return tuple(round(channel*brightness) for channel in tint)

    def terrain(self, x, y, frame, tint, brightness, opacity=1.):
        if brightness > 0:
            self.atlas(x, y, 'terrain', frame, tint, opacity)
        if brightness < 1:
            # Shade only the sprite's shape. The underlying wall stays opaque.
            self.atlas(x, y, 'terrain', frame, (0, 0, 0), (1.-brightness)*opacity)

    def shifting_wall(self, x, y, frame, tint, brightness, cell, game):
        """바뀌는 벽만 내려앉거나 솟아오르게 한다. 충돌은 모델의 교체 시점을 따른다."""
        opacity = 1.
        if game.state == 'shifting' and cell in game.shift_cells:
            if game.shift_applied:
                opacity = (game.shift_elapsed-SHIFT_SWAP_AT)/(SHIFT_SECONDS-SHIFT_SWAP_AT)
            else:
                opacity = 1.-game.shift_elapsed/SHIFT_SWAP_AT
            opacity = max(0., min(1., opacity))
        # 테스트 연출값: 최대 24 논리 픽셀을 내려서 기존 벽 에셋을 재사용한다.
        self.terrain(x, y+(1.-opacity)*24*self.world_scale, frame, tint, brightness, opacity)

    def wall_mask(self, game, x, y):
        mask = 0
        for dx, dy, bit in WALL_NEIGHBORS:
            nx, ny = x+dx, y+dy
            if 0 <= nx < COLS and 0 <= ny < ROWS and game.grid[ny][nx]:
                # Keep the end cap until the neighboring wall has faded in.
                if game.reveal_all or self.discovery.get((nx, ny)) == 1.:
                    mask |= bit
        return mask

    def effect(self, name, x, y, seconds, scale=1, angle=0):
        data = self.effects[name]
        meta = data['meta']['pixelfx']
        frame_id = int(max(0, seconds)*meta['fps'])
        if meta['loop']:
            frame_id %= meta['frames']
        elif frame_id >= meta['frames']:
            return
        frame = data['frames'][frame_id]['frame']
        ox, oy = meta['pivot']
        self.image(name, (x-ox*scale, y-oy*scale, frame['w']*scale, frame['h']*scale),
                   (frame['x'], frame['y'], frame['w'], frame['h']), angle=angle)

    def quarter(self, game):
        self.clear((0, 0, 0, 255))
        self.position_camera(game)
        if game.state == 'shifting':
            # 테스트 진동: 미로 좌표만 최대 2픽셀 이동하며 HUD·지도는 고정한다.
            pulse = math.sin(math.pi*game.shift_elapsed/SHIFT_SECONDS)
            shake = round(2*pulse*math.sin(game.shift_elapsed*80))
            self.origin = self.origin[0]+shake, self.origin[1]-shake
        self.update_lighting(game)
        left, top, width, height = MAP_RECT
        p.SDL_RenderSetClipRect(p.renderer, p.SDL_Rect(*MAP_RECT))
        scene = []
        player_x, player_y = self.world(game.player.x, game.player.y)
        show_silhouette = False
        occluders = []
        occlusion = self.presentation.data['occlusion']
        wall_width,wall_height = occlusion['wall_footprint_px']
        gate_width,gate_height = occlusion['gate_footprint_px']
        gate_scale = self.presentation.data['doors']['gate_scale']
        gate_cover = gate_width*gate_scale,gate_height*gate_scale
        in_exploration_view = game.state == 'explore' and not game.reveal_all
        drawn_cells = {(x, y) for y in range(ROWS) for x in range(COLS)} if game.reveal_all else game.observed
        sign_mount = self.boulder_sign_mount(game)
        sign_visible = (not self.course_entrances and sign_mount is not None and (game.boulder_entry in game.visible or game.reveal_all)
                        and (game.reveal_all or game.clear_line_to(*sign_mount[:2])))
        if sign_visible:
            # 타일 중심이 가려져도 통로 쪽 동향 면은 보인다. 표지가 공중에 뜨지 않게 벽도 그린다.
            drawn_cells = drawn_cells | {sign_mount[2]}

        def place(draw, x, y, *args, depth=None, remembered=False):
            scene.append(((not remembered, x+y if depth is None else depth),
                          draw, (*self.world(x, y), *args)))

        def door_visible(cell, approaches):
            return game.reveal_all or (cell in game.visible and any(side in game.visible for side in approaches))

        gate = game.puzzle_gate
        gate_cell = gate[0] if gate else None
        show_puzzle_gate = gate is not None and door_visible(gate_cell, gate[1:])
        choice_gates = {}
        for index, option in enumerate(game.route_options):
            path_index = option.path.index(option.gate)
            before, after = option.path[path_index-1], option.path[path_index+1]
            if door_visible(option.gate, (before, after)):
                choice_gates[option.gate] = index, before
        brazier_lit = not game.player.torch and (game.reveal_all or game.torch_cell in game.visible)
        for x, y in drawn_cells:
            sx, sy = self.world(x+.5, y+.5)
            if not (left-32 <= sx <= left+width+32 and top-16 <= sy <= top+height+80):
                continue
            tint, brightness = self.terrain_light(game, x, y)
            if sign_visible and (x,y) == sign_mount[2]:
                tint, brightness = self.terrain_light(game, *game.boulder_entry)
            variant = (x*3+y*5+game.seed) % 4
            self.terrain(sx, sy, f'floor_{variant}', tint, brightness)
            if show_puzzle_gate and (x, y) == gate_cell:
                _, near, _ = gate
                facing = {(0, 1): 'south', (1, 0): 'east', (0, -1): 'north', (-1, 0): 'west'}
                direction = facing[near[0]-x, near[1]-y]
                place(self.gate,x+.5,y+.5,'maze',game.puzzle_open,direction,self.tile_tint(game,x,y))
                occluders.append((sx,sy,*gate_cover))
                continue
            if (x,y) in choice_gates:
                index,before = choice_gates[x,y]
                facing = {(0,1):'south',(1,0):'east',(0,-1):'north',(-1,0):'west'}[before[0]-x,before[1]-y]
                opened = game.shortcut_choice.opened and game.shortcut_choice.selected == index
                place(self.gate,x+.5,y+.5,f'route{index+1}',opened,facing,self.tile_tint(game,x,y))
                occluders.append((sx,sy,*gate_cover))
                continue
            if game.grid[y][x]:
                mask = self.wall_mask(game, x, y)
                if brazier_lit and (x,y) == game.torch_wall:
                    gain = self.presentation.data['wall_brazier']['wall_tint_gain']
                    tint = tuple(min(255,round(channel*factor)) for channel,factor in zip(tint,gain))
                place(self.shifting_wall, x+.5, y+.5, f'wall_{mask}', tint, brightness, (x, y), game,
                      remembered=not (game.reveal_all or (x, y) in game.visible
                                      or (sign_visible and (x, y) == sign_mount[2])))
                # Approximate overlap with the solid part of a foreground tile.
                if (x,y) in game.visible:
                    occluders.append((sx,sy,wall_width,wall_height))

        if sign_visible:
            tint,brightness = self.terrain_light(game, *game.boulder_entry)
            place(self.boulder_sign, *sign_mount[:2], tint, brightness)

        for (x, y), frame in ((game.exit, 'rope_exit'),
                              (game.fountain, 'fountain_empty' if game.fountain_used else 'fountain_full')):
            if (x, y) in game.visible or game.reveal_all:
                place(self.prop, x+.5, y+.5, frame, self.tile_tint(game, x, y), game)

        x, y = game.torch_cell
        if game.torch_wall is not None and ((x, y) in game.visible or game.reveal_all):
            # 에셋 방향은 통로에서 본 벽 위치가 아니라 벽의 노출 면 기준이다.
            side = 'right' if game.torch_wall[0] < x else 'left'
            state = 'empty' if game.player.torch else 'full'
            place(self.prop, *game.torch_wall_contact, f'torch_wall_{side}_{state}',
                  self.tile_tint(game, x, y), game)

        markers = []
        if game.route_options:
            for label,cell in (('U',game.choice_start),('V',game.choice_goal)):
                if cell in game.visible or game.reveal_all:
                    sx,sy = self.world(cell[0]+.5,cell[1]+.5)
                    markers.append((label,sx-12*self.world_scale,sy,(228,196,131)))
            for (x,y),(index,_) in choice_gates.items():
                sx,sy = self.world(x+.5,y+.5)
                color = (148,211,177) if game.shortcut_choice.opened and game.shortcut_choice.selected == index else (215,181,122)
                markers.append((str(index+1),sx+14*self.world_scale,sy,color))
        if show_puzzle_gate:
            color = (127,197,183) if game.puzzle_open else (218,175,107)
            for x, y in gate[1:]:
                if (x, y) in game.visible or game.reveal_all:
                    if self.interaction_hint(game) == ((x,y), 'F 퍼즐'):
                        continue
                    sx, sy = self.world(x+.5, y+.5)
                    markers.append(('P', sx-12*self.world_scale, sy, color))
        for cell, arrival, label in ((game.trap_cell, False, 'A'), (game.trap_exit, True, 'B'),
                                     (game.boulder_entry, False, 'C'), (game.boulder_exit, True, 'D')):
            if cell is None or (cell not in game.visible and not game.reveal_all):
                continue
            x, y, facing = self.shortcut_mount(game, cell)
            place(self.shortcut, x, y, facing, arrival, self.tile_tint(game, *cell),
                  'blade' if label in ('A','B') else 'boulder', depth=sum(cell)+1)
            if arrival and in_exploration_view:
                arch_x, arch_y = self.world(x, y)
                if abs(arch_x-player_x) < 40 and 0 < arch_y-player_y <= 48:
                    show_silhouette = True
            sx, sy = self.world(cell[0]+.5, cell[1]+.5)
            color = (127,197,183) if arrival else (218,175,107)
            markers.append((label, sx+18*self.world_scale, sy, color))
            if arrival and game.landing_cell == cell and game.time < game.landing_until:
                pulse = math.sin(game.time*5)
                radius = (12+3*pulse)*self.world_scale
                self.rectangle(sx-radius, sy+6*self.world_scale, radius*2, 2,
                               (*color, round(100+40*pulse)))

        for cell,arrival in ((game.path_entry,False),(game.path_exit,True)):
            if cell is None or (cell not in game.visible and not game.reveal_all):
                continue
            x,y,facing = self.shortcut_mount(game,cell)
            entering = (game.state == 'path_room' and game.world_path.stage == 'entering'
                        and cell == (game.path_exit if game.world_path.reverse else game.path_entry))
            place(self.path_door,x,y,facing,game.path_completed or entering,self.tile_tint(game,*cell), depth=sum(cell)+1)
            sx,sy = self.world(cell[0]+.5,cell[1]+.5)
            color = (151,210,174) if not arrival or game.path_completed else (173,167,142)
            markers.append(('L',sx+18*self.world_scale,sy,color))
            self.line(sx-10*self.world_scale,sy+6*self.world_scale,sx+10*self.world_scale,sy+6*self.world_scale,color)

        visible_guard = game.guard_hp and (game.reveal_all or (game.guard in game.visible
                        and game.clear_line_to(game.guard_x,game.guard_y)))
        if visible_guard:
            x, y = game.guard
            guard_tint = self.tile_tint(game,x,y)
            guard_x,guard_y = self.world(game.guard_x,game.guard_y)
            place(self.guardian,game.guard_x,game.guard_y,game,guard_tint)
        place(self.player, game.player.x, game.player.y, game)
        # Remembered walls form the dim background of the currently visible scene.
        # A mounted arch uses its floor cell depth so adjacent tiles of its backing
        # wall cannot cover its frame. Visible foreground walls still sort after it.
        for _, draw, params in sorted(scene, key=lambda item: item[0]):
            draw(*params)
        def foreground_covers(x, y):
            return any(abs(sx-x) < width and 0 < sy-y <= height for sx,sy,width,height in occluders)

        if visible_guard:
            if in_exploration_view and foreground_covers(guard_x,guard_y):
                self.guardian(guard_x,guard_y,game,guard_tint,silhouette=True)
            self.guardian_status(guard_x,guard_y,game)
        if in_exploration_view and (show_silhouette or foreground_covers(player_x,player_y)):
            self.player_silhouette(player_x, player_y, game)
        for marker in markers:
            self.badge(*marker)
        p.SDL_RenderSetClipRect(p.renderer, None)

    def trap(self, game):
        if game.trap_kind == 'boulder':
            if self.boulder_scene is None:
                from .six_lane_view import SixLaneView
                self.boulder_scene = SixLaneView(p, LW*SCALE, LH*SCALE, top=30*SCALE,
                                                  exit_art=self.course_exit_art('boulder'))
            self.boulder_scene.draw_scene(game.boulder_room)
        else:
            self.corridor.draw(game)

    def hud_room_header(self, game, title, detail):
        self.hud_phase(game)
        self.hud_chip(title, ui.SAFE, 8, align='left', accent=ui.BRASS)
        if detail:self.hud_chip(detail, LW-ui.SAFE, 8, align='right', color=ui.MUTED)
        self.hud_vitals(game)
        self.hud_chip('⌫  복귀', LW-ui.SAFE, ACTION_HUD_Y, align='right', color=ui.MUTED)
        if game.time-game.trap_entered_at < 3.:
            self.hud_chip('W/S 전후 · A/D 좌우 · Shift 달리기 · 마우스 회전',
                          LW/2, 377, color=ui.MUTED, size='small', height=18)

    def hud_room_notice(self, game):
        if game.phase_warning:
            self.hud_chip('미로 변형 시 입장 전 위치로 복귀', LW/2, 62,
                          color=ui.DANGER, accent=ui.DANGER)
        elif game.time < game.banner_until:
            self.hud_chip(game.banner, LW/2, 62, accent=ui.BRASS)

    def hud_boulder(self, game):
        from .six_lane_trap import LENGTH
        room = game.boulder_room
        self.hud_room_header(game, 'C → D', '')
        if room.exit_nearby() == 'front':
            self.hud_chip('F  정면 출구', LW/2, ACTION_HUD_Y, color=ui.FOCUS, accent=ui.BRASS)
        self.hud_room_progress(room.z/LENGTH)
        self.hud_room_notice(game)

    def hud_trap(self, game):
        flash=max(0,1-(game.time-game.trap_hit_at)/.2)
        if flash:
            self.rectangle(0,0,LW,LH,(145,30,18,round(75*flash)))
        self.hud_room_header(game, 'A → B', '')
        if game.trap_progress > .88:
            self.hud_chip('정면 출구로 이동', LW/2, ACTION_HUD_Y, color=ui.FOCUS)
        self.hud_room_progress(game.trap_progress)
        self.hud_room_notice(game)

    def hud_room_progress(self, progress):
        self.rectangle(ui.SAFE,397,LW-2*ui.SAFE,2,ui.TRACK)
        self.rectangle(ui.SAFE,397,(LW-2*ui.SAFE)*max(0.,min(1.,progress)),2,ui.BRASS)

    def hud_panel(self, rect, accent=None):
        x,y,w,h = rect
        self.rectangle(x,y,w,h,ui.SURFACE)
        self.image('ui-surface',rect,alpha=92)
        self.line(x,y+h-1,x+w-1,y+h-1,ui.RULE)
        if accent is not None:self.rectangle(x,y,2,h,accent)

    def hud_icon(self, name, x, y, size):
        self.image('ui-icons',(x,y,size,size),ui.ICONS[name])

    def hud_chip(self, label, x, y, *, color=ui.TEXT, size='font', align='center', accent=None, height=22, icon=None):
        icon_space = 17 if icon else 0
        width = self.text_image(label,color,size).w+2*ui.GAP+icon_space
        if align == 'center':
            x -= width/2
        elif align == 'right':
            x -= width
        x = max(ui.SAFE,min(LW-ui.SAFE-width,round(x)))
        self.hud_panel((x,y,width,height),accent=accent)
        if icon:
            self.hud_icon(icon,x+ui.GAP,y+(height-13)/2,13)
        self.text(label,x+ui.GAP+icon_space,y+height/2,color,size=size)

    def hud_map_control(self, opened):
        x,y,w,h = MAP_CONTROL_RECT
        color = ui.FOCUS if self.map_hover else ui.MUTED
        self.hud_panel(MAP_CONTROL_RECT, accent=ui.BRASS if self.map_hover else None)
        self.hud_icon('map',x+ui.GAP,y+4,14)
        self.text('M  닫기' if opened else 'M  지도', x+(w+16)/2, y+h/2,
                  color, size='font', center=True)

    def interaction_hint(self, game):
        if game.state != 'explore' or game.map_open:
            return None
        if not game.player.torch and game.close_to(game.torch_cell):
            return game.torch_cell, 'F 횃불 획득'
        if game.close_to(game.trap_cell):
            return game.trap_cell, 'F 칼날방'
        if game.boulder_available():
            return game.boulder_entry, 'F 진입'
        if game.path_available():
            cell = game.path_exit if game.path_completed and game.close_to(game.path_exit) else game.path_entry
            return cell,'F 길의 방'
        if game.close_to(game.fountain):
            return None if game.fountain_used else (game.fountain, 'F 샘물 회복')
        if game.close_to(game.exit):
            return game.exit, 'F 탈출'
        if game.shortcut_available():
            return game.choice_start,'F 숏컷 비교'
        if game.puzzle_available():
            cell = next(cell for cell in game.puzzle_gate[1:] if game.close_to(cell,.75))
            return cell, 'F 퍼즐'
        return None

    def hud_vitals(self, game):
        def label(value, x, y, color=ui.TEXT, right=False):
            self.text(value,x+1,y+1,(7,9,9),right=right)
            self.text(value,x,y,color,right=right)

        for y,name,value,height,color in ((356,'HP',game.player.hp,6,ui.HEALTH),
                                          (370,'ST',game.player.stamina,4,ui.STAMINA)):
            self.hud_icon('health' if name == 'HP' else 'stamina',6,y-5,10)
            label(name,16,y)
            critical = name == 'HP' and value <= 25
            label(f'{int(value):3d}',150,y,ui.DANGER if critical else ui.TEXT,right=True)
            self.rectangle(39,y-height/2-1,86,height+2,(8,11,12))
            self.rectangle(40,y-height/2,84,height,ui.TRACK)
            fill = round(84*max(0.,min(1.,value/100)))
            if fill:
                self.rectangle(40,y-height/2,fill,height,color)

    @staticmethod
    @lru_cache(maxsize=16)
    def ring_data(cx, cy, radius, width, start, sweep, color):
        count = max(1,math.ceil(abs(sweep)*10))
        packed = []
        for i in range(count):
            points = [(cx+math.cos(angle)*r,cy+math.sin(angle)*r)
                      for angle,r in ((start+sweep*i/count,radius-width/2),
                                      (start+sweep*i/count,radius+width/2),
                                      (start+sweep*(i+1)/count,radius+width/2),
                                      (start+sweep*(i+1)/count,radius-width/2))]
            packed.extend(VERTEX.pack(*points[j],*color,255,0.,0.) for j in (0,1,2,0,2,3))
        return b''.join(packed)

    def ring_arc(self, cx, cy, radius, width, start, sweep, color):
        raw = self.ring_data(cx,cy,radius,width,start,sweep,color)
        buf = ctypes.create_string_buffer(raw)
        p.SDL_SetRenderDrawBlendMode(p.renderer,p.SDL_BLENDMODE_BLEND)
        assert p.SDL_RenderGeometry(p.renderer,None,ctypes.cast(buf,ctypes.POINTER(p.SDL_Vertex)),len(raw)//VERTEX.size,None,0)==0

    def hud_phase(self, game):
        self.phase_rect = (6,2,52,52) if game.state == 'puzzle' or self.map_visible else PHASE_HUD_RECT
        previous = p.SDL_GetRenderTarget(p.renderer)
        scale = PHASE_SAMPLE
        center = 26*scale
        try:
            # Repaint this small target each frame: SDL can discard target
            # contents on a window resize even when the current phase is unchanged.
            p.SDL_SetRenderTarget(p.renderer,self.phase_face)
            self.clear((*PHASE_FRAME,0))
            self.ring_arc(center,center,21*scale,8*scale,0,math.tau,PHASE_FRAME)
            self.ring_arc(center,center,24.65*scale,.55*scale,0,math.tau,PHASE_EDGE)
            for index,(base,active) in enumerate(PHASE_BANDS):
                self.ring_arc(center,center,21*scale,5.4*scale,
                              -math.pi/2+index*math.tau/3+.018,
                              math.tau/3-.036,active if index==game.phase else base)
            shifting = game.state == 'shifting'
            color = ui.DANGER if game.phase_warning or shifting else (172,181,193)
            progress = min(1.,game.phase_time/PHASE_SECONDS)
            if shifting:
                progress = 0. if game.shift_applied else 1.
                self.ring_arc(center,center,12*scale,scale,-math.pi/2,
                              math.tau*game.shift_elapsed/SHIFT_SECONDS,color)
            self.phase_pointer = (-math.pi/2+(game.phase+progress)*math.tau/3,game.phase_warning or shifting)
        finally:
            p.SDL_SetRenderTarget(p.renderer,previous)

    def draw_phase(self, viewport):
        if self.phase_rect is None:return
        x,y,w,h = self.phase_rect
        vx,vy,vw,vh = viewport
        rect = p.SDL_Rect(round(vx+x*vw/LW),round(vy+y*vh/LH),
                          round(w*vw/LW),round(h*vh/LH))
        level = round(255*self.phase_light)
        p.SDL_SetTextureColorMod(self.phase_face,level,level,level)
        p.SDL_RenderCopy(p.renderer,self.phase_face,None,rect)
        self.draw_phase_pointer(rect)

    def draw_phase_pointer(self, rect):
        image = self.images['phase-hand']
        angle,warning = self.phase_pointer
        source = p.SDL_Rect(104 if warning else 0,0,104,104)
        destination = p.SDL_FRect(rect.x,rect.y,rect.w,rect.h)
        center = p.SDL_FPoint(rect.w/2,rect.h/2)
        level = round(255*self.phase_light)
        p.SDL_SetTextureColorMod(image.texture,level,level,level)
        assert p.SDL_RenderCopyExF(p.renderer,image.texture,source,destination,
            math.degrees(angle+math.pi/2),center,p.SDL_FLIP_NONE)==0

    def draw_center_compass(self, viewport):
        if self.center_bearing is None:
            return
        vx, vy, vw, vh = viewport
        scale = vw/LW
        cx = vx+CENTER_COMPASS[0]*scale
        cy = vy+CENTER_COMPASS[1]*vh/LH

        def dim(color):
            return tuple(round(channel*self.phase_light) for channel in color)

        rim = dim(ui.BRASS)
        self.ring_arc(cx,cy,7.5*scale,15*scale,0,math.tau,dim(ui.SURFACE))
        self.ring_arc(cx,cy,15*scale,1.05*scale,0,math.tau,rim)
        for dx,dy in ((0,-1),(1,0),(0,1),(-1,0)):
            self.line(cx+12*scale*dx,cy+12*scale*dy,
                      cx+14*scale*dx,cy+14*scale*dy,rim)

        dx, dy = self.center_bearing
        length = math.hypot(dx,dy)
        if length > 1e-6:
            dx,dy = scale*dx/length,scale*dy/length
            tip,tail = (cx+10*dx,cy+10*dy),(cx-8*dx,cy-8*dy)
            left,right = (cx+3*dy,cy-3*dx),(cx-3*dy,cy+3*dx)
            points = (tip,left,right,tail,right,left)
            raw = b''.join(VERTEX.pack(*point,*dim(ui.FOCUS if i < 3 else ui.RULE),255,0.,0.)
                           for i,point in enumerate(points))
            vertices = ctypes.create_string_buffer(raw)
            assert p.SDL_RenderGeometry(p.renderer,None,ctypes.cast(vertices,ctypes.POINTER(p.SDL_Vertex)),6,None,0)==0
        else:
            self.rectangle(cx-2*scale,cy-2*scale,4*scale,4*scale,dim(ui.FOCUS))
        self.text('중앙',cx-21*scale,cy,ui.TEXT,size='interact_font',right=True,native_scale=scale/3)

    def hud(self, game, fps=0):
        if game.state != 'puzzle' and not self.map_visible:self.hud_phase(game)
        warning = game.phase_warning or game.state == 'shifting'
        choice = game.shortcut_choice
        statuses = []
        if game.puzzle_gate:
            if game.puzzle_reserved_phase is not None:
                statuses.append(f'P 문 · 다음 {PHASES[game.puzzle_reserved_phase]} 개방 예정')
            elif game.puzzle_open:statuses.append('P 문 개방')
        if choice.selected is not None:
            status = f'경로 {choice.selected+1} 개방' if choice.opened else f'경로 {choice.selected+1} · 다음 {PHASES[choice.reserved_phase]} 개방 예정'
            statuses.append(status)
        if game.state != 'puzzle' or game.puzzle_tab != 'maze':self.hud_vitals(game)
        exploring = game.state == 'explore' and not game.map_open
        if exploring:
            message = (game.time < game.banner_until and not warning
                       and not game.banner.startswith('횃불에 접근해 F')
                       and not (statuses and ('퍼즐 완료' in game.banner or '확정 · 다음' in game.banner)))
            if game.guard_attack_at is not None:
                self.hud_chip('수호자 공격 예고', LW-ui.SAFE, 62, align='right',
                              color=ui.DANGER, accent=ui.DANGER)
            elif message:
                if game.banner in ('칼날 통로 통과','돌방 통과'):
                    self.arrival_notice = game.banner
                    self.arrival_opacity = min(1.,max(0.,(game.banner_until-game.time)/.35))
                else:
                    self.hud_chip(game.banner, LW/2, 62, accent=ui.BRASS)
            elif statuses and not warning:
                self.hud_chip('   |   '.join(statuses), LW-ui.SAFE, 62, align='right',
                              color=ui.MUTED, size='small')
            self.hud_map_control(False)
        hint = self.interaction_hint(game)
        if hint:
            cell,label = hint
            action = '입장' if label in ('F 칼날방','F 진입','F 길의 방') else label.removeprefix('F ')
            self.interaction_prompt = (*self.world(game.player.x,game.player.y),action)

    def draw_interaction_prompt(self, viewport):
        if self.interaction_prompt is None:return
        px,py,action = self.interaction_prompt
        vx,vy,vw,vh = viewport
        factor = vw/(LW*SCALE)
        logical_scale = vw/LW
        glyph = self.text_image(action,ui.TEXT,'interact_font')
        key,gap,text_scale = 20*factor,5*factor,factor/2
        width,height = key+gap+glyph.w*text_scale,max(key,glyph.h*text_scale)
        left = vx+px*logical_scale-18*factor*self.world_scale-width
        top = vy+py*logical_scale-52*factor*self.world_scale-height/2
        left = max(vx+ui.SAFE*logical_scale,min(vx+vw-ui.SAFE*logical_scale-width,left))
        top = max(vy+56*logical_scale,min(vy+(LH-60)*logical_scale-height,top))
        cy = top+height/2
        self.interaction_prompt_rect = (left,top,width,height)
        image = self.images['interact-f-key']
        level = round(255*self.phase_light)
        p.SDL_SetTextureColorMod(image.texture,level,level,level)
        try:
            assert p.SDL_RenderCopyF(p.renderer,image.texture,None,p.SDL_FRect(left,cy-key/2,key,key))==0
        finally:
            p.SDL_SetTextureColorMod(image.texture,255,255,255)
        self.text(action,left+key+gap,cy,ui.TEXT,size='interact_font',native_scale=text_scale)

    def draw_arrival_notice(self, viewport):
        if self.arrival_notice is None:return
        vx,vy,vw,vh = viewport
        self.text(self.arrival_notice,vx+vw/2,vy+73*vh/LH,ui.TEXT,
                  size='passage_font',center=True,native_scale=vw/(LW*SCALE)/2,
                  native_opacity=self.arrival_opacity)

    def puzzle_attack_warning(self, game, x, y, *, center=False):
        if game.guard_attack_at is not None:
            self.text('수호자 공격 예고',x,y,(239,164,109),size='font',center=center)

    def choice_control(self, rect, index, *, selected=False, enabled=True, pending=False):
        x,y,w,h = rect
        self.rectangle(x,y,w,h,ui.BRASS if selected else ui.RULE)
        hovered = self.choice_hover == index and enabled and not pending
        self.rectangle(x+2,y+2,w-4,h-4,(29,33,31) if hovered else ui.SURFACE)
        self.image('ui-puzzle' if h > 40 else 'ui-surface',(x+2,y+2,w-4,h-4),alpha=110)
        if selected:self.rectangle(x+2,y+2,3,h-4,ui.BRASS)
        if self.choice_focus == index and not pending:
            for edge in ((x+5,y+5,w-10,1),(x+5,y+h-6,w-10,1),
                         (x+5,y+5,1,h-10),(x+w-6,y+5,1,h-10)):
                self.rectangle(*edge,ui.FOCUS if enabled else ui.MUTED)

    def panel_background(self):
        # Panels cover the complete old frame. Their clock is drawn once last.
        self.rectangle(0,0,LW,LH,ui.SURFACE)
        self.image('ui-surface',(0,0,LW,LH),alpha=132)

    @staticmethod
    def route_label(game, index):
        route = game.route_options[index]
        other = game.route_options[1-index]
        length = '짧은 길' if route.distance < other.distance else '긴 길' if route.distance > other.distance else f'{index+1}번 길'
        grid = game.layout_for_phase(game.next_phase)
        grid[route.gate[1]][route.gate[0]] = 0
        risk = '순찰 구간' if game.route_exposure(route.path,grid) else '엄폐 구간'
        return length+' · '+risk

    def shortcut_overlay(self, game):
        self.panel_background()
        pending = game.choice_confirm_requested
        for index,(option,rect) in enumerate(zip(game.route_options,CHOICE_CARD_RECTS)):
            x,y,w,h = rect
            selected = game.shortcut_choice.preview == index
            self.choice_control(rect,index,selected=selected,pending=pending)
            self.text(self.route_label(game,index),x+14,y+18,
                      ui.FOCUS if selected else ui.TEXT,size='hud_font')
            grid = game.layout_for_phase(game.next_phase)
            grid[option.gate[1]][option.gate[0]] = 0
            exposure = game.route_exposure(option.path,grid)
            self.text(f'{option.distance}칸',x+14,y+40,ui.MUTED,size='font')
            xs,ys = zip(*option.path)
            left,top = max(0,min(xs)-1),max(0,min(ys)-1)
            right,bottom = min(COLS,max(xs)+2),min(ROWS,max(ys)+2)
            step = min(13, (w-24)/(right-left),72/(bottom-top))
            ox,oy = x+(w-step*(right-left))/2,y+57
            for cy in range(top,bottom):
                for cx in range(left,right):
                    self.rectangle(ox+(cx-left)*step,oy+(cy-top)*step,step-1,step-1,
                                   (49,54,49) if grid[cy][cx] else (93,98,82))
            def point(cell):return ox+(cell[0]-left+.5)*step,oy+(cell[1]-top+.5)*step
            for a,b in zip(option.path,option.path[1:]):
                self.line(*point(a),*point(b),(231,195,126))
            for cell in exposure:
                sx,sy = point(cell);self.rectangle(sx-2,sy-2,5,5,(225,108,86))
            sx,sy = point(option.gate)
            self.rectangle(sx-4,sy-4,9,9,(247,219,148))
            self.rectangle(sx-2,sy-2,5,5,(41,46,41))
            for label,cell in (('U',game.choice_start),('V',game.choice_goal)):
                self.badge(label,*point(cell),(173,215,192))
        x,y,w,h = CHOICE_CONFIRM_RECT
        enabled = game.shortcut_choice.preview is not None
        self.choice_control(CHOICE_CONFIRM_RECT,2,enabled=enabled,pending=pending)
        self.text('처리 중' if pending else f'확정 · 다음 {PHASES[game.next_phase]} 개방' if enabled else '경로를 고르세요',x+w/2,y+h/2,
                  ui.FOCUS if enabled else ui.MUTED,size='hud_font',center=True)
        self.text('← / → 선택 · Enter 확정 · Backspace 닫기',320,332,ui.MUTED,center=True)
        self.hud_vitals(game)
        self.puzzle_attack_warning(game,480,61,center=True)

    def puzzle_overlay(self, game):
        self.rectangle(0,37,LW,307,(0,0,0,150))
        self.rectangle(0,344,LW,LH-344,ui.SURFACE)
        previous = p.SDL_Rect()
        p.SDL_RenderGetViewport(p.renderer,ctypes.byref(previous))
        p.SDL_RenderSetViewport(p.renderer,p.SDL_Rect(PUZZLE_OFFSET_X,0,LW-PUZZLE_OFFSET_X,LH))
        try:
            self.puzzle_panel(game)
        finally:
            p.SDL_RenderSetViewport(p.renderer,previous)
        self.hud_vitals(game)

    def puzzle_panel(self, game):
        parchment = (234, 219, 183)
        muted = (186, 172, 146)
        ember = (239, 183, 104)
        moss = (188, 205, 154)
        mortar = (32, 26, 22)
        wall_tint = (218, 202, 178)
        floor_tint = (207, 213, 211)
        trail_tint = (238, 220, 179)
        active_tint = (255, 231, 175)

        def stone(rect, x, y, solid, tint):
            variant = (x*3+y)%2
            self.image('maze-stone',rect,(variant*128,0 if solid else 128,128,128),tint)

        self.image('maze-frame', (16, 37, 488, 308))
        self.text('마우스 미로',76,68,parchment,size='title')
        self.text('Backspace 닫기',386,68,muted,size='font')
        self.puzzle_attack_warning(game,270,68)
        self.text('좌클릭 드래그 · 1 → 2 → 3 → 도착' if WAYPOINTS else '좌클릭을 누른 채 도착까지 선 잇기',
                  66,94,parchment,size='font')
        if WAYPOINTS:
            for index in range(len(WAYPOINTS)):
                state = '완료' if index < game.puzzle.progress else '다음' if index == game.puzzle.progress else '대기'
                color = moss if state == '완료' else ember if state == '다음' else muted
                self.text(f'{index+1} {state}',66+92*index,113,color,size='font')
        else:
            self.text('버튼을 놓으면 커서에서 다시 시작',66,113,muted)

        bx,by,size = BOARD
        self.rectangle(bx-2,by-2,len(MAZE[0])*size+4,len(MAZE)*size+4,mortar)
        tile_tints = {'#': wall_tint, 'G': (148, 119, 83)}
        puzzle = game.puzzle
        linked_cells = set(puzzle.retained_path)
        active_cells = (puzzle.cell, puzzle.preview_cell)
        cursor_x, cursor_y = puzzle.cursor
        for y, row in enumerate(MAZE):
            for x, tile in enumerate(row):
                rect = cell_rect(x, y)
                cell = (x, y)
                tint = tile_tints.get(tile, trail_tint if cell in linked_cells else floor_tint)
                if tile != '#' and cell in active_cells:
                    cx, cy = cell_center(x, y)
                    distance = abs(cursor_x-cx)+abs(cursor_y-cy)
                    weight = max(0., 1-distance/rect[2])
                    tint = tuple(round(base+(active-base)*weight)
                                 for base, active in zip(tint, active_tint))
                stone(rect, x, y, tile == '#', tint)

        for y, row in enumerate(MAZE):
            for x, tile in enumerate(row):
                if tile == '#':
                    continue
                left, top, width, height = cell_rect(x, y)
                cx, cy = left+width//2, top+height//2
                for dx, dy in ((1, 0), (0, 1)):
                    nx, ny = x+dx, y+dy
                    if ny < len(MAZE) and nx < len(row) and MAZE[ny][nx] != '#':
                        end_x, end_y = cx+dx*width, cy+dy*height
                        self.line(cx, cy, end_x, end_y, (22, 19, 16))
                        self.line(cx+dy, cy+dx, end_x+dy, end_y+dx, (120, 105, 81))
                self.rectangle(cx-2, cy-2, 5, 5, (30, 26, 22))
                self.rectangle(cx-1, cy-1, 3, 3, (154, 135, 101))
                if tile in 'SG':
                    label, accent = ('출발', parchment) if tile == 'S' else ('도착', ember)
                    self.rectangle(cx-4, cy-4, 9, 9, mortar)
                    self.rectangle(cx-3, cy-3, 7, 7, accent)
                    if WAYPOINTS:
                        self.text(label,cx,top+height-5,accent,center=True)
                    else:
                        self.text(label,left+7,top+27,accent)

        self.puzzle_route(game)
        for index,cell in enumerate(WAYPOINTS):
            cx,cy = cell_center(*cell)
            color = moss if index < puzzle.progress else ember if index == puzzle.progress else muted
            if puzzle.sequence_error and index > puzzle.progress and cell in puzzle.retained_path:
                color = (231,134,109)
            self.rectangle(cx-7,cy-8,14,16,(20,23,22))
            self.rectangle(cx-7,cy-8,14,1,color)
            self.rectangle(cx-7,cy+7,14,1,color)
            self.text(str(index+1),cx,cy,color,size='hud_font',center=True)
        footer_x,footer_y = 100,359
        if game.puzzle.hit_wall:
            self.text('연결이 막혔습니다 · 통로로 돌아와 이어 그리기',footer_x,footer_y,ember,size='font')
        elif WAYPOINTS:
            if puzzle.sequence_error:
                message = f'다음 {puzzle.progress+1}번부터 · 되짚어 순서를 복구하세요'
            elif puzzle.cell == GOAL_CELL and puzzle.progress < len(WAYPOINTS):
                message = '도착 전 1 → 2 → 3 필요 · 되짚어 다시 잇기'
            else:
                target = f'다음 {puzzle.progress+1}번' if puzzle.progress < len(WAYPOINTS) else '도착으로'
                message = f'{target} · 완료 시 다음 {PHASES[game.next_phase]}에 문 개방'
            self.text(message,footer_x,footer_y,ember if puzzle.sequence_error or puzzle.cell == GOAL_CELL else parchment,size='font')
        else:
            self.text('완료하면 다음 시간대에 문이 열립니다.',footer_x,footer_y,parchment,size='font')

        wall, near, far = game.puzzle_gate
        wx, wy = wall
        for index, (title, grid, accent, opening) in enumerate((
            ('현재 · 닫힘', game.grid, ember, False),
            (f'{PHASES[game.next_phase]} · 개방', game.maze_layouts.grids[game.next_phase], moss, True),
        )):
            top = 154 + index*88
            self.text(title, 394, top-10, accent)
            self.rectangle(392, top-2, 63, 63, mortar)
            for y in range(wy-1, wy+2):
                for x in range(wx-1, wx+2):
                    gate = (x, y) == wall
                    solid = bool(grid[y][x]) and not (opening and gate)
                    rect = (394+(x-wx+1)*20, top+(y-wy+1)*20, 19, 19)
                    tint = wall_tint if solid else floor_tint
                    if (x, y) in (near, far):
                        tint = (139, 134, 117)
                    if gate:
                        self.rectangle(*rect, accent)
                        left, tile_top, width, height = rect
                        rect = (left+1, tile_top+1, width-2, height-2)
                        tint = (241, 203, 152) if solid else (133, 169, 134)
                    stone(rect, x, y, solid, tint)

    def room_rect(self, x, y, w, h, color, lift=0):
        corners = [self.world(x,y),self.world(x+w,y),self.world(x+w,y+h),self.world(x,y+h)]
        packed = b''.join(VERTEX.pack(corners[i][0],corners[i][1]-lift,*color[:3],
                                     color[3] if len(color) == 4 else 255,0.,0.)
                          for i in (0,1,2,0,2,3))
        buffer = ctypes.create_string_buffer(packed)
        p.SDL_SetRenderDrawBlendMode(p.renderer,p.SDL_BLENDMODE_BLEND)
        assert p.SDL_RenderGeometry(p.renderer,None,ctypes.cast(buffer,ctypes.POINTER(p.SDL_Vertex)),6,None,0) == 0

    def room_outline(self, cell, color, lift=0):
        x,y = cell
        corners = [self.world(x,y),self.world(x+1,y),self.world(x+1,y+1),self.world(x,y+1)]
        for a,b in zip(corners,(*corners[1:],corners[0])):
            self.line(a[0],a[1]-lift,b[0],b[1]-lift,color)

    def room_piece(self, index, piece, center, completed=False, selected=False, lift=0):
        cx,cy = center
        sx,sy = self.world(cx,cy)
        self.atlas(sx,sy+3,'terrain',f'floor_{index%4}',(42,39,31))
        tint = (226,213,182) if completed else (167,162,139)
        self.atlas(sx,sy-lift,'terrain',f'floor_{index%4}',tint)
        for width,color in ((.34,(45,35,23)),(.23,(210,171,100)),(.045,(249,218,148))):
            self.room_rect(cx-width/2,cy-width/2,width,width,color,lift)
            for port in piece.ports:
                dx,dy = CONNECTION_DIRECTIONS[port]
                if dx:
                    self.room_rect(cx+min(0,dx*.5),cy-width/2,.5,width,color,lift)
                else:
                    self.room_rect(cx-width/2,cy+min(0,dy*.5),width,.5,color,lift)
        if selected:
            self.room_outline((cx-.5,cy-.5),(253,220,141),lift)

    def room_rune(self, index, cell, reached):
        x,y = cell
        corners = [self.world(x+.17,y+.17),self.world(x+.83,y+.17),
                   self.world(x+.83,y+.83),self.world(x+.17,y+.83)]
        left = (index*2+bool(reached))/4
        uv = ((left,0),(left+.25,0),(left+.25,1),(left,1))
        raw = b''.join(VERTEX.pack(*corners[j],255,255,255,255,*uv[j]) for j in (0,1,2,0,2,3))
        buf = ctypes.create_string_buffer(raw)
        texture = self.images['rune-inlays'].texture
        p.SDL_SetRenderDrawBlendMode(p.renderer,p.SDL_BLENDMODE_BLEND)
        assert p.SDL_RenderGeometry(p.renderer,texture,ctypes.cast(buf,ctypes.POINTER(p.SDL_Vertex)),6,None,0)==0

    def path_room_scene(self, game):
        self.clear((0,0,0,255))
        self.origin,self.world_scale = ROOM_ORIGIN,ROOM_SCALE
        puzzle = game.connection
        for x,y in sorted(FIXED_FLOOR,key=lambda c:sum(c)):
            self.atlas(*self.world(x+.5,y+.5),'terrain',f'floor_{(x+y)%4}',(151,150,130))
        reverse = game.world_path.reverse
        self.room_rect(-2.6,1.4,2.6,.2,(129,172,135) if reverse else (154,130,82))
        self.room_rect(4,2.4,1.5,.2,(154,130,82) if reverse else (129,172,135))
        for y in range(4):
            for x in range(4):
                self.room_outline((x,y),(48,53,46))
        for index,piece in enumerate(puzzle.pieces):
            if puzzle.held == index:continue
            center = (piece.cell[0]+.5,piece.cell[1]+.5) if piece.cell is not None else LOOSE_POSITIONS[index]
            self.room_piece(index,piece,center,puzzle.completed,puzzle.selected == index)
        for left,top,right,bottom in game.world_path.barriers:
            ax,ay = self.world(left,top)
            bx,by = self.world(right,bottom)
            self.line(ax,ay+1,bx,by+1,(47,41,32))
            self.line(ax,ay-2,bx,by-2,(100,91,70))
            self.line(ax,ay-4,bx,by-4,(174,161,126))
            self.line(ax,ay+1,ax,ay-4,(100,91,70))
            self.line(bx,by+1,bx,by-4,(100,91,70))
        for index,cell in enumerate(RUNES):
            self.room_rune(index,cell,cell in puzzle.reached_runes)
        from .world_path_room import ENTRY_PLANE, EXIT_PLANE
        entry_art = (self.entrance_frame('slab',not reverse or puzzle.completed,'east')
                     if self.course_entrances else ('shortcuts','trap_entry_east'))
        exit_art = (self.entrance_frame('slab',reverse or puzzle.completed,'west')
                    if self.course_entrances else ('shortcuts','trap_arrival_east'))
        scene = [(ENTRY_PLANE+1.5,self.room_portal,(*self.world(ENTRY_PLANE,1.5),*entry_art,(172,180,151))),
                 (EXIT_PLANE+2.5,self.room_portal,(*self.world(EXIT_PLANE,2.5),*exit_art,(160,197,166))),
                 (game.player.x+game.player.y,self.player,(*self.world(game.player.x,game.player.y),game))]
        for _,draw,args in sorted(scene,key=lambda item:item[0]):draw(*args)
        if game.path_intro_open:return
        status = '석판을 끌어 빈틈에 놓기 · R 회전'
        point = self.connection_pointer
        if puzzle.dragging and point is not None:
            cell = connection_cell(point)
            floor = on_loose_floor(point)
            valid = floor or (cell is not None and puzzle.piece_at(cell) is None)
            color = (160,224,178) if valid else (230,118,92)
            if cell is not None:self.room_outline(cell,color)
            status = '원래 바닥 자리로 돌려놓기' if floor else '놓기 · R 회전' if valid else '놓으면 원위치로 복구'
            self.room_piece(puzzle.held,puzzle.pieces[puzzle.held],room_point(point),False,True,8)
        elif puzzle.completed:
            status = 'WASD로 완성된 길을 걸어 맞은편 문까지'
        elif puzzle.exit_connected:
            status = '출구까지 닿았지만 문양이 빠졌습니다 · 두 문양을 지나 연결'
        elif len(puzzle.reached_runes) == len(RUNES):
            status = '두 문양 연결됨 · 길을 출구까지 이어 주세요'
        self.text(status,350,364,(231,211,167),size='font',center=True)
        self.text('Backspace 입구로 후퇴 · 맞은편 문을 지나 통과',350,383,(177,180,160),center=True)

    def path_intro(self):
        self.rectangle(0,0,LW,LH,(0,0,0,160))
        self.image('ui-puzzle',(112,130,416,145))
        self.text('석판을 이어 두 문양을 밝히세요',320,171,ui.TEXT,size='title',center=True)
        self.text('확인 뒤 드래그 · R 회전',320,204,ui.MUTED,size='font',center=True)
        self.hud_panel(PATH_INTRO_CONFIRM_RECT,ui.BRASS)
        self.text('확인 · Enter',320,244,ui.FOCUS,size='hud_font',center=True)
        self.text('Backspace  입구로 복귀',320,288,ui.MUTED,size='small',center=True)

    def path_entry_fade(self, game):
        t = min(1.,game.world_path.elapsed/ENTER_SECONDS)
        x,y = self.world(game.player.x,game.player.y)
        y -= 24
        radius = max(24,round(700*(1-t)))
        left,right = max(0,round(x-radius)),min(LW,round(x+radius))
        top,bottom = max(0,round(y-radius*.65)),min(LH,round(y+radius*.65))
        for rect in ((0,0,LW,top),(0,bottom,LW,LH-bottom),(0,top,left,bottom-top),(right,top,LW-right,bottom-top)):
            if rect[2] > 0 and rect[3] > 0:self.rectangle(*rect,(0,0,0))
        if t > .78:self.rectangle(0,0,LW,LH,(0,0,0,round(255*(t-.78)/.22)))

    def puzzle_route(self, game):
        puzzle = game.puzzle
        gold = (241, 198, 123)
        edge = (107, 70, 39)
        nodes = [cell_center(*cell) for cell in puzzle.retained_path]
        for (x, y), (nx, ny) in zip(nodes, [*nodes[1:], puzzle.cursor]):
            if (x, y) == (nx, ny):
                continue
            self.rectangle(min(x, nx)-1, min(y, ny)-1, abs(nx-x)+3, abs(ny-y)+3, edge)
            self.line(x, y, nx, ny, gold)
        for x, y in nodes:
            self.rectangle(x-2, y-2, 5, 5, gold)
        x, y = puzzle.cursor
        self.rectangle(x-3, y-3, 7, 7, edge)
        self.rectangle(x-2, y-2, 5, 5, (255, 235, 182))

    def map_overlay(self, game):
        self.panel_background()
        self.text('방문 지도',320,61,ui.TEXT,size='title',center=True)
        step,ox,oy=10,(LW-COLS*10)//2,94
        self.rectangle(ox-8,oy-6,COLS*step+16,ROWS*step+12,ui.MAP_INSET)
        self.image('ui-map',(ox-8,oy-6,COLS*step+16,ROWS*step+12))
        for x in range(0,COLS,5):
            self.line(ox+x*step,oy,ox+x*step,oy+ROWS*step,ui.MAP_GRID)
        for y in range(0,ROWS,5):
            self.line(ox,oy+y*step,ox+COLS*step,oy+y*step,ui.MAP_GRID)
        for x,y in game.visited:
            self.rectangle(ox+x*step,oy+y*step,step-1,step-1,(145,143,119))
        if game.trap_discovered:
            ax,ay=game.trap_cell
            self.badge('A',ox+(ax+.5)*step,oy+(ay+.5)*step,(218,175,107))
        if game.trap_completed:
            bx,by=game.trap_exit
            self.badge('B',ox+(bx+.5)*step,oy+(by+.5)*step,(127,197,183))
        if game.boulder_discovered:
            cx,cy = game.boulder_entry
            self.badge('C',ox+(cx+.5)*step+9,oy+(cy+.5)*step,(218,175,107))
        if game.boulder_completed:
            dx,dy = game.boulder_exit
            self.badge('D',ox+(dx+.5)*step+9,oy+(dy+.5)*step,(127,197,183))
        for cell,shown in ((game.path_entry,game.path_discovered),(game.path_exit,game.path_completed)):
            if cell is not None and shown:
                self.badge('L',ox+(cell[0]+.5)*step,oy+(cell[1]+.5)*step,(151,210,174))
        x,y=game.player.x,game.player.y
        px,py = ox+x*step,oy+y*step
        self.rectangle(px-5,py-5,11,11,ui.SURFACE)
        self.hud_icon('position',px-5,py-5,11)
        self.hud_vitals(game)
        self.hud_icon('position',170,351,12)
        self.text('현재 위치   A/B 칼날방   C/D 돌방   L 길의 방',184,357,ui.MUTED)
        self.text('지도를 보는 동안에도 시간 진행',173,377,ui.MUTED)
        self.hud_map_control(True)
        if game.guard_attack_at is not None:
            self.text('수호자 공격 예고',480,58,ui.DANGER,size='font',center=True)

    def result_overlay(self, game):
        cleared = game.state == 'clear'
        accent = ui.FOCUS if cleared else ui.DANGER
        reason = '체력이 0이 됐습니다'
        if not cleared and game.banner.startswith(('돌에 깔렸습니다','수호자의 공격으로','칼날에 맞아')):
            reason = game.banner.split(' · R')[0]
        self.rectangle(0,0,LW,LH,(*ui.SURFACE,246))
        self.image('ui-surface',(0,0,LW,LH),alpha=180)
        self.rectangle(200,136,240,2,accent)
        self.text('탈출 성공' if cleared else '실패',320,184,accent,size='big',center=True)
        if not cleared:
            self.text(reason,320,234,ui.TEXT,size='font',center=True)
        self.hud_panel(RESULT_RESTART_RECT,accent)
        x,y,w,h = RESULT_RESTART_RECT
        self.hud_icon('restart',x+15,y+10,16)
        for edge in ((x+4,y+4,w-8,1),(x+4,y+h-5,w-8,1),
                     (x+4,y+4,1,h-8),(x+w-5,y+4,1,h-8)):
            self.rectangle(*edge,ui.FOCUS)
        self.text('R · 검수 코스 다시 시작' if game.test_course else 'R · 새 회차 시작',320,286,ui.FOCUS,size='hud_font',center=True)
        self.text('Enter / 클릭으로도 다시 시작 · Esc 메뉴',320,330,ui.MUTED,center=True)

    def draw(self, game, fps=0):
        p.canvas_width,p.canvas_height=LW,LH
        self.phase_rect = None
        self.center_bearing = None
        book = self.presentation.data['map']
        map_elapsed = ((game.ui_time-game.map_opened_at)*1000
                       if game.map_open and game.map_opened_at is not None else None)
        self.map_visible = game.map_open and (map_elapsed is None or map_elapsed >= book['open_ms'])
        tool = None
        if game.state == 'explore':
            if game.map_open:
                tool = 'map'
            else:
                ex, ey = game.exit
                self.center_bearing = project(ex+.5-game.player.x,ey+.5-game.player.y)
                if self.compass_held and game.player.state == 'idle':
                    tool = 'compass'
        if tool != self.tool_action or self.mode_game is not game:
            self.tool_action, self.tool_started_at = tool, game.ui_time
        if tool == 'map' and game.map_opened_at is not None:
            self.tool_started_at = game.map_opened_at
        self.interaction_prompt = self.interaction_prompt_rect = None
        self.arrival_notice = None
        self.arrival_opacity = 1.
        native_trap = self.native_trap = game.state == 'trap'
        path_active = game.state == 'path_room' and game.world_path.stage == 'active'
        path_entering = game.state == 'path_room' and game.world_path.stage == 'entering'
        if native_trap:
            p.SDL_SetRenderTarget(p.renderer,self.display)
            self.trap(game)
            p.SDL_SetRenderTarget(p.renderer,self.logical)
            self.clear((0,0,0,0))
        else:
            p.SDL_SetRenderTarget(p.renderer,self.logical)
            if path_active:
                self.path_room_scene(game)
            else:
                self.quarter(game)
            if path_entering:
                self.path_entry_fade(game)
        if native_trap:
            self.hud_boulder(game) if game.trap_kind == 'boulder' else self.hud_trap(game)
        else:
            self.hud(game,fps)
        if self.map_visible and game.state=='explore':
            self.map_overlay(game)
        if game.state == 'puzzle':
            self.shortcut_overlay(game) if game.puzzle_tab == 'choice' else self.puzzle_overlay(game)
        if game.state == 'puzzle' or self.map_visible:self.hud_phase(game)
        if game.state == 'path_room' and game.path_intro_open:self.path_intro()
        if game.state in ('clear','failed'):self.result_overlay(game)
        # 탐색↔변형에는 전체 암전을 넣지 않아 벽 연출과 고정 HUD가 보이게 한다.
        display_mode = 'explore' if game.state in ('shifting', 'puzzle') or path_entering else game.state
        kind = game.trap_kind if native_trap else None
        if self.mode_game is not game or self.last_mode != display_mode or self.last_trap_kind != kind:
            returning = self.mode_game is game and self.last_mode in ('trap','path_room') and display_mode == 'explore'
            # Show the landing point even on the first frame of the return fade.
            self.mode_fade_strength = .5 if returning else 1.
            self.mode_game = game
            self.last_mode, self.mode_changed = display_mode, game.ui_time
            self.last_trap_kind = kind
        fade=max(0,1-(game.ui_time-self.mode_changed)/.28)
        if fade:
            self.rectangle(0,0,LW,LH,(0,0,0,round(255*fade*self.mode_fade_strength)))
        map_fade = 0.
        if map_elapsed is not None and game.state == 'explore':
            map_fade = max(0.,1-abs(map_elapsed-book['open_ms'])/book['fade_ms'])
            if map_fade:
                self.rectangle(0,0,LW,LH,(0,0,0,round(255*map_fade)))
        if native_trap:
            p.SDL_SetRenderTarget(p.renderer, self.display)
            p.SDL_RenderCopy(p.renderer, self.logical, None, None)
        # The dial is composited at native output resolution. Match the black
        # modal/fade cover already applied to the scene, without rescaling UI.
        self.phase_light = (1-fade*self.mode_fade_strength)*(1-map_fade)
        if game.state == 'path_room' and game.path_intro_open:
            self.phase_light *= (255-160)/255
        if game.state in ('clear','failed'):
            self.phase_rect = None  # Opaque result artwork covers the HUD.
        self.display_ready = False
        p.SDL_SetRenderTarget(p.renderer, None)
        self.clear((0,0,0,255))
        viewport = fit_viewport(*self.output_size())
        if viewport[2] and viewport[3]:
            p.SDL_RenderCopy(p.renderer,self.display if native_trap else self.logical,None,p.SDL_Rect(*viewport))
            self.draw_phase(viewport)
            self.draw_center_compass(viewport)
            self.draw_interaction_prompt(viewport)
            self.draw_arrival_notice(viewport)

    @staticmethod
    def output_size():
        width,height = ctypes.c_int(),ctypes.c_int()
        assert p.SDL_GetRendererOutputSize(p.renderer,ctypes.byref(width),ctypes.byref(height)) == 0
        return width.value,height.value

    def select_readback_target(self):
        """Select the current frame as a 1280×800 texture for pixel readback."""
        p.SDL_SetRenderTarget(p.renderer, self.display)
        if not self.display_ready:
            if not self.native_trap:
                p.SDL_RenderCopy(p.renderer,self.logical,None,None)
            self.draw_phase((0,0,LW*SCALE,LH*SCALE))
            self.draw_center_compass((0,0,LW*SCALE,LH*SCALE))
            self.draw_interaction_prompt((0,0,LW*SCALE,LH*SCALE))
            self.draw_arrival_notice((0,0,LW*SCALE,LH*SCALE))
            self.display_ready = True

    def capture(self, path):
        path=Path(path)
        path.parent.mkdir(parents=True,exist_ok=True)
        self.select_readback_target()
        w,h=LW*SCALE,LH*SCALE
        pixels=(ctypes.c_ubyte*(w*h*4))()
        try:
            assert p.SDL_RenderReadPixels(p.renderer,None,p.SDL_PIXELFORMAT_RGBA32,pixels,w*4)==0
            surface=p.SDL_CreateRGBSurfaceWithFormatFrom(pixels,w,h,32,w*4,p.SDL_PIXELFORMAT_RGBA32)
            assert surface
            try:
                assert p.IMG_SavePNG(surface,str(path).encode('utf-8'))==0
            finally:
                p.SDL_FreeSurface(surface)
        finally:
            p.SDL_SetRenderTarget(p.renderer,None)

    def close(self):
        if self.boulder_scene is not None:
            self.boulder_scene.close()
        self.atlases.clear()
        self.images.clear()
        self.effects.clear()
        self.text_cache.clear()
        self.small=self.font=self.hud_font=self.title=self.big=self.interact_font=self.passage_font=None
        for texture in (self.logical,self.display,self.phase_face):
            p.SDL_DestroyTexture(texture)
