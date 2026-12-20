#!/usr/bin/env python3
"""Stand-in for rigctld in the tests: starts the simulated radio named by
$STENTOR_RADIO (KX2, KX3, IC-705, FTX-1) and the real rigctld from
$HAMLIB_PREFIX/bin on its port, with Stentor's own options otherwise.
Stops both when it is stopped. State files live in $HR50_SIM_DIR.
"""
import os
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SIMS = {"KX2": ["sim_elecraft.py", "KX2"], "KX3": ["sim_elecraft.py", "KX3"],
        "IC-705": ["sim_icom.py", "IC-705"], "FTX-1": ["sim_yaesu.py", "FTX-1"]}


def main():
    d = os.environ["HR50_SIM_DIR"]
    radio = os.environ["STENTOR_RADIO"]
    prefix = os.environ.get("HAMLIB_PREFIX", "/home/claude/hamlib")
    script, arg = SIMS[radio]
    port_file = os.path.join(d, "radio_port")
    if os.path.exists(port_file):
        os.remove(port_file)
    sim_log = open(os.path.join(d, "radio.log"), "a")
    sim = subprocess.Popen([sys.executable, os.path.join(HERE, script), arg, d],
                           stdout=sim_log, stderr=subprocess.STDOUT)
    for _ in range(100):
        if os.path.exists(port_file) and os.path.getsize(port_file):
            break
        time.sleep(0.05)
    with open(port_file) as f:
        pty = f.read().strip()
    args = sys.argv[1:]
    args[args.index("-r") + 1] = pty
    if "-C" in args and args[args.index("-C") + 1].startswith("dtr_state"):
        i = args.index("-C")      # a pseudo-terminal has no DTR/RTS to set
        del args[i:i + 2]
    env = dict(os.environ, LD_LIBRARY_PATH=os.path.join(prefix, "lib"))
    rig = subprocess.Popen([os.path.join(prefix, "bin", "rigctld")] + args, env=env)

    def stop(*_):
        for p in (rig, sim):
            if p.poll() is None:
                p.terminate()
        for p in (rig, sim):
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
        sys.exit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    rc = rig.wait()
    if sim.poll() is None:
        sim.terminate()
    sys.exit(rc)


if __name__ == "__main__":
    main()
