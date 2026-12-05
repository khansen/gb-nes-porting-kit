"""NES target profiles declared in pack.json and the cartridge headers they imply.

See docs/TARGETS.md. A profile describes hardware only: mapper, ROM sizes and
cartridge RAM. It says nothing about how an implementation uses them.
"""
import struct

KIB = 1024
HEADER_BYTES = 16
MAGIC = b'NES\x1a'
MIRRORING = 0x01  # Header byte 6, bit 0: chosen by the candidate.
CHR_RAM_BYTES = 8*KIB
CARTRIDGE_RAM_BYTES = 8*KIB
TARGET_KEYS = ('region', 'mapper', 'prg_bytes', 'chr_rom_bytes', 'chr_ram_bytes',
               'cartridge_ram_bytes', 'cartridge_ram_battery')


def _powers(low, high):
    return tuple(low*KIB << shift for shift in range((high//low).bit_length()))


# Supported mapper profiles. iNES 1.0 cannot reliably declare cartridge RAM or
# CHR-RAM, so banked mappers use NES 2.0. `reset` is the lowest CPU address of
# the window that holds the last PRG-ROM bank.
MAPPERS = {
    0: dict(name='NROM', nes2=False, prg=(16*KIB, 32*KIB), chr_rom=(8*KIB,),
            chr_ram=False, cartridge_ram=False, reset=0x8000),
    1: dict(name='MMC1', nes2=True, prg=_powers(32, 256), chr_rom=_powers(8, 128),
            chr_ram=True, cartridge_ram=True, reset=0xc000),
    4: dict(name='MMC3', nes2=True, prg=_powers(32, 512), chr_rom=_powers(8, 256),
            chr_ram=True, cartridge_ram=True, reset=0xe000),
}
EXPANSION_DEVICES = (0x00, 0x01)  # NES 2.0 byte 15: unspecified or standard controllers.

INES_FIELDS = ('identification',)*4 + ('PRG-ROM size', 'CHR-ROM size',
               'flags 6: mapper, battery, trainer and four-screen bits',
               'flags 7: mapper, header format and console type') + ('unused',)*8
NES2_FIELDS = INES_FIELDS[:8] + ('mapper MSB and submapper', 'ROM size MSB', 'PRG-RAM size',
                                 'CHR-RAM size', 'CPU/PPU timing', 'console type',
                                 'miscellaneous ROMs', 'default expansion device')


def _kib(sizes):
    names = [str(size//KIB) for size in sizes]
    return (', '.join(names[:-1])+' or ' if len(names) > 1 else '')+names[-1]+' KiB'


def validate_target(target):
    """Return the mapper profile of a supported target declaration."""
    if not isinstance(target, dict) or set(target) != set(TARGET_KEYS):
        raise ValueError('target requires exactly '+', '.join(TARGET_KEYS))
    if target['region'] != 'NTSC':
        raise ValueError('target region must be NTSC')
    for key in TARGET_KEYS[1:-1]:
        if type(target[key]) is not int:
            raise ValueError('target '+key+' must be an integer')
    if type(target['cartridge_ram_battery']) is not bool:
        raise ValueError('target cartridge_ram_battery must be true or false')
    profile = MAPPERS.get(target['mapper'])
    if profile is None:
        raise ValueError('target mapper must be 0 (NROM), 1 (MMC1) or 4 (MMC3)')
    name = profile['name']
    if target['prg_bytes'] not in profile['prg']:
        raise ValueError(name+' PRG-ROM must be '+_kib(profile['prg']))
    chr_rom, chr_ram = target['chr_rom_bytes'], target['chr_ram_bytes']
    if not ((chr_rom in profile['chr_rom'] and chr_ram == 0)
            or (profile['chr_ram'] and chr_rom == 0 and chr_ram == CHR_RAM_BYTES)):
        raise ValueError(name+' needs CHR-ROM of '+_kib(profile['chr_rom'])
                         + (' or 8 KiB CHR-RAM, not both' if profile['chr_ram'] else ' and no CHR-RAM'))
    ram = target['cartridge_ram_bytes']
    if ram not in ((0, CARTRIDGE_RAM_BYTES) if profile['cartridge_ram'] else (0,)):
        raise ValueError(name+' cartridge RAM must be '
                         + ('0 or 8192 bytes' if profile['cartridge_ram'] else '0 bytes'))
    if target['cartridge_ram_battery'] and not ram:
        raise ValueError('a cartridge RAM battery requires cartridge RAM')
    return profile


def _shift(size):
    """NES 2.0 RAM size field: 64 << shift bytes, zero for none."""
    return (size//64).bit_length()-1 if size else 0


def header(target, mirroring=0):
    """The 16-byte header a candidate for this target must carry."""
    profile = validate_target(target)
    if type(mirroring) is not int or mirroring not in (0, 1):
        raise ValueError('header mirroring bit must be 0 or 1')
    mapper, battery = target['mapper'], target['cartridge_ram_battery']
    data = bytearray(HEADER_BYTES)
    data[:4] = MAGIC
    data[4] = target['prg_bytes']//(16*KIB)
    data[5] = target['chr_rom_bytes']//(8*KIB)
    data[6] = (mapper & 0x0f) << 4 | (0x02 if battery else 0) | mirroring
    if profile['nes2']:
        data[7] = mapper & 0xf0 | 0x08
        ram = _shift(target['cartridge_ram_bytes'])
        data[10] = ram << 4 if battery else ram
        data[11] = _shift(target['chr_ram_bytes'])
        data[15] = 0x01  # Standard NES controllers.
    return bytes(data)


def vectors(image, target):
    """NMI, reset and IRQ vectors: the last six bytes of the final PRG-ROM bank."""
    end = HEADER_BYTES+target['prg_bytes']
    return struct.unpack('<HHH', image[end-6:end])


def check_vectors(image, target):
    """Reject vectors outside PRG-ROM code, or a reset vector outside the last bank."""
    profile = validate_target(target)
    nmi, reset, irq = vectors(image, target)
    if any(not 0x8000 <= vector <= 0xfff9 for vector in (nmi, reset, irq)):
        raise ValueError('interrupt/reset vector is outside PRG-ROM code at $8000-$FFF9')
    if reset < profile['reset']:
        raise ValueError(f'{profile["name"]} reset vector must be in ${profile["reset"]:04X}-$FFF9, '
                         'where the last PRG-ROM bank is mapped')


def check_image(image, target):
    """Reject an iNES image that does not match the target, before emulation."""
    profile = validate_target(target)
    if len(image) < HEADER_BYTES or image[:4] != MAGIC:
        raise ValueError('candidate is not an iNES ROM')
    expected = bytearray(header(target, image[6] & MIRRORING))
    if profile['nes2'] and image[15] in EXPANSION_DEVICES:
        expected[15] = image[15]
    fields = NES2_FIELDS if profile['nes2'] else INES_FIELDS
    for index, (actual, wanted) in enumerate(zip(image[:HEADER_BYTES], expected)):
        if actual != wanted:
            allowed = (' or '.join(f'${value:02X}' for value in EXPANSION_DEVICES)
                       if profile['nes2'] and index == 15 else f'${wanted:02X}')
            raise ValueError(f'candidate header byte {index} ({fields[index]}) is ${actual:02X}; '
                             f'the {profile["name"]} target requires {allowed} (docs/TARGETS.md)')
    if len(image) != HEADER_BYTES+target['prg_bytes']+target['chr_rom_bytes']:
        raise ValueError('candidate has truncated or extra ROM bytes')
    check_vectors(image, target)
