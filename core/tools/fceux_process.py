"""Run hardware-only Lua in a disposable FCEUX home with bounded execution."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import time


def run(executable, rom, script, directory, core=0, timeout=180):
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
    env = dict(os.environ,HOME=str(home),XDG_CONFIG_HOME=str(config),
               FCEUX_CONFIG_DIR=str(fceux_config),HARNESS_RUN=str(directory))
    env.setdefault('QT_QPA_PLATFORM','offscreen')
    command = [executable,'--no-config','1','--sound','0','--gamegenie','0',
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
