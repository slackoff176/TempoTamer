# Demo files

Run `python tests/make_synthetic.py examples` to create a drifting demo song here:
`song_tempo_map.mid`, `song_grid_63.mid`, `song_grid_66.mid` and `drums.wav`.

Try MIDI beat correction on it:

```bash
suno2daw inspect examples/song_tempo_map.mid
suno2daw grid examples/song_tempo_map.mid --preview
```
