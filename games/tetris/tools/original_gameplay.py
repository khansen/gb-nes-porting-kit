"""Controller replay on the pinned original CPU, with semantic piece choices.

The only intervention is the CPU accumulator at the accepted-piece instruction.
No ROM patch, save state, game RAM read/write, RNG replacement or state dispatch.
Source boundary: https://github.com/kaspermeerts/tetris/blob/master/tetris.asm
(NextPiece.acceptPiece in the pinned DMG-TRA-1 image.)
"""
import ctypes as C
from sameboy_frames import DmgFrames

# Original-ROM encodings stay inside the source adapter. Public enum: I,O,T,J,L,S,Z.
SOURCE_PIECES = (8, 12, 24, 4, 0, 20, 16)
ACCEPTED_PIECE_PC = 0x2063
PLAY_UPDATE_PC = 0x1bce  # Normal gameplay state entry, including pause/line clears.


class OriginalGameplay:
    def __init__(self, library, boot, rom, choices):
        if not choices or any(type(p) is not int or not 0 <= p < 7 for p in choices):
            raise ValueError('piece tape must contain canonical identities')
        self.cpu = DmgFrames(library, boot, rom)
        self.choices = tuple(choices)
        self.frame = 0
        self.events = []
        self.updates = []
        self.error = None
        lib = self.cpu.library
        lib.GB_get_registers.argtypes = [C.c_void_p]
        lib.GB_get_registers.restype = C.POINTER(C.c_uint16)
        self.registers = lib.GB_get_registers(self.cpu.instance)
        lib.GB_set_read_memory_callback.argtypes = [C.c_void_p, C.c_void_p]
        lib.GB_set_read_memory_callback.restype = None
        self.callback = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint16, C.c_uint8)(self._read)
        lib.GB_set_read_memory_callback(self.cpu.instance, self.callback)

    def _read(self, _, address, value):
        # SameBoy increments PC before the opcode-fetch callback. Exclude data
        # reads of the same address. Preserve the fetched instruction and flags.
        if address == PLAY_UPDATE_PC and self.registers[5] == address+1:
            self.updates.append(self.frame)
        if address == ACCEPTED_PIECE_PC and self.registers[5] == address+1:
            try:
                if value != 0xe0 or self.registers[0] >> 8 not in SOURCE_PIECES:
                    raise ValueError('original accepted-piece boundary disagrees with pinned ROM')
                choice = self.choices[len(self.events) % len(self.choices)]
                self.registers[0] = (SOURCE_PIECES[choice] << 8) | (self.registers[0] & 255)
                self.events.append({'frame': self.frame, 'piece': choice})
            except Exception as error:
                self.error = error  # ctypes callbacks must not swallow failures
        return value

    def advance(self, mask=0):
        self.frame += 1
        picture = self.cpu.advance(mask)
        if self.error:
            raise ValueError(str(self.error))
        return picture

    def start(self):
        for _ in range(650):
            title = self.advance()
        for tick in range(1, 131):
            self.advance(128 if tick in (50, 90, 130) else 0)
        for _ in range(40):
            if self.updates:
                break
            self.advance()
        if len(self.events) != 3 or len(self.updates) != 1:
            raise ValueError('source did not initialize the three-choice gameplay pipeline')
        for _ in range(6):
            anchor = self.advance()
        return title, anchor

    def close(self):
        self.cpu.close()


def movement_tape():
    actions = {10: 1, 20: 16, 30: 2, 40: 32, 60: 16, 80: 16,
               100: 32, 120: 2, 140: 16, 160: 1, 180: 32}
    return [1 if 200 <= t < 220 else actions.get(t, 0) for t in range(240)]


def pause_lock_tape():
    actions = {10: 1, 20: 16, 30: 2, 40: 32, 90: 128,
               110: 64, 130: 64, 150: 128}
    return [8 if 50 <= t < 80 or 180 <= t < 240 else actions.get(t, 0) for t in range(400)]


# Start pulses straddle a lock, the post-clear spawn, and a settled line count.
# Ticks are measured from the published replay anchor, not a target RAM state.
CLEAR_PAUSES = {
    'line-clear': (),
    'line-clear-pause': (400, 412),
    'lock-pause': (292, 304),
    'unpause-lock': (289, 301),
    'spawn-pause': (381, 393),
}


def record_case(source, name, emit):
    """Record fixed inputs or a source-only bounded controller construction."""
    elapsed = 0
    def tick(mask):
        nonlocal elapsed
        elapsed += 1
        if elapsed in CLEAR_PAUSES.get(name, ()):
            mask |= 128
        picture = source.advance(mask)
        emit(mask, picture, len(source.events), len(source.updates))
    if name.startswith('movement-'):
        for mask in movement_tape():
            tick(mask)
    elif name in ('pause-lock', 'pause-lock-mixed'):
        for mask in pause_lock_tape():
            tick(mask)
    elif name in CLEAR_PAUSES:
        # Five O pieces, positioned by ordinary taps, fill two bottom rows.
        # Decide when to release Down from SOURCE choice events only. The NES
        # receives the resulting immutable tape, never adaptive controller input.
        for column in (0, 2, 4, 6, 8):
            for _ in range(5):
                tick(0)
            for _ in range(abs(column-4)):
                tick(2 if column < 4 else 1)
                tick(0)
            count = len(source.events)
            for _ in range(240):
                tick(8)
                if len(source.events) != count:
                    break
            else:
                raise ValueError('source did not lock and spawn within bounded drop')
        for _ in range(100):
            tick(0)
    else:
        raise ValueError('unknown replay case: '+name)
