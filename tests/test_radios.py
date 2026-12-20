"""Stentor against the real rigctld (Hamlib 4.7.2) and simulated radios that
speak each radio's own CAT language: KX2, KX3, IC-705, FTX-1.

Needs Hamlib built in $HAMLIB_PREFIX (default /home/claude/hamlib); skipped
otherwise. Run: python3 -m pytest -q tests/test_radios.py
"""
import os

import pytest

from conftest import Sim, core, run_for


def text(logs):
    return "\n".join(r.getMessage() for r in logs.records)

HERE = os.path.dirname(os.path.abspath(__file__))
PREFIX = os.environ.get("HAMLIB_PREFIX", "/home/claude/hamlib")
HAVE_HAMLIB = os.path.exists(os.path.join(PREFIX, "bin", "rigctld"))

# name: (Hamlib model, baud)
RADIOS = {"KX2": (2044, 38400), "KX3": (2045, 38400), "IC-705": (3085, 19200),
          "FTX-1": (1051, 38400)}

pytestmark = pytest.mark.skipif(not HAVE_HAMLIB, reason="real Hamlib not built")


class RealSim(Sim):
    def __init__(self, tmp, name):
        super().__init__(tmp, {})
        self.name = name
        os.environ["STENTOR_RADIO"] = name
        os.environ["HAMLIB_PREFIX"] = PREFIX

    def argv(self, *extra):
        model, baud = RADIOS[self.name]
        a = super().argv(*extra)
        a[a.index("--rigctld-path") + 1] = os.path.join(HERE, "radios", "real_rigctld.py")
        a[a.index("--radio-port") + 1] = "/dev/simulated-radio"
        return a + ["--radio-model", str(model), "--radio-baud", str(baud),
                    "--rig-name", self.name, "--radio-start-cmd", "",
                    "--radio-stop-cmd", "",
                    "--dtr-rts", "leave"]   # a pseudo-terminal has no DTR/RTS

    def at_radio(self, **kw):
        """Change the radio as if at its front panel (applied on its next command)."""
        self.set(radio_set=kw)

    def close(self):
        super().close()
        import subprocess
        subprocess.call(["pkill", "-f", "real_rigctld.py .*-t %d" % self.rig_port])


@pytest.fixture(params=list(RADIOS))
def rsim(request, tmp_path):
    s = RealSim(tmp_path, request.param)
    yield s
    s.close()


AMP = ("--amp-mode", "cor", "--atu", "active", "--stop-amp-mode", "off",
       "--stop-atu", "bypass")


def amp_has(rsim, cmd):
    return cmd in rsim.amp_cmds()


def test_start_brings_the_power_to_the_limit(rsim, logs):
    rsim.set(radio_set={"w": 5.0})
    fol = rsim.follower(*AMP)
    fol.start()
    st = rsim.read()
    assert abs(st["w"] - 1.0) <= 0.05, "radio at %s W" % st["w"]
    assert abs(fol.status["rig_power"] - 1.0) <= 0.05
    assert fol.status["amp_mode"] == "COR"
    fol.stop()


def test_follows_a_band_change(rsim, logs):
    fol = rsim.follower(*AMP, "--tune", "never")
    fol.start()
    run_for(fol, 1.0)
    rsim.at_radio(f=7030000)
    run_for(fol, 3.0)
    assert fol.status["band"] == "40m" and amp_has(rsim, "HRBN7")
    fol.stop()


def test_tune_at_low_power_and_back(rsim, logs):
    fol = rsim.follower(*AMP, "--tune", "never")
    fol.start()
    run_for(fol, 1.0)
    before = rsim.read()
    fol.tune_here()
    after = rsim.read()
    assert amp_has(rsim, "HRTU1")
    assert after.get("max_tx_w", 0) <= 1.05, "tuned at %s W" % after.get("max_tx_w")
    assert "AM" in after.get("tx_modes", []), after.get("tx_modes")
    assert after["mode"] == before["mode"] and after["ptt"] == 0
    assert abs(after["w"] - before["w"]) <= 0.05
    fol.stop()


def test_ptt_button(rsim, logs):
    fol = rsim.follower(*AMP)
    fol.start()
    fol.rig_button("ptt")
    assert rsim.read()["ptt"] == 1
    fol.rig_button("ptt")
    assert rsim.read()["ptt"] == 0
    fol.stop()


def test_mode_buttons(rsim, logs):
    fol = rsim.follower(*AMP)
    fol.start()
    for m in ("USB", "CW", "LSB"):
        fol.set_rig_mode(m)
        assert rsim.read()["mode"] == m
    fol.stop()


def test_controls_read_without_errors(rsim, logs):
    fol = rsim.follower(*AMP)
    fol.start()
    run_for(fol, 6.0)
    c = fol.status.get("controls") or {}
    print(rsim.name, "controls:", c, "dead:", sorted(fol.dead_controls))
    assert "ptt" in c
    fol.stop()


def test_band_buttons(rsim, logs):
    fol = rsim.follower(*AMP, "--tune", "never")
    fol.start()
    run_for(fol, 1.0)
    f0 = rsim.read()["f"]
    fol.band_step(+1)
    f1 = rsim.read()["f"]
    print(rsim.name, "band up:", f0, "->", f1)
    if rsim.name == "IC-705":   # rigctld offers no band up/down for it
        assert f1 == f0 and "isn't available" in text(logs)
    else:
        assert core.band_for(f1)[1] == "17m"
    fol.stop()


def test_filter_choices(rsim, logs):
    """KX2/KX3: the radio's own steps. IC-705 and FTX-1: Hamlib's list for
    the mode (CW here)."""
    fol = rsim.follower(*AMP)
    fol.start()
    fol.set_rig_mode("CW")
    got = fol.status["rig_filters"]
    print(rsim.name, "CW filters:", got)
    if rsim.name in ("KX2", "KX3"):
        assert got == core.filter_widths(4000)
        fol.set_rig_bw(650)                     # one Hamlib doesn't list
        assert fol.status["rig_bw"] == 650
    elif rsim.name == "IC-705":
        assert got == [250, 500, 1200]
    else:
        assert got == [200, 300, 400, 500, 800, 1200, 1800, 2400]
    fol.stop()
