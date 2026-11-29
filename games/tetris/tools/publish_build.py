"""Expose the selected build at the operator-facing output path."""
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parents[3]
def publish(root=ROOT):
    source=root/('games/tetris/reference/build/tetris.nes' if (root/'games/tetris/reference/tetris.asm').is_file() else 'build/stub/tetris.nes')
    target=root/'build/tetris.nes'
    target.parent.mkdir(parents=True,exist_ok=True)
    if source.resolve()!=target.resolve():shutil.copyfile(source,target)
    return target

if __name__=='__main__':publish()
