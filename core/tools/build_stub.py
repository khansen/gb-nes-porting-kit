#!/usr/bin/env python3
"""Package the empty NROM build stub; this does not certify game behavior."""
import argparse
from pathlib import Path
import struct
HEADER=bytes.fromhex('4e45531a020100000000000000000000')
def package(payload):
    if len(payload)!=32768+8192:raise ValueError('stub must emit one NROM PRG/CHR image')
    if any(not 0x8000<=address<=0xfff9 for address in struct.unpack('<HHH',payload[0x7ffa:0x8000])):
        raise ValueError('stub interrupt vectors must target PRG code')
    return HEADER+payload
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('payload',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args();a.output.write_bytes(package(a.payload.read_bytes()))
    print('Built empty hardware stub; behavioral acceptance is still required.')
