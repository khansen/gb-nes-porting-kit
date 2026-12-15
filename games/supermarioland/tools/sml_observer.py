"""Read-only execution and picture observer for the pinned DMG revision."""
import ctypes

from sameboy_frames import DmgFrames


class PlayClock:
    """Count play dispatches and the pause bypass, once per accepted poll."""

    def __init__(self):
        self.steps = self.pauses = 0
        self.play = self.pending = self.poll = self.dispatch = False

    def fetch(self, pc):
        if pc == 0x0226:
            self.pending, self.poll, self.dispatch = True, False, False
        elif self.pending:
            if pc == 0x07DA:
                self.poll = True
            elif pc == 0x0293:
                self.dispatch = True
            elif pc in (0x0627, 0x2376) and self.dispatch:
                self.steps += 1
                self.play = True
                self.pending = False
            elif pc == 0x0296:
                # Pause bypasses dispatch. Subsequent HALTs in this interval are idle.
                if self.play and self.poll and not self.dispatch:
                    self.steps += 1
                    self.pauses += 1
                else:
                    self.play = False
                self.pending = False


class Original:
    """Also implements the core footage driver contract."""

    sources = [__file__]

    def __init__(self, library, boot, rom, session):
        self.cpu = DmgFrames(library, boot, rom)
        self.clock = PlayClock()
        self.failed = None
        if session and session['kind'] == 'gameplay':
            try:
                execute = self.cpu.library.GB_set_execution_callback
                execute.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
                execute.restype = None
                signature = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint16,
                                            ctypes.c_uint8)
                self.callback = signature(self._observe)
                execute(self.cpu.instance, self.callback)
            except BaseException:
                self.close()
                raise

    def _observe(self, _, pc, unused):
        try:
            self.clock.fetch(pc)
        except Exception as error:
            self.failed = error

    def counts(self):
        return {"play_update": self.clock.steps}

    def advance(self, mask=0):
        picture = self.cpu.advance(mask)
        if self.failed:
            raise self.failed
        return picture

    def close(self):
        self.cpu.close()


def advance_mask(buttons, frame):
    return next((mask for start, duration, mask in buttons
                 if start <= frame < start + duration), 0)


def record(folder, library, boot, rom, case, rects, colors):
    play = 'after_entry' in case
    source = Original(library, boot, rom, {'kind': 'gameplay' if play else 'controller'})
    translate = bytes.maketrans(bytes(range(4)), bytes(colors))
    frame, entry = 0, None
    end = case.get('frames', 452)
    try:
        with (folder / 'samples.tsv').open('w') as rows, (folder / 'pixels.bin').open('wb') as out:
            while frame < end:
                frame += 1
                if play and entry is None:
                    mask = 128 if 420 <= frame <= 422 else 0
                else:
                    mask = advance_mask(case['buttons'], frame - (entry or 0))
                before = source.clock.steps
                picture = source.advance(mask)
                count = source.clock.steps - before
                if count and entry is None:
                    entry = frame
                    end = entry + case['after_entry']
                rows.write(f'{frame}\t{mask}\t{count}\t0\n')
                if play and not entry:
                    continue
                for x, y, w, h, _, _ in rects.values():
                    crop = b''.join(picture[i:i+w] for i in range(160*y+x, 160*(y+h)+x, 160))
                    out.write(crop.translate(translate))
        return {'frames': frame, 'entry': entry, 'polls': source.clock.steps,
                'paused': source.clock.pauses}
    finally:
        source.close()
