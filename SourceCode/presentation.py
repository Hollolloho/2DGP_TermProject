"""Shared presentation settings loaded from the project at startup."""
import json
from pathlib import Path
from time import monotonic
from math import isfinite


class Presentation:
    def __init__(self, root):
        self.root = Path(root)
        self.path = self.root/'config/presentation.json'
        self.version = self.path.stat().st_mtime_ns
        self.data = self.read()
        self.next_check = 0.

    def read(self):
        data = json.loads(self.path.read_text(encoding='utf-8'))
        audio, book, doors, occlusion = (data[key] for key in ('audio','map','doors','occlusion'))
        movement = data['movement']
        walk_speed, run_speed = movement['walk_tiles_per_second'], movement['run_tiles_per_second']
        brazier = data['wall_brazier']
        wall_gain = brazier['wall_tint_gain']
        foot = audio['footsteps']
        cues = audio['cues']
        cue_names = {'step','blade','confirm','opened','escape','swing','hit'}
        axes = {'north','south','east','west'}
        if not (isinstance(foot['files'],list) and foot['files'] and set(cues) == cue_names):
            raise ValueError('Invalid audio entries')
        files = (audio['music']['file'],*foot['files'],*(cue['file'] for cue in cues.values()))
        volumes = (audio['music']['volume'],foot['volume'],*(cue['volume'] for cue in cues.values()))
        alphas = tuple(occlusion[key] for key in ('guardian_alpha','player_alpha','book_player_alpha'))
        if not (all(isinstance(file,str) and (self.root/file).is_file() for file in files)
                and all(type(value) is int and 0 <= value <= 128 for value in volumes)
                and isfinite(foot['corridor_stride_m']) and 0 < foot['corridor_stride_m']
                and all(isfinite(foot[k]) and foot[k] > 0 for k in ('boulder_walk_step_m','boulder_run_step_m'))
                and isfinite(run_speed) and 0 < walk_speed < run_speed
                and 0 < brazier['flame_scale'] <= 1
                and len(wall_gain) == 3 and all(0 < gain <= 2 for gain in wall_gain)
                and isfinite(book['open_ms']) and 0 < book['fade_ms'] < book['open_ms']
                and 0 < doors['gate_scale'] <= 1 and 0 < doors['slab_portal_scale'] <= 1
                and set(doors['course_facing']) <= axes and set(doors['course_facing'].values()) <= axes
                and all(type(value) is int and 0 <= value <= 255 for value in alphas)):
            raise ValueError('Invalid presentation settings')
        for key in ('maze_aperture','route_aperture'):
            left,right,top_l,top_r,bottom_l,bottom_r = doors[key]
            if not (0 < left < right < 128 and 0 < top_l < bottom_l < 128 and 0 < top_r < bottom_r < 128):
                raise ValueError(f'Invalid {key} coordinates')
        for key in ('wall_footprint_px','gate_footprint_px'):
            half_width,height = occlusion[key]
            if not (0 < half_width <= 128 and 0 < height <= 128):
                raise ValueError(f'Invalid {key}')
        return data

    def refresh(self):
        now = monotonic()
        if now < self.next_check:
            return False
        self.next_check = now+.25
        try:
            version = self.path.stat().st_mtime_ns
            if version != self.version:
                self.version = version
                self.data = self.read()
                return True
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            # An unfinished edit can be replaced by the next valid save.
            pass
        return False
