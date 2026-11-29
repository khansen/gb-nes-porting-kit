"""Controller-to-frame adapter using only SameBoy's public hardware API.

No game memory reads, ROM patching, save-state injection or game-specific offsets.
The tested library version and setup are documented in docs/TESTING.md.
"""
import ctypes as C
from pathlib import Path
from check_sameboy import check as load_library


class DmgFrames:
    def __init__(self, library, boot, rom):
        self.library = load_library(library)
        signatures = {
            'alloc': (C.c_void_p, []), 'init': (C.c_void_p, [C.c_void_p, C.c_int]),
            'dealloc': (None, [C.c_void_p]),
            'load_rom': (C.c_int, [C.c_void_p, C.c_char_p]),
            'load_boot_rom': (C.c_int, [C.c_void_p, C.c_char_p]),
            'set_pixels_output': (None, [C.c_void_p, C.c_void_p]),
            'set_palette': (None, [C.c_void_p, C.c_void_p]),
            'set_rgb_encode_callback': (None, [C.c_void_p, C.c_void_p]),
            'set_turbo_mode': (None, [C.c_void_p, C.c_bool, C.c_bool]),
            'set_emulate_joypad_bouncing': (None, [C.c_void_p, C.c_bool]),
            'set_key_mask': (None, [C.c_void_p, C.c_int]),
            'run_frame': (C.c_uint64, [C.c_void_p]), 'random_seed': (None, [C.c_uint64]),
        }
        for name, (result, args) in signatures.items():
            fn = getattr(self.library, 'GB_'+name)
            fn.restype, fn.argtypes = result, args
        self.library.GB_random_seed(0)
        allocation = self.library.GB_alloc()
        if not allocation:
            raise ValueError('SameBoy allocation failed')
        self.instance = self.library.GB_init(allocation, 2)  # public enum: DMG-B
        if not self.instance:
            self.library.GB_dealloc(allocation)
            raise ValueError('SameBoy initialization failed')
        try:
            self.pixels = (C.c_uint32*(160*144))()
            # Hardware DMG shades: white=0 ... black=3. Palette is black first.
            self.palette = (C.c_uint8*15)(3,3,3,2,2,2,1,1,1,0,0,0,0,0,0)
            self.rgb = C.CFUNCTYPE(C.c_uint32,C.c_void_p,C.c_uint8,C.c_uint8,C.c_uint8)(lambda _,r,g,b:r)
            lib = self.library
            lib.GB_set_pixels_output(self.instance,self.pixels)
            lib.GB_set_palette(self.instance,self.palette)
            lib.GB_set_rgb_encode_callback(self.instance,self.rgb)
            lib.GB_set_turbo_mode(self.instance,True,True)
            lib.GB_set_emulate_joypad_bouncing(self.instance,False)
            if lib.GB_load_boot_rom(self.instance,str(Path(boot).resolve()).encode()):
                raise ValueError('SameBoy could not load boot ROM')
            if lib.GB_load_rom(self.instance,str(Path(rom).resolve()).encode()):
                raise ValueError('SameBoy could not load original ROM')
        except BaseException:
            self.close()
            raise

    def advance(self, mask=0):
        self.library.GB_set_key_mask(self.instance,mask)
        self.library.GB_run_frame(self.instance)
        return self.picture()

    def picture(self):
        return bytes(int(value) for value in self.pixels)

    def close(self):
        if self.instance:
            self.library.GB_dealloc(self.instance)
            self.instance = None
