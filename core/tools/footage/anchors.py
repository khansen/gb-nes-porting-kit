"""Screen anchors: where a Game Boy picture first appears on each machine, found after capture.

A session may define {"name": {"screen": {"gb_frame": N}, "after": "<anchor>"}}.
On each machine the anchor is the first frame after `after` whose game area
equals Game Boy frame N, compared as game shades. On a screen that stays still,
that is where the screen begins, not frame N itself.
"""
from footage.files import SetupError
from footage.media import gb_shades, nes_frames


def resolve(game, s, nes_take, gb_take, nes_capture, gb_capture, shade):
    """Every anchor on each machine: those found during capture, then the session's screen anchors."""
    found = {'nes': dict(nes_capture['anchors']), 'gb': dict(gb_capture['anchors'])}
    definitions = s.get('anchors', {})
    if not definitions:
        return found
    import numpy as np
    gb_pics = gb_shades(gb_take / 'shades')
    rows, cols = game.lcd
    for name, spec in definitions.items():
        n, after = spec['screen']['gb_frame'], spec['after']
        if not 1 <= n <= len(gb_pics):
            raise SetupError(f"{s['name']}: anchor {name} uses Game Boy frame {n}, outside the take")
        target = np.array(gb_pics[n - 1])
        for machine in ('gb', 'nes'):
            if after not in found[machine]:
                raise SetupError(f"{s['name']}: anchor {name} follows {after!r}, which is not resolved")
            begin = found[machine][after] + 1
            if machine == 'gb':
                frame = next((f for f in range(begin, len(gb_pics) + 1) if np.array_equal(gb_pics[f - 1], target)), None)
            else:
                frame = next((f for f, rgb in nes_frames(nes_take / 'frames.gd.zst', begin)
                              if np.array_equal(shade(rgb[rows, cols]), target)), None)
            if frame is None:
                raise SetupError(f"{s['name']}: no {machine.upper()} frame after {after} shows Game Boy frame {n} "
                                 f"(anchor {name})")
            found[machine][name] = frame
    return found
