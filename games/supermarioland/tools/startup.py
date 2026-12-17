"""Compare title output on both FCEUX cores with an independently rendered DMG frame."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

PACK = Path(__file__).resolve().parents[1]
TOOLS = PACK.parents[1] / "core/tools"
sys.path.insert(0, str(TOOLS))
from fceux_process import NTSC_VBLANK, run
from hardware_interface import digest, load_binding
from rom_input import rom_path
from sameboy_frames import DmgFrames
from sameboy_input import boot_path, library_path


def title(library, boot, original, rules):
    anchor = rules["source_frame"]
    gb = DmgFrames(library, boot, original)
    try:
        for _ in range(anchor):
            image = gb.advance()
        if set(image) != set(range(4)):
            raise ValueError("expected a four-shade source title")
        for n in range(1, rules["stable_frames"] + 1):
            if gb.advance() != image:
                raise ValueError(f"source title changed at frame {anchor + n}")
        return image
    finally:
        gb.close()


def compose(image, viewport, rules):
    if viewport != dict(x=48, y=48, width=160, height=144):
        raise ValueError("startup requires the centered DMG viewport")
    if len(image) != 160 * 144 or max(image) > 3:
        raise ValueError("invalid DMG frame")
    colors = rules["nes_colors"]
    border = b"".join(bytes([color]) * rows for rows, color in rules["bezel_outside_in"])
    if len(border) != 48 or len(colors) != 4 or len(set(colors)) != 4:
        raise ValueError("invalid framing or colors")
    top = b"".join(bytes([color]) * 256 for color in border)
    picture = bytearray(top)

    def strip(indices):
        if len(indices) != 6 or any(i not in range(20) for i in indices):
            raise ValueError("extension must select six source columns")
        return b"".join(row[i * 8:i * 8 + 8] for i in indices)

    for y in range(144):
        row = bytes(colors[shade] for shade in image[y * 160:(y + 1) * 160])
        if y // 8 == rules["side_row"]:
            left, right = strip(rules["left_tiles"]), strip(rules["right_tiles"])
        else:
            left, right = row[:8] * 6, row[-8:] * 6
        picture.extend(left + row + right)
    picture.extend(top[::-1])
    return bytes(picture)


def check_receipts(trace, rules):
    boots = [f"power-{seed}" for seed in rules["power_seeds"]] + ["reset"]
    guards = ["missing rendering disable before VRAM", "missing MMC3 IRQ disable before VRAM",
              "visible VRAM write", "unsafe OAM DMA", "cartridge RAM read", "cartridge RAM write"]
    faults = ["center 128,96", "left 47,122", "right 208,122", "top 73,42", "bottom 160,198"]
    poisoned = ["2146", "2546", "2946", "2d46", "3f01", "3f09"]
    if ([line.split(" ")[1] for line in trace if line.startswith("PASS ")] != boots or
            [line[7:] for line in trace if line.startswith("REJECT ")] != guards + faults or
            [line.split(" ")[1] for line in trace if line.startswith("POISON ")] != poisoned or
            trace[-1:] != ["COMPLETE"]):
        raise ValueError("incomplete or duplicate startup evidence")


def exercise(directory, executable, candidate, core, rules, picture):
    location = directory / f"ppu{core}"
    location.mkdir()
    (location / "expected.bin").write_bytes(picture)
    params = [core, rules["search_frames"], rules["hold_frames"], *rules["power_seeds"]]
    if len(params) != 5 or params[3] == params[4] or any(type(x) is not int for x in params):
        raise ValueError("expected two distinct power seeds and integer frame counts")
    (location / "settings.lua").write_text("return " + ", ".join(map(str, params)) + "\n")
    result = run(executable, candidate, PACK / "tests/startup.lua", location, core=core)
    check_receipts(result["trace"], rules)
    if digest(location / "candidate.nes") != digest(candidate):
        raise ValueError("candidate changed during capture")
    return result


def evaluate(options):
    pack_file = PACK / "pack.json"
    pack = json.loads(pack_file.read_text())
    checkpoints = PACK / pack["checkpoints"]
    rules = json.loads(checkpoints.read_text())
    candidate = load_binding(options.binding, pack)
    original = rom_path(options.gb_rom)
    identity = pack["source"]
    if original.stat().st_size != identity["bytes"] or digest(original) != identity["sha256"]:
        raise ValueError("wrong original ROM size or SHA-256")
    library, boot = library_path(), boot_path()
    executable = shutil.which(options.fceux)
    if executable is None:
        raise ValueError("FCEUX executable not found")
    paths = [NTSC_VBLANK, pack_file, checkpoints, options.binding, candidate, original, library, boot,
             Path(executable), Path(__file__), PACK / "tests/startup.lua"]
    paths.extend(TOOLS / (name + ".py") for name in (
        "fceux_process", "sameboy_frames", "sameboy_input", "rom_input",
        "check_sameboy", "hardware_interface", "nes_target"))
    hashes = {str(path.resolve()): digest(path) for path in paths}
    options.output.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="startup-", dir=options.output)).resolve()
    print(f"Startup only. Evidence in {directory}", flush=True)
    report = {"pack": pack["id"], "scope": "startup", "status": "failed",
              "interface": "hardware/0", "command": [sys.executable, *sys.argv],
              "cwd": str(Path.cwd()), "pacing": "maximum",
              "inputs_sha256": hashes, "cores": []}
    try:
        source = title(library, boot, original, rules)
        picture = compose(source, pack["viewport"], rules)
        report["source_title_sha256"] = hashlib.sha256(source).hexdigest()
        report["expected_sha256"] = hashlib.sha256(picture).hexdigest()
        for core in (0, 1):
            entry = {"core": core, "status": "failed"}
            report["cores"].append(entry)
            try:
                entry.update(exercise(directory, executable, candidate, core, rules, picture))
                entry["status"] = "passed"
            except (OSError, ValueError) as error:
                entry["error"] = str(error)
            print(f"PPU {core} {entry['status']} {entry.get('error', '')}".rstrip())
        if any(digest(path) != value for path, value in hashes.items()):
            raise ValueError("an input changed during the gate")
        if all(entry["status"] == "passed" for entry in report["cores"]):
            report["status"] = "passed"
        return report["status"] == "passed"
    finally:
        (directory / "report.json").write_text(json.dumps(report, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binding", type=Path, required=True)
    parser.add_argument("--gb-rom")
    parser.add_argument("--fceux", default=os.environ.get("FCEUX_BIN", "fceux"))
    parser.add_argument("--output", type=Path, default=PACK / "build/startup")
    try:
        return 0 if evaluate(parser.parse_args()) else 1
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    sys.exit(main())
