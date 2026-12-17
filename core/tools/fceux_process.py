"""Run hardware-only Lua in a disposable FCEUX home with bounded execution."""
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import time

NTSC_VBLANK = Path(__file__).resolve().parents[1]/'tests/ntsc_vblank.lua'
REPLAY_GUARDS = Path(__file__).resolve().parents[1]/'tests/replay_guards.lua'

# FCEUX reports an unexpected Lua error in its log and then idles, so the driver
# cannot log FAIL itself; the runner stops at once instead of waiting for the limit.
LUA_ERROR = re.compile(r'Lua thread bombed|\.lua:\d+: ')


def verify_replay_guards(trace, core):
    """Require one complete receipt from the requested PPU core."""
    receipts = [line for line in trace if line.startswith('GUARDS ')]
    pattern = rf'GUARDS core={core} frames=[1-9][0-9]* writes=[1-9][0-9]* dmas=[0-9]+'
    if len(receipts) != 1 or not re.fullmatch(pattern, receipts[0]):
        raise ValueError('missing or invalid replay guard report')


def run(executable, rom, script, directory, core=0, timeout=180, sound_rate=None, env=None, config_entries=None):
    """Run a Lua driver until it logs COMPLETE (or FAIL ...) in trace.log.

    sound_rate turns sound on at that rate, with high quality and SDL's disk
    driver writing to /dev/null, so Lua can record the emulator's own WAV
    output. env adds environment variables for the driver. config_entries are FCEUX
    configuration entries written to the run's own fceux.cfg; FCEUX reads that
    file even with --no-config 1, which only stops it saving.
    """
    executable = shutil.which(str(executable))
    if not executable:
        raise ValueError('FCEUX executable not found')
    directory = Path(directory).resolve()
    (directory/'candidate.nes').write_bytes(Path(rom).read_bytes())
    (directory/'driver.lua').write_bytes(Path(script).read_bytes())
    home = directory/'home'
    config = home/'.config'
    settings = config/'TasEmulators.org/fceux.ini'
    settings.parent.mkdir(parents=True)
    # Language is preset so FCEUX 2.8's first-run language selector cannot block a headless run.
    settings.write_text('[Application]\nNativeSettingsMigrated=true\nLanguage=en\n')
    fceux_config = home/'fceux'
    fceux_config.mkdir()
    if config_entries:
        (fceux_config/'fceux.cfg').write_text(''.join(f'{k} = {v}\n' for k, v in config_entries.items()))
    extra = dict(env or {})
    env = dict(os.environ,HOME=str(home),XDG_CONFIG_HOME=str(config),
               FCEUX_CONFIG_DIR=str(fceux_config),HARNESS_RUN=str(directory),
               HARNESS_REPLAY_GUARDS=str(REPLAY_GUARDS),
               HARNESS_NTSC_VBLANK=str(NTSC_VBLANK),HARNESS_CORE=str(core))
    env.setdefault('QT_QPA_PLATFORM','offscreen')
    sound = ['--sound','0']
    if sound_rate:
        sound = ['--sound','1','--soundrate',str(int(sound_rate)),'--soundq','2']
        env.update(SDL_AUDIODRIVER='disk',SDL_DISKAUDIOFILE='/dev/null')
    env.update(extra)
    command = [executable,'--no-config','1',*sound,'--gamegenie','0',
               '--pal','0','--newppu',str(core),'--videoDriver','2',
               '--loadlua',str(directory/'driver.lua'),str(directory/'candidate.nes')]
    with (directory/'emulator.log').open('wb') as output:
        process = subprocess.Popen(command,cwd=directory,env=env,stdin=subprocess.DEVNULL,
                                   stdout=output,stderr=subprocess.STDOUT,start_new_session=True)
        try:
            deadline = time.monotonic()+timeout
            while True:
                trace = directory/'trace.log'
                lines = trace.read_text().splitlines() if trace.exists() else []
                failures = [line for line in lines if line.startswith('FAIL ')]
                if failures:
                    raise ValueError(failures[0])
                if lines and lines[-1] == 'COMPLETE':
                    return {'command':command,'trace':lines}
                log = (directory/'emulator.log').read_text(errors='replace')
                error = LUA_ERROR.search(log)
                if error:
                    line = log[log.rfind('\n',0,error.start())+1:].splitlines()[0]
                    raise ValueError('Lua error: '+line.strip())
                if process.poll() is not None:
                    raise ValueError('FCEUX exited before completion; see '+str(directory/'emulator.log'))
                if time.monotonic() >= deadline:
                    raise ValueError('FCEUX timed out; see '+str(directory/'emulator.log'))
                time.sleep(0.05)
        finally:
            stop(process)


def stop(process):
    """Bound cleanup even when the host denies signalling a process group."""
    if process.poll() is not None:
        return
    def signal_group(value, child_signal):
        try:
            os.killpg(process.pid, value)
        except (ProcessLookupError, PermissionError):
            # A child can exit between poll and killpg. A sandbox may also
            # permit signalling our child but forbid signalling its group.
            if process.poll() is None:
                child_signal()
    signal_group(signal.SIGTERM, process.terminate)
    try:
        process.wait(timeout=1)
    except subprocess.TimeoutExpired:
        signal_group(signal.SIGKILL, process.kill)
        process.wait(timeout=3)
