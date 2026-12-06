"""Tetris on the pinned original ROM, for comparison footage (docs/FOOTAGE.md).

Gameplay sessions run the original CPU exactly as the replay pilot does
(original_gameplay.py). The session's piece choices replace each accepted piece,
and gameplay updates are counted; these are the replay interface's
piece_choice and play_update events. Controller sessions run the ROM with
controller input only, with nothing injected.
"""
import original_gameplay
import sameboy_frames


class TetrisDriver:
    sources = [__file__, original_gameplay.__file__]

    def __init__(self, library, boot, rom, session):
        if session and session['kind'] == 'gameplay':
            self.game = original_gameplay.OriginalGameplay(library, boot, rom, session['choices'])
            self.cpu = self.game.cpu
        else:
            self.game = None
            self.cpu = sameboy_frames.DmgFrames(library, boot, rom)

    def advance(self, mask=0):
        return self.game.advance(mask) if self.game else self.cpu.advance(mask)

    def counts(self):
        if not self.game:
            return {}
        return {'piece_choice': len(self.game.events), 'play_update': len(self.game.updates)}

    def close(self):
        (self.game or self.cpu).close()
