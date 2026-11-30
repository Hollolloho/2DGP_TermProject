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
        audio = data['audio']
        movement = data['movement']
        walk_speed, run_speed = movement['walk_tiles_per_second'], movement['run_tiles_per_second']
        foot = audio['footsteps']
        cues = audio['cues']
        cue_names = {'step','blade','confirm','opened','escape'}
        if not (isinstance(foot['files'],list) and foot['files'] and set(cues) == cue_names):
            raise ValueError('Invalid audio entries')
        files = (*foot['files'],*(cue['file'] for cue in cues.values()))
        volumes = (foot['volume'],*(cue['volume'] for cue in cues.values()))
        if not (all(isinstance(file,str) and (self.root/file).is_file() for file in files)
                and all(type(value) is int and 0 <= value <= 128 for value in volumes)
                and isfinite(foot['corridor_stride_m']) and 0 < foot['corridor_stride_m']
                and isfinite(foot['path_walk_min_interval_ms']) and foot['path_walk_min_interval_ms'] >= 0
                and isfinite(run_speed) and 0 < walk_speed < run_speed):
            raise ValueError('Invalid audio or movement settings')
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
