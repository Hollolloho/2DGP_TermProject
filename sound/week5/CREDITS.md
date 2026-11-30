# Week 5 game feedback sounds

Retrieved 2026-11-30. These three recordings are offered under CC0 1.0,
which permits modification and redistribution in personal and commercial games.
No purchase or paid account was used. Attribution is retained voluntarily.

| Game file | Original file / author | Original source |
| --- | --- | --- |
| `confirm.wav` | `Audio/metalLatch.ogg`, Kenney Vleugels | [RPG Audio](https://kenney.nl/assets/rpg-audio) |
| `gate_open.wav` | `stone_door.ogg`, bonebrah | [Stone Door](https://opengameart.org/content/stone-door) · [original recording](https://opengameart.org/sites/default/files/stone_door.ogg) |
| `escape.wav` | `Audio/confirmation_003.ogg`, Kenney | [Interface Sounds](https://kenney.nl/assets/interface-sounds) |

The two Kenney packs include their original notices here as
`Kenney-rpg-License.txt` and `Kenney-interface-License.txt`.
The Stone Door author's page explicitly selects CC0; it describes a shorter,
deeper adaptation of another CC0 stone recording.
The common license text is included as `CC0-1.0.txt`, from
https://raw.githubusercontent.com/creativecommons/cc-legal-tools-data/main/COPYING.

Conversion: SDL_mixer decoded the OGG recordings to signed 16-bit PCM;
SDL_AudioCVT converted to mono 22050 Hz. Peak normalization used a target of
6553/32768, followed by 110-sample (about 5 ms) endpoint fades. No sections
were rearranged or replaced with synthesis. Normalization multipliers were
0.200183 (`confirm`), 1.348354 (`gate_open`), and 0.224141 (`escape`).
Playback chunk volumes are 48, 30, and 34 respectively on SDL_mixer's 0–128 scale.

Original OGG SHA-256:

- `metalLatch.ogg`: `ba9ba60b172b3ebc131a940f25793cd2e207aca7af73dc80d637277f060f1708`
- `stone_door.ogg`: `97e05a01ba45c324094f0f51a5094dc23fbb6f915db6c39154d9cac34939149c`
- `confirmation_003.ogg`: `3091bf0be0497f825769ee0733ca7bdc3bcd59bd6c6e8f2ba8f93d580ff38022`

The existing `../stone_step.wav`, `../blade_pass.wav`, and runtime stone-rumble
generator are preserved; this notice does not relicense those existing sounds.

The original `footstep_concrete_000.ogg`, `footstep_concrete_001.ogg` and
`footstep_concrete_003.ogg` recordings are by Kenney and licensed under CC0 1.0.
They are from [Impact Sounds](https://kenney.nl/assets/impact-sounds), retrieved
unmodified from the [CC0 Sounds mirror](https://cc0-sounds.exi.software/download/kenney_impactsounds/).
