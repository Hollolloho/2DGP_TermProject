"""방 종류 전환·발걸음·칼날 근접음과 공통 시간대 예고음의 재생 호출 검사."""
from pathlib import Path
import math
from unittest.mock import Mock, call, patch

import pico2d.pico2d as p
from SourceCode.game_audio import Audio
from SourceCode.maze_model import Game, TRAP_PLANES


class SoundCount:
    def __init__(self):
        self.calls = 0

    def play(self):
        self.calls += 1


def run():
    with patch.object(p, 'audio_on', False):
        audio = Audio(Path(__file__).resolve().parents[1])
    step, shared_sample = SoundCount(), SoundCount()
    audio.step, audio.blade = step, shared_sample
    game = Game(117)
    assert game.trap_kind == 'blade'
    audio.update(game)
    game.player.x, game.player.y = game.trap_cell[0]+.5, game.trap_cell[1]+.5
    game.interact()
    assert game.state == 'trap' and game.trap_kind == 'blade'
    audio.update(game)
    assert step.calls == shared_sample.calls == 0
    game.trap_step_phase = 1.01
    game.trap_progress = TRAP_PLANES[0]
    for _ in range(4):
        audio.update(game)
    assert step.calls == shared_sample.calls == 1
    assert audio.whoosh_index == 0

    # 방 연결 전에도 같은 Game의 종류 메타데이터를 바꿔 오디오 경계를 검사한다.
    game.trap_kind = 'boulder'
    game.trap_step_phase = 10.
    audio.update(game)
    assert audio.step_index == audio.whoosh_index == -1
    for index, plane in enumerate(TRAP_PLANES):
        game.trap_progress, game.trap_step_phase = plane, 20.+index
        audio.update(game)
    assert step.calls == shared_sample.calls == 1, 'boulder emitted blade/stride sounds'

    # 동일한 blade_pass.wav라도 공통 시간대 예고는 한 번 재생해야 한다.
    game.phase_warning = True
    for _ in range(4):
        audio.update(game)
    assert shared_sample.calls == 2 and audio.whoosh_index == -1
    assert step.calls == 1
    game.trap_kind = 'blade'
    game.trap_progress, game.trap_step_phase = TRAP_PLANES[0], 30.
    for _ in range(4):
        audio.update(game)
    assert shared_sample.calls == 3, 'blade re-entry must reset proximity, not replay phase warning'
    assert step.calls == 1 and audio.step_index == 30
    game.trap_step_phase += 1.01
    game.trap_progress = TRAP_PLANES[2]
    audio.update(game)
    assert step.calls == 2 and shared_sample.calls == 4
    print('PASS: blade -> boulder -> blade resets stride/proximity; same sample keeps warning and blade events separate.')

    game.trap_kind = 'boulder'
    audio.update(game)
    assert audio.step_index == audio.whoosh_index == -1
    game.phase_warning = False
    audio.update(game)
    game.phase_warning = True
    for _ in range(3):
        audio.update(game)
    assert shared_sample.calls == 5 and step.calls == 2
    game.start_shift()
    for _ in range(3):
        audio.update(game)
    assert step.calls == 3 and shared_sample.calls == 5
    assert audio.step_index == audio.whoosh_index == -1

    fresh = Game(117, 1)
    audio.update(fresh)
    assert not audio.warning_played and audio.step_index == audio.whoosh_index == -1
    fresh.player.x, fresh.player.y = fresh.trap_cell[0]+.5, fresh.trap_cell[1]+.5
    fresh.interact()
    fresh.trap_progress = TRAP_PLANES[0]
    fresh.phase_warning = True
    for _ in range(4):
        audio.update(fresh)
    assert step.calls == 3 and shared_sample.calls == 7, 'new game must emit warning and blade entry once each'
    fresh.return_from_trap()
    audio.update(fresh)
    assert audio.step_index == audio.whoosh_index == -1
    fresh.trap_kind = 'boulder'
    fresh.interact()
    assert fresh.trap_kind == 'blade', 'normal A entry must select blade after a different room'
    audio.update(fresh)
    assert step.calls == 3 and shared_sample.calls == 7
    audio.swing, audio.hit = SoundCount(), SoundCount()
    audio.play_slash(False)
    audio.play_slash(True)
    assert audio.swing.calls == 2 and audio.hit.calls == 1
    audio.music = Mock()
    for state in ('explore','explore','puzzle','shifting','trap','trap','path_room','explore','clear','clear'):
        audio.update_music(state)
    assert audio.music.mock_calls == [call.repeat_play(),call.pause(),call.resume(),call.stop()]
    audio.close()
    fresh.trap_progress = TRAP_PLANES[1]
    fresh.trap_step_phase = 10.
    audio.update(fresh)
    assert audio.step is audio.blade is None
    print('PASS: repeated warnings, shifting sound, new game, normal A entry and muted audio preserve event boundaries.')

    with patch.object(p,'audio_on',False):
        audio = Audio(Path(__file__).resolve().parents[1])
    audio.step, audio.confirm, audio.opened, audio.escape = (SoundCount() for _ in range(4))
    g = Game(117,test_course=True)
    audio.update(g)
    clip = {'cycle_distance_px':32,'frames':[None]*16,
            'step_events':[{'frame':6},{'frame':14}], 'phase_offset_frames':1}
    g.player_clips['walk-se'] = clip
    g.animate_movement(9.99/math.hypot(32,16),0)
    audio.update(g)
    assert audio.step.calls == 0
    g.animate_movement(.02/math.hypot(32,16),0)
    for _ in range(3):audio.update(g)
    assert audio.step.calls == 1
    g.player.x += .1  # Position changes/landings are not footsteps.
    audio.update(g)
    assert audio.step.calls == 1
    half_cycle = 16/math.hypot(32,16)
    g.time += .25
    g.animate_movement(half_cycle,0)
    audio.update(g)
    assert g.player.foot_contacts == 2 and audio.step.calls == 2
    g.time += .25
    audio.update(g)
    assert audio.step.calls == 2, 'a planted foot must not replay'
    g.animate_movement(half_cycle,0)
    audio.update(g)
    assert g.player.foot_contacts == 3 and audio.step.calls == 3
    contacts = g.player.foot_contacts
    g.time += .1
    g.animate_movement(24/math.hypot(32,16),0,running=True)
    audio.update(g)
    assert g.player.foot_contacts > contacts and audio.step.calls == 4
    g.puzzle_reserved_phase = g.next_phase
    for _ in range(3):audio.update(g)
    assert audio.confirm.calls == 1 and audio.opened.calls == 0
    g.puzzle_open,g.puzzle_reserved_phase = True,None
    for _ in range(3):audio.update(g)
    assert audio.opened.calls == 1
    assert g.shortcut_choice.select(0)
    audio.update(g)
    assert audio.confirm.calls == 1, 'preview must stay silent'
    assert g.shortcut_choice.confirm(g.next_phase)
    for _ in range(3):audio.update(g)
    assert audio.confirm.calls == 2
    g.shortcut_choice.apply_phase(g.next_phase)
    for _ in range(3):audio.update(g)
    assert audio.opened.calls == 2
    with patch.object(g.connection,'completed',True):
        for _ in range(3):audio.update(g)
        assert audio.opened.calls == 3
    audio.update(g)
    assert audio.opened.calls == 3, 'slab disconnect does not replay success'
    g.state = 'clear'
    for _ in range(3):audio.update(g)
    assert audio.escape.calls == 1
    g.state = 'failed'
    audio.update(g)
    assert audio.escape.calls == 1
    fresh = Game(117,test_course=True)
    audio.update(fresh)
    fresh.player.x,fresh.player.y = fresh.boulder_entry[0]+.5,fresh.boulder_entry[1]+.5
    fresh.interact()
    audio.update(fresh)
    fresh.boulder_room.step_phase = 1.01
    for _ in range(3):audio.update(fresh)
    assert audio.step.calls == 5
    assert audio.confirm.calls == 2 and audio.opened.calls == 3 and audio.escape.calls == 1
    audio.roll_channel = 3
    with (patch.object(p,'Mix_HaltChannel') as halt,patch.object(p,'Mix_Volume') as volume,
          patch.object(p,'Mix_SetPanning') as pan):
        audio.stop_rolling()
        audio.stop_rolling()
        halt.assert_called_once_with(3)
        volume.assert_called_once_with(3,128)
        pan.assert_called_once_with(3,255,255)
    audio.close()
    assert audio.confirm is audio.opened is audio.escape is None
    print('PASS: walking and sprint preserve authored contact cues; confirmation/opening/escape once, preview/failure/restart silence; owned rolling channel reset on release.')


if __name__ == '__main__':
    run()
