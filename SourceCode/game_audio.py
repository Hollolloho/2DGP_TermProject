"""Optional local sound effects; no sound is required for the game rules."""
from pathlib import Path
from array import array
import ctypes
import io
import math
import random
import wave
import pico2d.pico2d as p
from .first_person import view_axes
from .presentation import Presentation


def rolling_sound():
    """A low stone rumble, kept in memory and looped on its own mixer channel."""
    samples = array('h')
    noise = random.Random(117)
    filtered = 0.
    rate = 22050
    for index in range(rate):
        time = index/rate
        filtered = .94*filtered+.06*noise.uniform(-1., 1.)
        envelope = math.sin(math.pi*time)**2
        value = (.34*math.sin(math.tau*45*time)+.16*math.sin(math.tau*79*time)+filtered*1.8)
        samples.append(round(12000*value*envelope))
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(samples.tobytes())
    data = buffer.getvalue()
    raw = ctypes.create_string_buffer(data)
    stream = p.SDL_RWFromConstMem(raw, len(data))
    chunk = p.Mix_LoadWAV_RW(stream, 1)
    assert chunk, p.SDL_GetError()
    return p.Wav(chunk)


class Audio:
    def __init__(self,root, *, presentation=None):
        self.root = Path(root)
        self.presentation = Presentation(root) if presentation is None else presentation
        self.music_percent = self.sfx_percent = 100
        self.footstep_samples = ()
        self.sample_paths = ()
        self.cue_paths = {}
        self.footstep_sample = 0
        self.step=self.blade=None
        self.previous_mode=None
        self.step_index=-1
        self.whoosh_index=-1
        self.game = None
        self.warning_played = False
        self.walk_step_index = -1
        self.feedback_state = None
        self.confirm = self.opened = self.escape = None
        self.swing = self.hit = None
        self.music = self.music_path = None
        self.music_started = self.music_paused = False
        self.roll = None
        self.roll_channel = -1
        if p.audio_on:
            self.roll = rolling_sound()
            self.reload_settings()

    def set_levels(self, music, sfx):
        self.music_percent, self.sfx_percent = music, sfx
        self.reload_settings()

    def reload_settings(self):
        audio = self.presentation.data['audio']
        foot = audio['footsteps']
        if not p.audio_on:
            return
        music = audio['music']
        if self.music_path != music['file']:
            try:
                track = p.load_music(str(self.root/music['file']))
            except OSError:
                pass
            else:
                self.stop_music()
                self.music, self.music_path = track, music['file']
        if self.music:
            self.music.set_volume(round(music['volume']*self.music_percent/100))
        paths = tuple(foot['files'])
        try:
            if paths != self.sample_paths:
                self.footstep_samples = tuple(p.load_wav(str(self.root/file)) for file in paths)
                self.sample_paths, self.footstep_sample = paths, 0
        except OSError:
            # A path can exist but point to audio the mixer cannot decode.
            pass
        for sample in self.footstep_samples:
            sample.set_volume(round(foot['volume']*self.sfx_percent/100))
        for name, cue in audio['cues'].items():
            path = cue['file']
            if path != self.cue_paths.get(name):
                try:
                    setattr(self,name,p.load_wav(str(self.root/path)))
                    self.cue_paths[name] = path
                except OSError:
                    pass
            if sample := getattr(self,name):
                sample.set_volume(round(cue['volume']*self.sfx_percent/100))
        if self.roll:
            self.roll.set_volume(round(128*self.sfx_percent/100))

    def play_slash(self, contact):
        if self.swing:
            self.swing.play()
        if contact and self.hit:
            self.hit.play()

    def stop_music(self):
        if self.music_started:
            self.music.stop()
        self.music_started = self.music_paused = False

    def update_music(self, state):
        if not self.music:
            return
        if state in ('clear', 'failed'):
            self.stop_music()
        elif state in ('explore', 'puzzle', 'shifting'):
            if not self.music_started:
                self.music.repeat_play()
                self.music_started = True
            elif self.music_paused:
                self.music.resume()
            self.music_paused = False
        elif self.music_started and not self.music_paused:
            self.music.pause()
            self.music_paused = True

    def stop_rolling(self):
        if self.roll_channel >= 0:
            p.Mix_HaltChannel(self.roll_channel)
            # Restore the reusable channel's gain and centering for one-shots.
            p.Mix_Volume(self.roll_channel,128)
            p.Mix_SetPanning(self.roll_channel,255,255)
            self.roll_channel = -1

    def update_feedback(self, game):
        choice = game.shortcut_choice
        state = (game.puzzle_reserved_phase,choice.selected,game.puzzle_open,
                 choice.opened,game.connection.completed,game.state)
        before = self.feedback_state
        self.feedback_state = state
        if before is None:
            return
        sound = None
        if state[5] == 'clear' and before[5] != 'clear':
            sound = self.escape
        elif any(now and not old for now,old in zip(state[2:5],before[2:5])):
            sound = self.opened
        elif ((state[0] is not None and before[0] is None)
              or (state[1] is not None and before[1] is None)):
            sound = self.confirm
        if sound:
            sound.play()

    def update_rolling(self, game, kind):
        if kind != 'boulder' or game.boulder_room is None or self.roll is None:
            self.stop_rolling()
            return
        room = game.boulder_room
        stone = min(room.stones, key=lambda stone: math.hypot(stone.x-room.x, stone.z-room.z))
        distance = math.hypot(stone.x-room.x, stone.z-room.z)
        if self.roll_channel < 0 or not p.Mix_Playing(self.roll_channel):
            self.roll_channel = p.Mix_PlayChannel(-1, self.roll.wav, -1)
        if self.roll_channel >= 0:
            p.Mix_Volume(self.roll_channel, round(78/(1+distance*.3)))
            c,s = view_axes(room.yaw)
            right = (stone.x-room.x)*c-(stone.z-room.z)*s
            pan = right/max(1.,distance)
            p.Mix_SetPanning(self.roll_channel, round(255*(1-max(0., pan))),
                             round(255*(1+min(0., pan))))

    def play_footstep(self):
        if self.footstep_samples:
            self.footstep_samples[self.footstep_sample].play()
            self.footstep_sample = (self.footstep_sample+1) % len(self.footstep_samples)
        elif self.step:
            self.step.play()

    def update(self,game):
        if self.game is not game:
            self.stop_rolling()
            self.game = game
            self.previous_mode = None
            self.warning_played = False
            self.feedback_state = None
        kind = game.trap_kind if game.state == 'trap' else None
        mode = game.state, kind
        changed = self.previous_mode != mode
        if changed:
            self.step_index = int(game.trap_step_phase) if kind == 'blade' else -1
            self.whoosh_index = -1
        if not game.phase_warning:
            self.warning_played = False
        if game.phase_warning and not self.warning_played:
            self.warning_played = True
            # 시간대 예고는 칼날 근접 판정과 독립적으로 같은 효과음을 재사용한다.
            if self.blade:
                self.blade.play()
        if game.state == 'shifting' and changed and self.step:
            self.step.play()
        self.previous_mode = mode
        self.update_music(game.state)
        self.update_feedback(game)
        self.update_rolling(game, kind)
        index = -1
        in_path_room = game.state == 'path_room'
        if game.state == 'explore' or in_path_room:
            index = game.player.foot_contacts
        elif kind == 'boulder' and game.boulder_room is not None:
            index = int(game.boulder_room.step_phase)
        if not changed and index > self.walk_step_index:
            self.play_footstep()
        self.walk_step_index = index
        if kind != 'blade':
            return
        index=int(game.trap_step_phase)
        if index > self.step_index:
            self.play_footstep()
        self.step_index=index
        from .maze_model import TRAP_PLANES,TRAP_LENGTH
        near=[i for i,z in enumerate(TRAP_PLANES) if abs(z-game.trap_progress)*TRAP_LENGTH<.8]
        if near and near[0]!=self.whoosh_index:
            self.whoosh_index=near[0]
            if self.blade: self.blade.play()

    def close(self):
        self.stop_music()
        self.music = self.swing = self.hit = None
        self.stop_rolling()
        self.roll = None
        self.step=self.blade=None
        self.footstep_samples = ()
        self.confirm=self.opened=self.escape=None
