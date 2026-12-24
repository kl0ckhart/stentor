#!/usr/bin/env python3
# Copyright (C) 2026 the Stentor author.
# SPDX-License-Identifier: GPL-3.0-or-later
# Stentor is free software under the GNU General Public License, version 3 or
# later, WITHOUT ANY WARRANTY; see LICENSE. Use at your own risk.
"""
Stentor (stentor.py) - Make a HobbyPCB Hardrock-50 follow an Elecraft KX2 (or another
radio Hamlib supports) through Hamlib's rigctld, which this program starts and
stops for you. Switches the amp's band automatically and runs ATU tune cycles.
No Flrig needed.

Named for Stentor, the herald in the Iliad whose voice was as loud as fifty
men: the radio's voice, made louder by the Hardrock-50.

Runs on macOS and Linux. Needs Python 3.8+, pyserial and Hamlib (rigctld).

What it does
  * At Start it starts rigctld for the radio (--radio-model, --radio-port,
    --radio-baud), listening on 127.0.0.1 only. If a rigctld already answers on
    --rigctld-port, it uses that one and leaves it running.
  * Sends your own radio commands at Start and Stop (--radio-start-cmd,
    --radio-stop-cmd), e.g. KX2 "internal ATU off, 1 W" and "ATU on, 5 W".
  * Polls rigctld for the radio's frequency. When it has stayed still for
    --settle seconds, it sends "FA<11 digits>;" to the HR-50 and, if the band
    changed, "HRBN<n>;" to select the band.
  * On a band change (unless --tune never, a --no-tune band such as 30m, or the
    radio is in a data mode), it tunes:
      1. saves the radio's mode and power,
      2. sets the tune mode (default AM, a steady carrier) and tune power (1 W),
      3. sends "HRTU1;" so the ATU tunes on the next transmission,
      4. keys the radio for --tune-seconds,
      5. unkeys, restores mode and power, and reads the result ("HRTS;").
  * Shows the amp's keying mode, ATU, temperature and voltage, read at startup,
    after tunes and after changes - never during operation. With the amp's
    transmit reports on, temperature and voltage also come from each report.

  Other programs (Winlink, VARA, a logger) connect to the same rigctld
  (127.0.0.1, --rigctld-port, Hamlib model 2 "NET rigctl").

Hardrock-50 band numbers used by HRBN:
  0=6m 1=10m 2=12m 3=15m 4=17m 5=20m 6=30m 7=40m 8=60m 9=80m 10=160m

Safety notes
  * --port (the amp) is required, and the radio's port is given separately.
    The program never guesses ports; use --list-ports to tell them apart.
  * DTR and RTS are held low when the amp's port opens, so opening it can't
    key a radio that uses those lines for PTT.
  * Radio power cap (--max-power, default 1 W): the program never sets the
    radio above it, and if it sees the radio set above it, it turns it down.
    The amp is set to COR/PTT at Start only once the power reads at or below it.
  * Every rigctld call has a timeout, and unkeying is retried.
"""

__version__ = "0.9.9"

import argparse
import atexit
import logging
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections import deque

try:
    import serial  # pyserial
    import serial.tools.list_ports
except ImportError:
    sys.exit("pyserial is not installed in this Python. If you use a venv, run the "
             "program with the venv's python (e.g. ~/stentor/venv/bin/python).")

log = logging.getLogger("stentor")
rig_log = logging.getLogger("stentor.rigctld")  # rigctld's own output

# (HRBN number, name, low Hz, high Hz) - US amateur band edges.
# A VFO outside every band is ignored and the amp is left where it was (unless
# a local add-on says otherwise; see ADDON).
BANDS = [
    (10, "160m", 1_800_000, 2_000_000),
    (9, "80m", 3_500_000, 4_000_000),
    (8, "60m", 5_330_500, 5_406_500),
    (7, "40m", 7_000_000, 7_300_000),
    (6, "30m", 10_100_000, 10_150_000),
    (5, "20m", 14_000_000, 14_350_000),
    (4, "17m", 18_068_000, 18_168_000),
    (3, "15m", 21_000_000, 21_450_000),
    (2, "12m", 24_890_000, 24_990_000),
    (1, "10m", 28_000_000, 29_700_000),
    (0, "6m", 50_000_000, 54_000_000),
]


# 60m segment with a 9.15 W ERP limit (US, since Feb 13 2026). The program
# won't tune here unless the amp is bypassed (OFF) or in QRP mode.
LOW_POWER_SEGMENTS = [(5_351_500, 5_366_500, "60m 5351.5-5366.5 kHz segment (9.15 W ERP limit)")]
AMP_NOT_AMPLIFYING = ("OFF", "QRP")
AMP_MODE_CHECK_EVERY = 2.0   # seconds between reads of the amp's mode, to follow it
# ...but only once the radio has been idle this long (no transmission seen, no
# amp transmit report): a question to the HR-50 as a transmission starts can
# hang it in transmit (seen 2026-12-22). In use, its reports give its mode.
AMP_IDLE_BEFORE_CHECK = 10.0
_UNREAD = object()
TX_SEEN_WINDOW = 10.0   # s: an amp report this soon after the radio was seen keyed is expected
OVER_5W = 5.0            # --max-power above this needs --accept-over-5w
QRP_GROUPS = ("cw", "data", "ssb")
QRP_GROUP_NAMES = {"cw": "CW", "data": "Data", "ssb": "SSB"}


def qrp_max(args):
    """The HR-50's QRP-mode maximum input (its manual): 5 W with the QSK board,
    20 W with the T/R relay."""
    return 5.0 if getattr(args, "qsk", False) else 20.0


def qrp_group(mode):
    """'cw', 'data' or 'ssb' (SSB, AM, FM and anything else) for a mode name."""
    m = (mode or "").upper()
    if "CW" in m:
        return "cw"
    if any(w in m for w in ("DATA", "PKT", "DIG", "RTTY", "PSK", "FSK")):
        return "data"
    return "ssb"


def amp_category(mode):
    """What the radio is set up for: 'OFF', 'QRP', or 'IN_LINE' (PTT, COR,
    or unknown - treated as amplifying)."""
    return mode if mode in ("OFF", "QRP") else "IN_LINE"
AMP_PROBE_EVERY = 3.0  # s between "is the HR-50 on yet?" questions


def low_power_segment(freq_hz):
    for lo, hi, name in LOW_POWER_SEGMENTS:
        if freq_hz and lo <= freq_hz <= hi:
            return name
    return None


def band_for(freq_hz):
    """The amateur band the frequency is in: (HRBN number, name), or (None, None)."""
    for num, name, lo, hi in BANDS:
        if lo <= freq_hz <= hi:
            return num, name
    return None, None


# An optional local add-on, stentor_local.py next to this file, can handle
# frequencies outside the ham bands; it is not part of Stentor. It may give:
#   add_arguments(parser)                 extra command-line options
#   SETTINGS, DEFAULTS                    extra window settings (Amplifier)
#   amp_band(args, freq, bands)           (HRBN, name, in a ham band?) or None
#   power_scale_at(freq, bands)           (HRBN, Hz to ask the scale at) or None
try:
    import stentor_local as ADDON
except ImportError:
    ADDON = None


# --------------------------------------------------------------------------
# Hardrock-50
# --------------------------------------------------------------------------
GARBLED = "\x00garbled:"  # prefix on messages that contained unreadable bytes


class HR50:
    def __init__(self, port, baud, startup_wait):
        self.port, self.baud = port, baud
        self.startup_wait = startup_wait
        self.ser = None
        self._rx = b""
        self.pending = []  # messages that arrived while waiting for something else
        self.last_tune = None  # (time, freq, result, HRMX report) of the last tune
        self.in_tune = False
        self.open()

    def open(self):
        s = serial.Serial()
        s.port, s.baudrate, s.timeout = self.port, self.baud, 0.3
        s.dtr = False  # set before open() so the lines never go high
        s.rts = False
        s.open()
        self.ser = s
        time.sleep(self.startup_wait)  # in case opening the port resets the amp
        self.ser.reset_input_buffer()
        self._rx, self.pending = b"", []
        self.send(";")  # clear anything half-received in the amp
        time.sleep(0.1)
        self.ser.reset_input_buffer()

    def reopen(self):
        self.close()
        self.open()

    def close(self):
        try:
            if self.ser:
                self.ser.close()
        except Exception:
            pass

    def send(self, cmd, quiet=False):
        if not cmd.endswith(";"):
            cmd += ";"
        if not quiet:
            log.debug("HR50 <- %s", cmd)
        self.ser.write(cmd.encode("ascii"))
        self.ser.flush()

    def _take(self):
        """Read whatever has arrived; return the complete ';'-ended messages."""
        n = self.ser.in_waiting
        if n:
            self._rx += self.ser.read(n)
        if b";" not in self._rx:
            return []
        *done, self._rx = self._rx.split(b";")
        msgs = []
        for raw in done:
            m = raw.decode("ascii", "replace").strip()
            if not m:
                continue
            if any(not (32 <= ord(c) < 127) for c in m):
                # Noise (e.g. picked up while transmitting): mark it so callers
                # can tell, and keep only the readable characters.
                log.debug("HR50 -> garbled: %r", raw)
                m = GARBLED + "".join(c for c in m if 32 <= ord(c) < 127)
            msgs.append(m)
        quiet = getattr(self, "_quiet", None)
        for m in msgs:
            if not (quiet and m.startswith(quiet)):
                log.debug("HR50 -> %s;", m)
        return msgs

    def clear(self):
        """Send a lone ';' so the amp drops any half-received junk (e.g. noise
        picked up while transmitting), and forget anything half-read here."""
        self.send(";")
        time.sleep(0.15)
        self.pending += self._take()
        self._rx = b""

    def query(self, cmd, wait=1.0, prefix=None, retry_garbled=True, quiet=False):
        """Send a GET command; return the reply (without ';') or None.
        Other messages that arrive meanwhile are kept for read_messages().
        quiet=True keeps this question and its answer out of the detailed log
        (used for the twice-a-second transmit check)."""
        prefix = prefix or cmd.rstrip(";")
        self.pending += self._take()
        self._quiet = prefix if quiet else None
        try:
            return self._query(cmd, wait, prefix, retry_garbled, quiet)
        finally:
            self._quiet = None

    def _query(self, cmd, wait, prefix, retry_garbled, quiet):
        self.send(cmd, quiet=quiet)
        deadline = time.time() + wait
        garbled = False
        while time.time() < deadline:
            msgs = self._take()
            for i, m in enumerate(msgs):
                if m.startswith(prefix):
                    # Keep what came after the reply (e.g. a transmit report).
                    self.pending += [x for x in msgs[i + 1:] if not x.startswith(GARBLED)]
                    return m
                if m.startswith(GARBLED):
                    garbled = True  # may have been our reply; drop it
                    continue
                self.pending.append(m)
            time.sleep(0.02)
        if garbled and retry_garbled and not quiet:
            log.debug("HR50: garbled reply to %s; clearing and asking again", cmd)
            self.clear()
            return self._query(cmd, wait, prefix, False, quiet)
        if not quiet:
            log.debug("HR50 -> (no reply to %s)", cmd)
        return None

    def set_freq(self, hz):
        self.send("FA%011d;" % int(hz))

    def set_band(self, n):
        self.send("HRBN%d;" % n)

    def get_band(self, tries=3):
        for _ in range(tries):
            r = self.query("HRBN;")
            if r:
                try:
                    return int(r[4:])
                except ValueError:
                    return None
        return None

    def arm_tune(self):
        self.send("HRTU1;")

    def tune_armed(self):
        """True/False from 'HRTU;', or None if the amp doesn't answer."""
        r = self.query("HRTU;", wait=0.5)
        if r is None or len(r) < 5:
            return None
        return r[4] == "1"

    def rx_status(self):
        """'HRRX;' (reply like 'RX,QRP,12M,27C,13.2V') as {"mode", "temp",
        "volts"}; mode is 'OFF', 'PTT', 'COR', 'QRP' or None. None if no
        usable reply."""
        r = self.query("HRRX;", wait=0.7, prefix="RX")
        parts = [x.strip() for x in r.split(",")] if r else []
        if len(parts) < 2:
            return None
        m = parts[1].upper()
        st = {"mode": m if m in self.MODE_NAMES.values() else None}
        if len(parts) >= 5:
            st.update(temp=parts[3], volts=parts[4].rstrip("Vv"))
        return st

    def amp_mode(self, rx=_UNREAD):
        """Keying mode: 'OFF', 'PTT', 'COR' or 'QRP', or None if it can't be
        read. rx: an rx_status() just read, even None (saves asking again)."""
        st = self.rx_status() if rx is _UNREAD else rx
        if st and st["mode"]:
            return st["mode"]
        r = self.query("HRMD;", wait=0.7)  # fallback: numeric mode
        return self.MODE_NAMES.get(r[4:].strip()) if r else None

    # Values confirmed on the HR-50 with --ask (Dec 2026 firmware in use).
    MODES = {"off": 0, "ptt": 1, "cor": 2, "qrp": 3}
    MODE_NAMES = {str(v): k.upper() for k, v in MODES.items()}
    ATU = {"bypass": 1, "active": 2}
    ATU_NAMES = {v: k.upper() for k, v in ATU.items()}

    def set_and_check(self, cmd, value, name, label):
        """Send e.g. HRMD2; then read HRMD; back. Returns True if it took."""
        self.send("%s%d;" % (cmd, value))
        time.sleep(0.3)
        r = self.query(cmd + ";", wait=1.0)
        ok = r is not None and r[4:].strip() == str(value)
        if ok:
            log.info("Amp %s set to %s.", label, name.upper())
        else:
            log.error("Amp %s did NOT change to %s (amp replied: %s).",
                      label, name.upper(), r or "nothing")
        return ok

    def set_mode(self, name):
        return self.set_and_check("HRMD", self.MODES[name], name, "keying mode")

    def set_atu(self, name):
        return self.set_and_check("HRAT", self.ATU[name], name, "ATU")

    def atu(self):
        """'BYPASS', 'ACTIVE', or None if the amp doesn't answer HRAT;."""
        r = self.query("HRAT;", wait=0.7)
        names = {str(v): k.upper() for k, v in self.ATU.items()}
        return names.get(r[4:].strip()) if r else None

    def tune_status(self):
        return self.query("HRTS;", wait=0.5)

    def set_auto_report(self, on):
        self.send("HRRP%d;" % (1 if on else 0))

    def read_messages(self):
        """Return all messages received but not yet handled, without waiting."""
        msgs, self.pending = self.pending + self._take(), []
        return [m for m in msgs if not m.startswith(GARBLED)]


def describe_meters(r):
    """'1.0 W, SWR 1.2:1' from a radio transmission's meter readings."""
    parts = []
    if r.get("watts"):  # 0 W while transmitting: read as the tune ended
        parts.append("%.1f W" % r["watts"])
    if r.get("swr") is not None:
        parts.append("SWR %.1f:1" % r["swr"])
    return ", ".join(parts) or "no power/SWR reading"


def parse_hrmx(msg):
    """Split an HRMX report into fields. The HR-50 sends e.g.
    'HRMX-P29-A29-S10-T  86-KCOR-B40M-V13.7V-' (some firmware uses spaces)."""
    fields = {}
    body = msg[4:]
    parts = body.split("-") if "-" in body else body.split()
    for part in parts:
        part = part.strip()
        if len(part) >= 2:
            fields.setdefault(part[0], part[1:].strip())
    return fields


def hrmx_swr(msg):
    """(peak watts, SWR) from an HRMX report, or (None, None)."""
    f = parse_hrmx(msg)
    try:
        return int(f["P"]), int(f["S"]) / 10.0
    except (KeyError, ValueError):
        return None, None


def describe_hrmx(msg):
    """Turn an HRMX report into words, e.g.
    'output 29 W peak, 29 W average, SWR 1.0:1, 86°, 13.7 V'."""
    f = parse_hrmx(msg)
    try:
        out = ["output %d W peak" % int(f["P"]), "%d W average" % int(f["A"])]
        swr10 = int(f["S"])
        out.append("SWR %.1f:1" % (swr10 / 10.0) if swr10 else "SWR not reported")
    except (KeyError, ValueError):
        return msg  # unexpected format: show it as-is
    if f.get("T", "").strip().isdigit():
        out.append("amp temperature %s" % f["T"].strip())
    if "V" in f:
        out.append("supply %s" % f["V"].rstrip("V") + " V")
    return ", ".join(out)


class RigError(OSError):
    """rigctld answered with an error, or couldn't be reached."""


# --------------------------------------------------------------------------
# Hamlib rigctld
# --------------------------------------------------------------------------
class Rigctld:
    """Talks to Hamlib's rigctld over TCP with its Extended Response protocol
    (commands prefixed with '+'; every reply ends with 'RPRT n').
    Power is converted between Hamlib's 0..1 RFPOWER level and watts with
    \\power2mW's scale, for reading as well as setting (see _watts_per_level),
    and every setting is read back. It relies on the radio's Hamlib driver
    knowing its power range - check the reading against the radio's display."""

    name = "rigctld"

    def __init__(self, host, port, timeout=3.0):
        self.host, self.port, self.timeout = host, port, timeout
        self.url = "rigctld at %s:%d" % (host, port)
        self.sock = None
        self.buf = b""
        self._wpl = {}                  # watts at RFPOWER level 1.0, per mode and band
        self.keyed = False              # keyed by this program (T 1) right now
        self.last_unkey = None          # when this program last sent T 0
        self._mode_seen = (None, 0.0)   # last mode read, and when
        self._freq_seen = (None, 0.0)   # last frequency read, and when
        self._ptt_seen = (None, 0.0)    # last PTT read, and when
        self.keyed_seen_at = 0.0        # last time any PTT read said keyed
        self._caps = None
        self._filters = {}

    def _connect(self):
        self.sock = socket.create_connection((self.host, self.port), self.timeout)
        self.sock.settimeout(self.timeout)
        self.buf = b""

    def _close(self):
        try:
            if self.sock:
                self.sock.close()
        except OSError:
            pass
        self.sock = None

    def cmd(self, line):
        """Send one command; return the reply lines between header and RPRT."""
        if self.sock is None:
            self._connect()
        try:
            log.debug("rigctld <- +%s", line)
            self.sock.sendall(("+" + line + "\n").encode("ascii"))
            lines = []
            deadline = time.time() + self.timeout
            while True:
                while b"\n" not in self.buf:
                    if time.time() > deadline:
                        raise socket.timeout("no reply to %r" % line)
                    chunk = self.sock.recv(4096)
                    if not chunk:
                        raise ConnectionError("rigctld closed the connection")
                    self.buf += chunk
                raw, self.buf = self.buf.split(b"\n", 1)
                text = raw.decode("ascii", "replace").strip()
                if text.startswith("RPRT"):
                    code = int(text.split()[1]) if len(text.split()) > 1 else 0
                    if code != 0:
                        raise RigError("rigctld error %d for %r" % (code, line))
                    log.debug("rigctld -> %s", " | ".join(lines[1:]))
                    return lines[1:]  # drop the echoed command header
                lines.append(text)
        except (OSError, ValueError):
            self._close()  # reconnect on the next command
            raise

    @staticmethod
    def _value(lines, key=None):
        """Value for 'key' (case-insensitive prefix), else the last line's value."""
        if key:
            for ln in lines:
                if ln.lower().startswith(key.lower()):
                    return ln.split(":", 1)[1].strip()
        if not lines:
            raise RigError("empty reply from rigctld")
        return lines[-1].rsplit(":", 1)[-1].strip()

    def freq(self, max_age=0.0):
        """The frequency, Hz. max_age > 0 allows an answer read that many
        seconds ago (one read per pass is enough for every use in it)."""
        f, when = self._freq_seen
        if max_age and f is not None and time.time() - when <= max_age:
            return f
        f = int(float(self._value(self.cmd("f"), "Frequency")))
        self._freq_seen = (f, time.time())
        return f

    def ptt(self, max_age=0.0):
        """1 if transmitting. Checks that guard an action (keying, band switch,
        tune) always ask; max_age > 0 is only for what the window shows."""
        p, when = self._ptt_seen
        if max_age and p is not None and time.time() - when <= max_age:
            return p
        p = int(self._value(self.cmd("t"), "PTT"))
        self._ptt_seen = (p, time.time())
        if p:
            self.keyed_seen_at = time.time()  # any read, for watch_radio_tx
        return p

    def set_ptt(self, on):
        self._ptt_seen = (None, 0.0)
        self.cmd("T %d" % (1 if on else 0))
        self.keyed = bool(on)
        if not on:
            self.last_unkey = time.time()

    # ---- the window's radio buttons -------------------------------------
    def vfo(self):
        return self._value(self.cmd("v"), "VFO")

    def set_vfo(self, vfo):
        self.cmd("V %s" % vfo)

    def split(self):
        return int(self._value(self.cmd("s"), "Split")) != 0

    def set_split(self, on):
        self.cmd("S %d VFOB" % (1 if on else 0))

    def level(self, name):
        return float(self._value(self.cmd("l %s" % name)))

    def set_level(self, name, value):
        self.cmd("L %s %s" % (name, value))

    def func(self, name):
        return int(float(self._value(self.cmd("u %s" % name)))) != 0

    def set_func(self, name, on):
        self.cmd("U %s %d" % (name, 1 if on else 0))

    def vfo_op(self, op):
        self.cmd("G %s" % op)

    def swap_ab(self):
        """Swap VFO A's and VFO B's frequencies, with Kenwood-style FA/FB
        commands (Elecraft, Kenwood): Hamlib offers no A/B swap for the KX2."""
        a = re.fullmatch(r"FA(\d{11});", self.raw("FA;"))
        b = re.fullmatch(r"FB(\d{11});", self.raw("FB;"))
        if not (a and b):
            raise RigError("couldn't read VFO A and B")
        self.raw("FA%s;FB%s;" % (b.group(1), a.group(1)))

    def mode(self):
        return self.mode_bw()[0]

    def mode_bw(self):
        """(mode, passband in Hz) - the passband is the radio's filter width."""
        lines = self.cmd("m")
        mode = self._value(lines, "Mode")
        self._mode_seen = (mode, time.time())
        try:
            bw = int(float(self._value(lines, "Passband")))
        except (RigError, ValueError):
            bw = None
        return mode, bw

    def set_mode(self, m, passband=-1):
        """Set the mode. passband -1 (Hamlib's "no change") leaves the filter
        width to the radio, which remembers one per mode; 0 = Hamlib's normal
        width for the mode; anything else = that width in Hz."""
        self._mode_seen = (None, 0.0)
        try:
            self.cmd("M %s %d" % (m, passband))
        except RigError:
            if passband != -1:
                raise
            self.cmd("M %s 0" % m)  # a Hamlib that doesn't take "no change"

    def set_bw(self, hz):
        """Set the filter width (Hz), keeping the mode."""
        self.cmd("M %s %d" % (self.mode(), int(hz)))

    def caps(self):
        """rigctld's capability list for the radio, as {"mode list": "...",
        "model name": "KX2", "mfg name": "Elecraft", ...}. Read once."""
        if self._caps is None:
            caps, filters, in_filters = {}, {}, False
            for ln in self.cmd("\\dump_caps"):
                if ":" in ln:
                    k, v = ln.split(":", 1)
                    key = k.strip().lower()
                    if key == "filters":
                        in_filters = True
                        continue
                    if in_filters:
                        w = parse_width(k)
                        if w is None and key != "any":
                            in_filters = False     # past the filter list
                        else:
                            for m in v.split():
                                filters.setdefault(m, set()).add(w)
                            continue
                    caps.setdefault(key, v.strip())
            self._caps = caps
            self._filters = filters
        return self._caps

    def filters(self, mode):
        """Hamlib's filter widths for a mode (Hz, narrowest first); [] if it
        lists none. ("ANY" - any width - is left out.)"""
        self.caps()
        return sorted(w for w in self._filters.get(mode, ()) if w)

    def _elecraft(self):
        return self.radio_name()[0].lower().startswith("elecraft")

    def nb(self):
        """Noise blanker on? Elecraft: the radio's own NB; command, because
        Hamlib 4.7.2's NB read fails on the KX2 (RPRT -8). Others: Hamlib."""
        if not self._elecraft():
            return self.func("NB")
        reply = self.raw("NB;")
        m = re.match(r"NB(\d)", reply)
        if not m:
            raise RigError("unexpected NB reply %r" % reply)
        return m.group(1) != "0"

    def set_nb(self, on):
        if not self._elecraft():
            return self.set_func("NB", on)
        self.raw("NB%d;" % (1 if on else 0))

    def step(self, name):
        """The 'on' value Hamlib accepts for ATT or PREAMP: the first value in
        dump_caps' "Attenuator:" or "Preamp:" list (KX2: 10 dB and 1 dB; any
        other value is refused with RPRT -1)."""
        m = re.search(r"\d+", self.caps().get(name, ""))
        if not m:
            raise RigError("rigctld lists no %s values for this radio" % name)
        return int(m.group())

    def modes(self):
        return self.caps().get("mode list", "").split()

    def vfo_ops(self):
        return self.caps().get("vfo ops", "").split()

    def firmware(self):
        """The radio's firmware revisions, e.g. {"MCU": "02.88", "DSP": "01.12"};
        {} if Stentor doesn't know how to read them on this radio. Elecraft:
        RVM and RVD (99.99 = module not there, 00.00 = not answering)."""
        if not self._elecraft():
            return {}
        got = {}
        for code, name in (("M", "MCU"), ("D", "DSP")):
            r = self.raw("RV%s;" % code)
            m = re.match(r"RV%s(\d\d\.\d\d)" % code, r)
            if m and m.group(1) not in ("99.99", "00.00"):
                got[name] = m.group(1)
        return got

    def band_number(self):
        """Elecraft band number (BN): 00 = 160m, 01 = 80m ... 09 = 10m, 10 = 6m."""
        reply = self.raw("BN;")
        m = re.match(r"BN(\d+)", reply)
        if not m:
            raise RigError("unexpected BN reply %r" % reply)
        return int(m.group(1))

    def set_band_number(self, n):
        self.raw("BN%02d;" % n)

    def radio_name(self):
        """("Elecraft", "KX2"), or ("", "") if rigctld doesn't say."""
        c = self.caps()
        mfg, model = c.get("mfg name", ""), c.get("model name", "")
        if not model and c.get("caps dump for model") == "2044":
            mfg, model = "Elecraft", "KX2"  # Hamlib's model number for the KX2
        return mfg, model

    def _watts_per_level(self, freq_age=0.0):
        """Watts at RFPOWER level 1.0, from \\power2mW - the scale Hamlib's own
        l/L RFPOWER use. Seen on a KX2 with Hamlib 4.7.2: PC010 (1.0 W) reads
        back as level 0.0667, and setting 0.067 gives PC010 again: 15 W full
        scale. (\\mW2power gives a 12 W scale on the KX2; Stentor used that
        before 0.6.2, so 1 W read as 0.8 W and setting 1 W gave 1.25 W.)
        The scale also changes with the band (KX2: 15 W on 80m and 20m, 12 W
        on 15m), so it is kept per mode and band, and the frequency is read
        fresh - an old band's scale could read 1.2 W as 0.96 W - except that
        the loop's own power check may pass freq_age to reuse the read it just
        made in the same pass."""
        seen, when = self._mode_seen
        mode = seen if seen and time.time() - when < 5 else self.mode()
        f = self.freq(max_age=freq_age)
        band = band_for(f)[0]
        at = f
        if band is None and ADDON and hasattr(ADDON, "power_scale_at"):
            r = ADDON.power_scale_at(f, BANDS)
            if r:
                band, at = r
        key = (mode, band if band is not None else f)
        if key not in self._wpl:
            v = float(self._value(self.cmd("\\power2mW 1.0 %d %s"
                                           % (at, mode)))) / 1000.0
            if v <= 0:
                raise RigError("rigctld gave no power scale (\\power2mW)")
            self._wpl[key] = v
        return self._wpl[key]

    def _ftx1(self):
        return self.radio_name() == ("Yaesu", "FTX-1")

    def _ftx1_power(self):
        """FTX-1: watts from its own PC command (PC1005 = 5 W, PC10.5 = 0.5 W;
        PC2 = with the SPA-1). Hamlib 4.7.2 gives the FTX-1 a 100 W scale
        (\\power2mW) but sets and reads levels against the head's 6 or 10 W,
        so 1 W would read as 10 W."""
        r = self.raw("PC;")
        m = re.match(r"PC([12])(\d+(?:\.\d+)?)", r)
        if not m:
            raise RigError("unexpected PC reply %r" % r)
        return m.group(1), float(m.group(2))

    def power(self, freq_age=0.0):
        if self._ftx1():
            return self._ftx1_power()[1]
        level = float(self._value(self.cmd("l RFPOWER")))
        return round(level * self._watts_per_level(freq_age), 2)

    def set_power(self, w):
        """Set the power, rounding down, then read it back: raises RigError if
        the radio ends up more than 0.05 W above what was asked."""
        if self._ftx1():
            head = self._ftx1_power()[0]
            if head == "2":     # SPA-1: whole watts, 5 W at least
                self.raw("PC2%03d;" % max(5, int(math.floor(w))))
            else:               # Field Head: 0.5 W at least, tenths below 10 W
                v = max(0.5, math.floor(w * 10) / 10.0)
                self.raw("PC1%03d;" % v if v == int(v) else "PC1%.1f;" % v)
        else:
            frac = math.floor(w / self._watts_per_level() * 10000) / 10000.0
            frac = max(0.0, min(1.0, frac))
            self.cmd("L RFPOWER %.4f" % frac)
        for i in range(3):
            time.sleep(0.1)
            got = self.power()
            if got <= w + 0.05:
                return got
        raise RigError("asked for %g W but the radio reads %g W" % (w, got))

    def raw(self, text, timeout=5.0):
        """Send raw radio commands (e.g. KX2 "MN023;MP001;MN255;PC010;") and
        return the radio's reply (text up to its ';').

        Uses rigctld's send_cmd_rx ('W') with ';' as the end of the reply.
        Commands that give no reply get "ID;" added, so the radio always
        answers. rigctld may send the radio's reply on its own, without the
        "RPRT" line other commands end with, so the reply is taken as soon as
        it has arrived and gone quiet; then the connection is dropped, so
        nothing arriving late can be mixed into the next command's answer."""
        if any(c.isspace() for c in text):
            raise RigError("radio commands can't contain spaces: %r" % text)
        last = [c for c in text.split(";") if c][-1:] or [""]
        if not _replies(last[0]):
            text += "ID;"
        if self.sock is None:
            self._connect()
        line = "W %s ;" % text
        got = b""
        try:
            log.debug("rigctld <- +%s", line)
            self.sock.sendall(("+" + line + "\n").encode("ascii"))
            self.sock.settimeout(0.1)
            deadline, quiet_since = time.time() + timeout, None
            while time.time() < deadline:
                try:
                    chunk = self.sock.recv(4096)
                    if not chunk:
                        break  # rigctld closed the connection
                    got += chunk
                    quiet_since = None
                except socket.timeout:
                    quiet_since = quiet_since or time.time()
                body = got.decode("ascii", "replace")
                if re.search(r"RPRT -?\d+\s*$", body):
                    break  # the usual ending
                if (_radio_replies(body, text) and quiet_since
                        and time.time() - quiet_since > 0.3):
                    break  # the radio's reply, and nothing more for 0.3 s
        finally:
            self._close()
        body = got.decode("ascii", "replace")
        log.debug("rigctld -> %r", body)
        m = re.search(r"RPRT (-?\d+)", body)
        if m and m.group(1) != "0":
            raise RigError("rigctld error %s for %r" % (m.group(1), line))
        replies = _radio_replies(body, text)
        if not replies:
            raise socket.timeout("no reply from the radio to %r" % text)
        return replies[-1]

    def unkey(self, tries=5):
        for i in range(tries):
            try:
                self.set_ptt(False)
                return True
            except Exception as e:
                log.error("Unkey attempt %d failed: %s", i + 1, e)
                time.sleep(0.5)
        log.critical("COULD NOT UNKEY THE RIG THROUGH RIGCTLD - CHECK THE RADIO NOW.")
        return False


def filter_widths(top=4000):
    """The KX2's and KX3's filter widths: 50-950 Hz in 50s, then 1000 Hz up
    in 100s, to `top` (the radios go to 4000)."""
    w = list(range(50, 951, 50)) + list(range(1000, int(top) + 1, 100))
    return [x for x in w if x <= top]


def parse_width(text):
    """'2.7000 kHz' -> 2700, '50.0 Hz' -> 50; None for 'ANY' and the like."""
    m = re.match(r"\s*([\d.]+)\s*(k?)hz", text.strip().lower())
    if not m:
        return None
    return int(round(float(m.group(1)) * (1000 if m.group(2) else 1)))


def _radio_replies(body, sent):
    """The radio's replies (e.g. "ID017;") in what rigctld sent back, leaving
    out rigctld's echo of the command (which also contains ';')."""
    return re.findall(r"[A-Z]{2}[^;\n]*;", body.replace(sent, " "))


def _replies(cmd):
    """True if a Kenwood-style command (no ';') asks for a reply: a bare query
    such as "DB" or "PC" (letters only), as opposed to a set such as "PC010"."""
    return bool(cmd) and cmd.isalpha() and len(cmd) <= 3 and cmd not in ("TX", "RX")


def make_rig(args):
    return Rigctld(args.rigctld_host, args.rigctld_port)


RIG_ERRORS = (OSError, ValueError)


# --------------------------------------------------------------------------
# Starting and stopping rigctld
# --------------------------------------------------------------------------
RIGCTLD_PLACES = ("/opt/homebrew/bin/rigctld", "/usr/local/bin/rigctld",
                  "/usr/bin/rigctld")


def find_rigctld(path=""):
    """The rigctld to run: --rigctld-path if given, else the one on PATH, else
    Homebrew's and the usual Linux places (a program started from the Dock or
    Finder may not have Homebrew on its PATH)."""
    if path:
        return path if os.access(path, os.X_OK) else None
    found = shutil.which("rigctld")
    if found:
        return found
    for p in RIGCTLD_PLACES:
        if os.access(p, os.X_OK):
            return p
    return None


def rigctld_answers(host, port, timeout=1.5):
    """True if a rigctld answers a frequency question on host:port."""
    try:
        r = Rigctld(host, port, timeout=timeout)
        try:
            r.freq()
            return True
        finally:
            r._close()
    except RIG_ERRORS:
        return False


class RigctldProcess:
    """Starts rigctld for the radio and stops it again. If a rigctld already
    answers on the port, it is used as is and left running."""

    def __init__(self, args):
        self.args = args
        self.proc = None
        self.owned = False
        self.lines = deque(maxlen=30)

    def start(self):
        a = self.args
        if rigctld_answers(a.rigctld_host, a.rigctld_port):
            log.info("Using the rigctld already running on %s:%d (left running "
                     "at Stop).", a.rigctld_host, a.rigctld_port)
            return
        if a.rigctld_host not in ("127.0.0.1", "localhost", "::1"):
            raise RigError("no rigctld answers on %s:%d, and the program only starts "
                           "rigctld on this computer" % (a.rigctld_host, a.rigctld_port))
        if not a.radio_port:
            raise RigError("no radio port set (--radio-port), so rigctld can't be "
                           "started. Use --list-ports to find the radio's port.")
        exe = find_rigctld(a.rigctld_path)
        if not exe:
            raise RigError("rigctld not found. Install Hamlib (macOS: brew install "
                           "hamlib; Ubuntu: sudo apt install libhamlib-utils), or "
                           "set --rigctld-path.")
        cmd = [exe, "-m", str(a.radio_model), "-r", a.radio_port,
               "-s", str(a.radio_baud), "-T", "127.0.0.1", "-t", str(a.rigctld_port)]
        if a.dtr_rts == "off":
            # Opening a serial port on macOS and Linux turns DTR and RTS on, and
            # rigctld leaves them that way. The KX2 can use them as PTT or as a
            # CW key (menu PTT-KEY), so hold them off.
            cmd += ["-C", "dtr_state=OFF,rts_state=OFF"]
        v = max(0, min(5, int(getattr(a, "rigctld_verbose", 0) or 0)))
        if v:
            cmd.append("-" + "v" * v)
        log.info("Starting %s", " ".join(cmd))
        # Own session: Ctrl-C in the terminal must not kill rigctld before this
        # program has unkeyed the radio and sent its Stop settings.
        self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, errors="replace",
                                     start_new_session=True)
        self.owned = True
        atexit.register(self.stop)
        threading.Thread(target=self._read_output, daemon=True).start()
        deadline = time.time() + 15
        while time.time() < deadline:
            rc = self.proc.poll()
            if rc is not None:
                time.sleep(0.2)  # let the reader catch the last lines
                out = " | ".join(self.lines) or "(no output)"
                self.proc = None
                self.owned = False
                raise RigError("rigctld stopped right away (exit code %s): %s. Is "
                               "the radio on, the port right, and every other program "
                               "using the radio's port (e.g. Flrig) closed?" % (rc, out))
            if rigctld_answers("127.0.0.1", a.rigctld_port, timeout=1.0):
                log.info("rigctld is running and the %s answers.", a.rig_name)
                return
            time.sleep(0.5)
        self.stop()
        raise RigError("rigctld started but the %s didn't answer within 15 s. Check "
                       "the radio port, baud rate and model: %s"
                       % (a.rig_name, " | ".join(self.lines) or "(no output)"))

    def _read_output(self):
        p = self.proc
        try:
            for line in p.stdout:
                line = line.rstrip()
                if line:
                    self.lines.append(line)
                    rig_log.info("rigctld: %s", line)
        except (OSError, ValueError):
            pass

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self):
        p = self.proc
        if not (self.owned and p):
            return
        self.proc = None
        self.owned = False
        if p.poll() is None:
            log.info("Stopping rigctld.")
            p.terminate()
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(timeout=3)


# --------------------------------------------------------------------------
# Tune cycle
# --------------------------------------------------------------------------
def enforce_max_power(rig, args, quiet=False, freq_age=0.0, limit=None,
                      what="the %g W limit"):
    """If the radio is set above --max-power (or limit), turn it down. Returns
    the power it's at afterwards (W), or None if it couldn't be read (logged
    unless quiet). freq_age: see Rigctld._watts_per_level. Never raises."""
    top = args.max_power if limit is None else limit
    try:
        p = rig.power(freq_age=freq_age)
        if p > top + 0.05:
            log.warning("%s power is %g W, above %s; setting it to %g W.",
                        args.rig_name, p, what % top, top)
            rig.set_power(top)
            p = top
        return p
    except RIG_ERRORS as e:
        if not quiet:
            log.warning("Could not check %s power: %s", args.rig_name, e)
        return None


def tune(hr, rig, args, freq=None):
    """One ATU tune cycle at freq. Whatever goes wrong, the radio is unkeyed and
    put back, and the amp is checked for a tune left armed."""
    try:
        return _tune(hr, rig, args, freq)
    except Exception:
        # E.g. rigctld timed out. The radio is already unkeyed (see _tune); make
        # sure the amp isn't left armed to tune on the next transmission.
        time.sleep(0.3)
        reports_off(hr, args)
        hr.in_tune = False
        try:
            hr.clear()
            if check_disarmed(hr, args):
                hr.last_tune = (time.time(), freq, "NOT tuned - still armed", None)
        except Exception as e:
            log.error("Could not ask the amp whether it's still armed: %s", e)
        raise


def _tune(hr, rig, args, freq=None):
    if not _tune_allowed(hr, rig, args, freq):
        return None
    (old_mode, old_bw), old_power = rig.mode_bw(), rig.power()
    if hr.amp_mode() not in AMP_NOT_AMPLIFYING:
        old_power = min(old_power, args.max_power)  # amplifying: never above
    log.info("Tuning: %s at %g W for at most %g s (was %s, %g W)",
             args.tune_mode, args.tune_power, args.tune_seconds, old_mode, old_power)
    hr.in_tune = True
    keyed = {"mx": None, "answered": 0, "ask": True}
    finished = False
    try:
        # The amp's automatic reports are on during the tune, for its SWR and
        # power result; reports_off() puts them back afterwards.
        rig.set_mode(args.tune_mode)
        time.sleep(0.3)
        rig.set_power(args.tune_power)
        hr.set_auto_report(True)
        # Give the radio time to act on both before keying: keyed while still
        # in DATA, it puts out no RF and the amp never sees a carrier.
        time.sleep(1.5)
        hr.read_messages()  # discard anything old
        hr.arm_tune()
        time.sleep(0.2)
        keyed = _key_and_wait(hr, rig, args)
        finished = True
    finally:
        rig.unkey()  # always, even if something above failed
        if not finished:
            reports_off(hr, args)  # interrupted: put them back now
            hr.in_tune = False
        _restore_radio(rig, args, old_mode, old_bw, old_power)
    return _finish_tune(hr, args, freq, keyed)


def _tune_allowed(hr, rig, args, freq):
    """False (with a log line) if a tune mustn't happen now."""
    if rig.ptt():
        log.warning("%s is already transmitting; skipping tune.", args.rig_name)
        return False
    # The HR-50 only tunes when it goes into transmit, which it doesn't in OFF
    # (seen on the radio: "the amp never went into transmit", left armed), and
    # a bypassed ATU has nothing to tune.
    mode = hr.amp_mode()
    if mode == "OFF":
        log.warning("Not tuning the HR-50: the amp is OFF (bypassed), so it can't "
                    "tune. For the %s's own ATU, use Tune %s.", args.rig_name,
                    args.rig_name)
        return False
    if hr.atu() == "BYPASS":
        log.warning("Not tuning the HR-50: its ATU is in bypass. Set it to Active "
                    "first.")
        return False
    seg = low_power_segment(freq)
    if seg:
        if mode not in AMP_NOT_AMPLIFYING:
            log.warning("Not tuning: %s is in the %s and the amp is %s. "
                        "Put the amp in QRP to tune here.",
                        "%.4f MHz" % (freq / 1e6), seg,
                        "in %s mode" % mode if mode else
                        "in an unknown mode (it didn't answer HRRX;)")
            return False
        log.info("In the %s; amp is in %s mode, so tuning is allowed.", seg, mode)
    modes = rig.modes()
    if args.tune_mode not in modes:
        log.error("The radio doesn't offer mode %r. Available: %s",
                  args.tune_mode, ", ".join(modes))
        return False
    return True


def _key_and_wait(hr, rig, args):
    """Key the radio until the amp says the tune is done or --tune-seconds
    pass. A transmitting HR-50 doesn't answer questions, so an amp that keeps
    answering "still armed" sees no RF: then unkey, set the mode again and
    retry once. Returns what was seen: the last report ("mx"), how often the
    amp answered while keyed ("answered"), and whether it was still being
    asked at the end ("ask")."""
    seen = {"mx": None, "answered": 0, "ask": True}
    for attempt in (1, 2):
        rig.set_ptt(True)
        t0 = time.time()
        time.sleep(1.0)  # let the ATU start
        seen["ask"], seen["answered"] = True, 0
        no_rf = False
        while time.time() - t0 < args.tune_seconds:
            if seen["ask"]:
                armed = hr.tune_armed()
                if armed is False:  # the amp says the tune is done
                    seen["answered"] += 1
                    break
                if armed is None:   # no answer: it's transmitting
                    seen["ask"] = False
                    log.debug("Amp doesn't answer HRTU; while keyed; staying "
                              "keyed for the full --tune-seconds.")
                else:
                    seen["answered"] += 1
                    if seen["answered"] >= 2:
                        no_rf = True  # still armed and answering: no carrier
                        break
            for msg in hr.read_messages():
                if msg.startswith("HRMX"):
                    seen["mx"] = msg
            time.sleep(0.3)
        if not no_rf or attempt == 2:
            return seen
        log.warning("The amp saw no RF from the %s; setting %s again and "
                    "retrying.", args.rig_name, args.tune_mode)
        rig.unkey()
        time.sleep(0.5)
        rig.set_mode(args.tune_mode)
        time.sleep(2.0)
    return seen


def _restore_radio(rig, args, old_mode, old_bw, old_power):
    """Put the radio's power, mode and filter back after a tune, and check."""
    time.sleep(0.15)
    for name, step in (("power", lambda: rig.set_power(old_power)),
                       ("mode", lambda: rig.set_mode(old_mode, old_bw or -1))):
        try:
            step()
        except Exception as e:
            log.error("Could not restore %s: %s", name, e)
        time.sleep(0.15)
    try:
        time.sleep(0.5)
        if rig.mode() != old_mode:
            log.warning("The %s is still in %s; setting it back to %s.",
                        args.rig_name, rig.mode(), old_mode)
            rig.set_mode(old_mode, old_bw or -1)
            time.sleep(1.0)
            if rig.mode() != old_mode:
                log.error("*** The %s did not go back to %s after tuning - "
                          "check the radio. ***", args.rig_name, old_mode)
    except Exception as e:
        log.error("Could not check the mode after tuning: %s", e)


def _finish_tune(hr, args, freq, keyed):
    """Read the result, put the amp's reports back, and log it honestly."""
    time.sleep(0.3)
    hr.clear()  # drop any junk picked up while transmitting
    still_armed = check_disarmed(hr, args)
    status = hr.tune_status()
    time.sleep(0.2)
    last_mx = keyed["mx"]
    for msg in hr.read_messages():  # the final report arrives after unkeying
        if msg.startswith("HRMX"):
            last_mx = msg
    reports_off(hr, args)
    hr.in_tune = False

    result = status[4:].strip() if status else "no result reported"
    # It kept answering while the radio was keyed: it never transmitted, and
    # HRTS; is the *last* tune's result, which may be an old one.
    never_keyed = (last_mx is None and keyed["answered"] >= 2 and keyed["ask"]) \
        or still_armed
    if never_keyed:
        result = "NOT tuned - the amp never went into transmit"
    swr = hrmx_swr(last_mx)[1] if last_mx else None
    limit = 2.0
    if swr and swr > limit:
        result = "NOT matched"  # the amp may still say "Tuned OK"
    no_rf = last_mx is not None and parse_hrmx(last_mx).get("P", "").strip() in ("0", "00")
    if no_rf:
        # Seen on 160m with no antenna there: "Timed Out", 0 W.
        result = "NOT tuned - no RF reached the amp (%s)" % result
    hr.last_tune = (time.time(), freq, result, last_mx)
    if last_mx:
        if no_rf:
            log.warning("*** Tune finished: %s. Check the %s and the antenna for "
                        "this band; to skip it, add the band to 'Never auto-tune "
                        "on'. ***", result, args.rig_name)
        elif result == "NOT matched":
            log.warning("*** Tune finished: NOT matched - SWR %.1f:1 is above "
                        "%.1f:1; %s ***", swr, limit, describe_hrmx(last_mx))
        else:
            log.info("Tune finished: %s; %s", result, describe_hrmx(last_mx))
        return last_mx
    if never_keyed:
        log.warning("*** Tune finished: NOT tuned - the amp never went into "
                    "transmit. The %s may not have put out RF (check that it "
                    "switched to %s, and its power). ***", args.rig_name,
                    args.tune_mode)
    else:
        log.info("Tune finished: %s; the amp sent no power/SWR report", result)
    return None


def reports_off(hr, args=None):
    """After a tune: the amp's automatic reports go back to what the session
    uses - off, unless --tx-reports (Last TX) keeps them on."""
    on = bool(args and getattr(args, "tx_reports", False))
    try:
        hr.set_auto_report(on)
    except Exception as e:
        log.error("Could not turn the amp's reports %s: %s", "on" if on else "off", e)


def check_disarmed(hr, args):
    """Ask the amp (now in receive, so it answers) whether a tune is still
    armed. An armed HR-50 tunes on the NEXT transmission, whatever sends it -
    e.g. VARA on the antenna. Returns True if it is still armed."""
    armed = hr.tune_armed()
    if armed:
        log.warning("*** The HR-50 is STILL ARMED to tune: it will tune on your "
                    "next transmission. Press Tune now again, or cancel the "
                    "tune on the amp's front panel. ***")
    return bool(armed)


# --------------------------------------------------------------------------
# Commands --ask may send. Each only reads a setting; none changes anything.
# (Some bare commands DO act - e.g. HRFW; resets the amp for a firmware update -
# so only these are allowed.)
READ_ONLY = {
    "HRMD": "keying mode",
    "HRAT": "ATU bypass/active",
    "HRRX": "status: mode, band, temperature, voltage",
    "HRBN": "band",
    "HRRP": "automatic transmit reports",
    "HRTS": "result of the last tune",
    "HRTP": "temperature",
    "HRVT": "supply voltage",
    "HRBR": "ACC port baud rate",
    "HRKX": "ACC port KX3 inverted data",
    # Documented for the Hardrock-500; may not exist on the HR-50 (no reply then).
    "HRST": "complete status (HR-500 command)",
    "HRAP": "is an ATU present? (HR-500 command)",
    "HRTT": "is the ATU tuning? (HR-500 command)",
}


def ask(hr, names):
    for name in names:
        r = hr.query(name + ";", wait=1.0, prefix="RX" if name == "HRRX" else name)
        print("%-5s (%s): %s" % (name, READ_ONLY[name],
                                  (r + ";") if r else "no reply"))


def list_ports():
    ports = list(serial.tools.list_ports.comports())
    if not ports:
        print("No serial ports found. Is the HR-50 on and plugged in?")
        return
    print("Serial ports (the HR-50 must be ON to appear):\n")
    for p in ports:
        print("  %s" % p.device)
        print("      %s" % (p.description or "-"))
        if p.manufacturer or p.serial_number:
            print("      maker: %s   serial no.: %s" % (p.manufacturer or "-",
                                                         p.serial_number or "-"))
    print("\nTip: unplug the amp's USB cable and run --list-ports again; the port "
          "that disappears is the HR-50.")




# --------------------------------------------------------------------------
# Options
# --------------------------------------------------------------------------
def build_parser():
    ap = argparse.ArgumentParser(description="version %s\n" % __version__ + __doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list-ports", action="store_true",
                    help="list serial ports and exit")
    ap.add_argument("--ask", metavar="CMD[,CMD...]",
                    help="read settings from the amp, print the replies and exit; "
                         "changes nothing. Allowed: " + ", ".join(sorted(READ_ONLY)))
    ap.add_argument("--amp-mode", choices=["off", "ptt", "cor", "qrp"],
                    help="set the amp's keying mode at Start, after the radio start "
                         "command and the power check (off = bypass, ptt, cor, qrp)")
    ap.add_argument("--atu", choices=["bypass", "active"],
                    help="set the amp's ATU to bypass or active at Start")
    ap.add_argument("--stop-amp-mode", choices=["off", "ptt", "cor", "qrp"],
                    help="set the amp's keying mode at Stop, before the radio stop "
                         "command (e.g. off, so the barefoot radio's power goes "
                         "straight through)")
    ap.add_argument("--stop-atu", choices=["bypass", "active"],
                    help="set the amp's ATU to bypass or active at Stop")
    ap.add_argument("--set-only", action="store_true",
                    help="with --amp-mode and/or --atu: set them and exit instead "
                         "of running")
    ap.add_argument("--port", help="HR-50 serial port, e.g. /dev/cu.usbserial-XXXX "
                    "(macOS) or /dev/serial/by-id/... (Linux). Required.")
    ap.add_argument("--baud", type=int, default=9600,
                    help="HR-50 USB baud rate (default 9600)")
    ap.add_argument("--startup-wait", type=float, default=2.0,
                    help="seconds to wait after opening the port (default 2)")
    ap.add_argument("--radio-port",
                    help="the radio's serial port, e.g. /dev/cu.usbserial-XXXX "
                         "(not the amp's). Needed unless rigctld is already running")
    ap.add_argument("--radio-model", type=int, default=2044,
                    help="Hamlib model number of the radio (default 2044 = KX2; "
                         "see 'rigctl -l')")
    ap.add_argument("--radio-baud", type=int, default=38400,
                    help="the radio's serial baud rate (default 38400)")
    ap.add_argument("--rigctld-port", type=int, default=4532,
                    help="TCP port rigctld listens on (default 4532); Winlink, VARA "
                         "etc. connect here too")
    ap.add_argument("--rigctld-host", default="127.0.0.1",
                    help="where rigctld is (default 127.0.0.1). The program only "
                         "starts rigctld on this computer")
    ap.add_argument("--dtr-rts", choices=["off", "leave"], default="off",
                    help="DTR and RTS on the radio's serial port, for a rigctld this "
                         "program starts: off (default; the radio can treat them as "
                         "PTT or a CW key) or leave (whatever the port opens with)")
    ap.add_argument("--rigctld-path", default="",
                    help="full path of rigctld if it isn't found automatically")
    ap.add_argument("--rigctld-verbose", type=int, default=0, choices=range(0, 6),
                    metavar="0-5",
                    help="how much rigctld itself reports (0 = its normal output, "
                         "5 = -vvvvv); shown with the program's log")
    ap.add_argument("--leave-rigctld", action="store_true",
                    help="leave the rigctld this program started running at Stop "
                         "(so Winlink etc. keep their radio connection)")
    ap.add_argument("--poll", type=float, default=0.5,
                    help="seconds between frequency polls (default 0.5)")
    ap.add_argument("--controls-poll", type=float, default=5.0,
                    help="seconds between reads of VFO, split, ATT, PRE, NB and PTT, "
                         "for the window's buttons (default 5; 0 = only after a press)")
    ap.add_argument("--radio-tx-poll", type=float, default=1.0,
                    help="seconds between PTT reads that catch the radio's own "
                         "transmissions and tunes, with its power and SWR, for the "
                         "Radio section's Last TX and Last Tune (default 1; 0 = off)")
    ap.add_argument("--mode-poll", type=float, default=2.0,
                    help="seconds between mode and filter reads, for the window "
                         "(default 2)")
    ap.add_argument("--settle", type=float, default=1.5,
                    help="frequency must be still this long before acting (default 1.5)")
    ap.add_argument("--tune", choices=["band", "never"], default="band",
                    help="tune automatically on a band change (default) or never")
    ap.add_argument("--tune-mode", default="AM",
                    help="mode used to make a carrier for tuning (default AM)")
    ap.add_argument("--max-power", type=float, default=1.0,
                    help="highest rig power allowed with the amp, in watts (default 1). "
                         "The program never sets more and turns the rig down if it "
                         "finds more.")
    ap.add_argument("--accept-over-5w", action="store_true",
                    help="needed for a --max-power above 5 W: more than 5 W into "
                         "the HR-50 while it amplifies is at your own risk")
    ap.add_argument("--qrp-atu", choices=["bypass", "active"], default=None,
                    help="in QRP: bypass (the radio's own ATU: the --radio-stop-cmd "
                         "commands, the HR-50's ATU bypassed) or active (the "
                         "HR-50's ATU: the --radio-start-cmd commands, the HR-50's "
                         "ATU active). No default: QRP is refused until it is set")
    ap.add_argument("--qsk", action="store_true",
                    help="the HR-50 has the QSK board installed (QRP maximum 5 W; "
                         "without it, the T/R relay: 20 W)")
    for grp, what in (("cw", "CW"), ("data", "data modes (DATA, PKT, DIG, RTTY)"),
                      ("ssb", "SSB, AM, FM and anything else")):
        ap.add_argument("--qrp-power-" + grp, type=float, default=None,
                        help="radio power in watts while the amp is in QRP, for %s. "
                             "Held there (never above). No default: QRP is refused "
                             "in these modes until it is set" % what)
    ap.add_argument("--tune-power", type=float, default=1.0,
                    help="rig power in watts while tuning (default 1; never more "
                         "than --max-power)")
    ap.add_argument("--tune-seconds", type=float, default=3.0,
                    help="time to stay keyed while tuning (default 3; the HR-50's "
                         "ATU typically tunes in under 1 s)")
    ap.add_argument("--no-tune", default="30m",
                    help="bands to never auto-tune on, comma-separated, e.g. "
                         "30m,60m (default 30m; 'none' tunes on every band). "
                         "The amp still switches band.")
    ap.add_argument("--power-check", type=float, default=2.0,
                    help="seconds between rig power checks (default 2)")
    ap.add_argument("--status-every", type=float, default=0.0,
                    help="also read the amp's mode, ATU, temperature and voltage this "
                         "often, in seconds, e.g. 60 (default 0 = only at Start, after "
                         "tunes and after changes). Each read first asks the radio "
                         "control program whether the radio is transmitting, and "
                         "skips the read if it is")
    ap.add_argument("--radio-start-cmd", default="",
                    help="raw radio commands to send at Start, before the power check, "
                         "e.g. KX2 'MN023;MP001;MN255;PC010;' (internal ATU off, 1 W). "
                         "No spaces")
    ap.add_argument("--radio-stop-cmd", default="",
                    help="raw radio commands to send at Stop, after the radio is "
                         "unkeyed and the amp is set for Stop, e.g. KX2 "
                         "'MN023;MP002;MN255;PC050;' (ATU on, 5 W). Not sent if the amp "
                         "didn't confirm --stop-amp-mode")
    ap.add_argument("--tx-reports", action="store_true",
                    help="keep the amp's automatic transmit reports on, to show power "
                         "and SWR after every transmission (Last TX). Off by default: "
                         "with them on, the HR-50 was seen in earlier testing to miss "
                         "the start of transmissions in COR mode")
    ap.add_argument("--hr50-off", action="store_true",
                    help="HR-50 control off: at Start the amp is set OFF with its "
                         "ATU bypassed (it must confirm), then left alone; the "
                         "radio has no power limit")
    ap.add_argument("--tune-in-data", action="store_true",
                    help="allow automatic tunes while the radio is in a data mode "
                         "(DATA/PKT/DIG). Off by default, so the program never keys "
                         "up in the middle of a Winlink or other data session.")
    ap.add_argument("--rig-name", default="KX2",
                    help="your radio's name, used in messages (default KX2)")
    ap.add_argument("--tune-now", action="store_true",
                    help="also tune at startup")
    ap.add_argument("-v", "--verbose", action="store_true",
                    help="show every command sent and reply received")
    if ADDON and hasattr(ADDON, "add_arguments"):
        ADDON.add_arguments(ap)
    return ap


YES = ("yes", "true", "1", "on")
LEAVE = ("", "leave alone", "none")


def args_from_settings(settings):
    """Options from the window's settings (strings, numbers, "yes"/"no"):
    every value converted the way the command line converts it, so both run
    the program with the same kind of options. Returns (args, error)."""
    ap = build_parser()
    args = ap.parse_args([])
    actions = {a.dest: a for a in ap._actions}
    for key, v in settings.items():
        act = actions.get(key)
        if act is None:
            setattr(args, key, v)  # the window's own settings (e.g. window_width)
            continue
        if isinstance(act, argparse._StoreTrueAction):
            v = str(v).strip().lower() in YES
        elif act.choices is not None and act.type is None:
            v = str(v or "").strip().lower()
            if v in LEAVE and act.default is None:
                v = None
        elif v is None or (isinstance(v, str) and not v.strip()):
            v = act.default
        elif act.type is not None:
            try:
                v = act.type(v)
            except (TypeError, ValueError):
                return None, "Setting %r: %r isn't a valid value." % (key, v)
        setattr(args, key, v)
    if args.radio_port and args.radio_port == args.port:
        return None, ("The radio's port and the HR-50's port are the same. "
                      "Choose each in Settings.")
    if not args.port:
        return None, "Choose the HR-50's serial port in Settings."
    err = check_args(args)
    return (None, err) if err else (args, None)


def check_args(args):
    """Normalize and check option values. Returns an error message or None."""
    names = {b[1] for b in BANDS}
    nt = args.no_tune
    if isinstance(nt, str):
        nt = {x.strip().lower() for x in nt.split(",")
              if x.strip() and x.strip().lower() != "none"}
    nt = {x if x.endswith("m") else x + "m" for x in nt}
    bad = nt - names
    if bad:
        return "--no-tune: unknown band(s) %s. Use e.g. 30m,60m" % ", ".join(sorted(bad))
    args.no_tune = nt
    for opt in ("radio_start_cmd", "radio_stop_cmd"):
        v = (getattr(args, opt, "") or "").strip()
        if any(c.isspace() for c in v):
            return "--%s can't contain spaces" % opt.replace("_", "-")
        setattr(args, opt, v)
    if args.max_power <= 0:
        return "--max-power must be more than 0"
    if args.max_power > OVER_5W and not args.accept_over_5w:
        return ("--max-power %g W: more than %g W into the HR-50 while it "
                "amplifies is at your own risk. If that's what you want, add "
                "--accept-over-5w (command line) or save it again in Settings "
                "and accept the warning (window)." % (args.max_power, OVER_5W))
    top = qrp_max(args)
    for grp in QRP_GROUPS:
        v = getattr(args, "qrp_power_" + grp, None)
        if v is None:
            continue
        name = "QRP power for %s (--qrp-power-%s)" % (QRP_GROUP_NAMES[grp], grp)
        if v <= 0:
            return "%s must be more than 0." % name
        if v > top + 1e-9:
            return ("%s: %g W is above the HR-50's QRP maximum of %g W (%s)."
                    % (name, v, top, "QSK board" if args.qsk else "T/R relay"))
    if args.tune_power > args.max_power:
        return ("--tune-power (%g W) can't be more than --max-power (%g W)"
                % (args.tune_power, args.max_power))
    return None


# --------------------------------------------------------------------------
# The follow loop, shared by the command line and the GUI
# --------------------------------------------------------------------------
class Follower:
    """Owns the amp, rigctld and its connection. Call start(), then step() repeatedly
    (it returns how long to wait before the next step), then stop().
    All calls must come from one thread."""

    def __init__(self, args, on_status=None):
        self.args = args
        self.on_status = on_status
        self.hr = None
        self.rig = None
        self.rigctld = None
        self.started = False        # start() completed
        self.cur_band = None        # the amp's band number
        self.sent_freq = None       # last frequency acted on
        self.pending, self.pending_since = None, 0.0  # waiting to settle
        self.first = True           # the first frequency after Start
        self.rig_errors = 0         # rigctld failures in a row
        self.last_power_check = 0.0
        self.last_status_read = 0.0
        self.last_mode_read = 0.0
        self.last_reports_off = 0.0
        self.last_controls_read = 0.0
        self._ptt_shown_at = 0.0   # time of the PTT reading the window shows
        self.amp_waiting = False   # the amp didn't answer at Start: keep asking
        self.amp_detached = False  # HR-50 control off: amp OFF + bypass, port closed
        # HR-50 control off and the amp not answering (powered off): barefoot,
        # no limit; it's set OFF as soon as it answers.
        self.amp_off_silent = False
        self.last_amp_probe = 0.0
        self.dead_controls = set()      # control reads that failed: not polled
        self.last_amp_check = 0.0
        self.last_amp_report = 0.0    # when the amp last sent a transmit report
        # What the radio was last set up for: "OFF" (Stop commands, no limit),
        # "IN_LINE" (Start commands, the limit) or "QRP" (the QRP setup).
        self.radio_set_for = None
        self.amp_unknown = False      # the amp's last mode check got no answer
        self.rtx = None                 # the radio's transmission being watched
        self.last_rtx_poll = 0.0
        self.radio_tune_at = None       # when Tune <radio> was pressed
        self.dead_meters = set()        # meter reads that failed: not tried again
        self.status = {
            "freq": None, "band": None, "rig_ok": None, "amp_ok": None,
            "rig_power": None, "amp_mode": None, "atu": None,
            "temp": None, "volts": None, "last_tune": None, "tuning": False,
            "rig_mode": None, "rig_bw": None, "rig_modes": [], "last_tx": None,
            # the radio buttons' states: vfo "VFOA"/"VFOB", and on/off for the rest
            "controls": {"vfo": None, "split": None, "att": None, "pre": None,
                         "nb": None, "ptt": None},
        }

    # ---- status ----------------------------------------------------------
    def _set(self, **kw):
        changed = False
        for k, v in kw.items():
            if self.status.get(k) != v:
                self.status[k] = v
                changed = True
        if changed and self.on_status:
            self.on_status(dict(self.status))

    def _note_tune(self):
        lt = self.hr.last_tune
        if lt:
            t, freq, result, mx = lt
            self._set(last_tune={"time": t, "freq": freq, "result": result,
                                 "report": parse_hrmx(mx) if mx else None})
        try:
            self.read_amp_status()  # right after a tune the amp is receiving
        except (RIG_ERRORS + (serial.SerialException,)):
            pass

    def _radio_idle_for(self, now):
        """Seconds since the radio was last seen transmitting or the amp last
        reported a transmission (0 while Stentor has it keyed)."""
        if self.rig.keyed:
            return 0.0
        return now - max(self.rig.keyed_seen_at, self.last_amp_report)

    def _read_amp_mode(self, keep_if_none=False):
        """The amp's keying mode from HRRX (with its temperature and voltage),
        or HRMD if that doesn't answer; None if neither does. keep_if_none:
        no answer leaves the last known mode shown (the loop's own check
        sets it to unknown, so the limit applies)."""
        st = self.hr.rx_status()
        if st and "temp" in st:
            self._set(temp=st["temp"], volts=st["volts"], amp_ok=True)
        m = self.hr.amp_mode(rx=st)
        if m is not None or not keep_if_none:
            self._set(amp_mode=m)
        return m

    def read_amp_status(self):
        """Read keying mode, temperature, voltage and ATU state."""
        if not self.hr:
            return
        self._read_amp_mode(keep_if_none=True)
        a = self.hr.query("HRAT;", wait=0.7)
        if a:
            v = a[4:].strip()
            self._set(atu=HR50.ATU_NAMES.get(int(v), v) if v.isdigit() else v)

    # ---- life cycle --------------------------------------------------------
    def start(self):
        a = self.args
        log.info("Stentor version %s", __version__)
        log.info("Opening HR-50 on %s at %d baud", a.port, a.baud)
        self.hr = HR50(a.port, a.baud, a.startup_wait)  # may raise SerialException
        self.rigctld = RigctldProcess(a)
        try:
            self.rigctld.start()  # may raise RigError
        except Exception:
            self.hr.close()
            self.hr = None
            raise
        self.rig = make_rig(a)
        log.info("Radio control: %s", self.rig.url)

        self.cur_band = self.hr.get_band()
        if self.cur_band is None:
            self._set(amp_ok=False)
            self.amp_waiting = True
            if a.hr50_off:
                self._off_silent()
            else:
                log.warning("*** The HR-50 doesn't answer: is it switched on? The %s "
                            "stays at or below the %g W limit, and Stentor sets the "
                            "amp up as soon as it answers. (Or check its port and "
                            "baud rate.) ***", a.rig_name, a.max_power)
        else:
            self._set(amp_ok=True)
            log.info("HR-50 is on band number %d", self.cur_band)
            if a.hr50_off:     # HR-50 control off: never set up, just bypassed
                self._detach_amp()
        log.info("%s power limit: %g W", a.rig_name, a.max_power)
        log.info("Never auto-tuning on: %s",
                 ", ".join(sorted(a.no_tune)) if a.no_tune else "(no bands)")
        try:
            fw = self.rig.firmware()
        except RIG_ERRORS as e:
            fw = {}
            log.debug("Firmware read failed: %s", e)
        if fw:
            log.info("%s firmware: %s", a.rig_name,
                     ", ".join("%s %s" % kv for kv in fw.items()))
        self._set(rig_firmware=fw)
        if self.amp_switched_off():   # HR-50 control off: set up barefoot
            self.send_radio_cmd(a.radio_stop_cmd, "stop")
            self.radio_set_for = "OFF"
        else:
            self.send_radio_cmd(a.radio_start_cmd, "start")
            self.radio_set_for = "IN_LINE"
        p = self._hold_power()   # the limit, unless the HR-50 control is off
        self.last_power_check = self.last_status_read = time.time()
        self.started = True
        if not self.amp_waiting and not self.amp_detached:
            self._amp_at_start(p)  # after the radio is at its low power
            self._reports_off()
            self.read_amp_status()  # once at start; again after tunes and changes
        try:
            self._set(rig_modes=self.rig.modes())
        except RIG_ERRORS as e:
            log.warning("Could not read the %s's modes: %s", a.rig_name, e)
        self.read_rig_mode()
        if not self.amp_waiting and not self.amp_detached:
            self._follow_amp(self.status.get("amp_mode"))  # e.g. found in QRP
        self.read_controls()

    def _amp_to(self, mode, p):
        """Set the amp's keying mode. A mode that amplifies (PTT, COR) is set
        only if the radio's power p (W, None if unknown) is at or below the
        limit, so the amp never amplifies a barefoot radio. True if set."""
        a = self.args
        if mode.upper() not in AMP_NOT_AMPLIFYING and (p is None or
                                                       p > a.max_power + 0.05):
            log.warning("*** Not setting the amp to %s: the %s's power is %s, not "
                        "at or below the %g W limit. ***", mode.upper(), a.rig_name,
                        "unknown" if p is None else "%g W" % p, a.max_power)
            return False
        self.hr.set_mode(mode)
        return True

    def _hold_power(self, quiet=False, freq_age=0.0):
        """The radio's power, turned down first to the limit - or in QRP to
        the QRP power for its mode - unless the amp is bypassed (OFF), when
        there is no limit. None if it can't be read."""
        if self.amp_bypassed():
            return self._read_power(freq_age=freq_age)
        q = self._qrp_cap()
        self._set(qrp_cap=q[0] if q else None)
        if q is not None:
            p = enforce_max_power(self.rig, self.args, quiet=quiet, freq_age=freq_age,
                                  limit=q[0], what="the QRP %s setting of %%g W" % q[1])
        else:
            p = enforce_max_power(self.rig, self.args, quiet=quiet, freq_age=freq_age)
        if p is not None:
            self._set(rig_power=p)
        return p

    def _qrp_cap(self):
        """(watts, mode name) while the radio is set up for QRP and the amp is
        in QRP, else None (the limit applies)."""
        if self.radio_set_for != "QRP" or self.status.get("amp_mode") != "QRP":
            return None
        g = qrp_group(self.status.get("rig_mode"))
        w = getattr(self.args, "qrp_power_" + g, None)
        return (w, QRP_GROUP_NAMES[g]) if w is not None else None

    def _qrp_missing(self, mode=None):
        """The QRP settings still empty for the radio's mode (names for the
        log), or [] if QRP can be used."""
        a = self.args
        g = qrp_group(mode if mode is not None else self.status.get("rig_mode"))
        miss = []
        if not a.qrp_atu:
            miss.append("Amp ATU in QRP")
        if getattr(a, "qrp_power_" + g, None) is None:
            miss.append("QRP power for %s" % QRP_GROUP_NAMES[g])
        return miss

    def _enter_qrp(self, panel):
        """QRP: the amp to QRP first (it must confirm), then the radio: with
        --qrp-atu bypass the Stop commands (its own ATU on) and the HR-50's ATU
        bypassed; with active the Start commands (its ATU off) and the HR-50's
        ATU active; then the QRP power for its mode. If a QRP setting is empty
        it's refused - and an amp put in QRP on its front panel is set OFF.
        panel: the amp went into QRP on its own (front panel)."""
        a = self.args
        miss = self._qrp_missing()
        if miss:
            log.warning("*** Not using QRP: fill in %s in Settings (Amplifier "
                        "section) first.%s ***", " and ".join(miss),
                        " The amp is in QRP, which Stentor didn't set; setting "
                        "it OFF." if panel else "")
            if panel:
                self._amp_off_and_follow()
            return False
        if self.status.get("amp_mode") != "QRP":
            if not self.hr.set_mode("qrp"):
                self.read_amp_status()
                return False
            self.read_amp_status()
            if self.status.get("amp_mode") != "QRP":
                log.error("*** The amp didn't confirm QRP; the %s stays at or "
                          "below %g W. ***", a.rig_name, a.max_power)
                return False
        if panel:
            log.info("The amp is in QRP, which Stentor didn't set (front panel?); "
                     "setting the %s up for QRP.", a.rig_name)
        if a.qrp_atu == "bypass":
            self.send_radio_cmd(a.radio_stop_cmd, "stop")
        else:
            self.send_radio_cmd(a.radio_start_cmd, "start")
        self.hr.set_atu(a.qrp_atu)
        self.radio_set_for = "QRP"
        self._set_qrp_power()
        self.read_amp_status()
        return True

    def _set_qrp_power(self):
        """Set the radio to the QRP power for its mode (raised or lowered)."""
        q = self._qrp_cap()
        self._set(qrp_cap=q[0] if q else None)
        if q is None:
            return
        try:
            if abs(self.rig.power() - q[0]) > 0.05:
                self.rig.set_power(q[0])
            log.info("%s power set to %g W (QRP, %s).", self.args.rig_name, q[0], q[1])
        except RIG_ERRORS as e:
            log.warning("Could not set the %s's QRP power: %s", self.args.rig_name, e)
        self._read_power()

    def _amp_off_and_follow(self):
        """The amp to OFF; once it confirms, the radio Stop commands."""
        if self.hr.set_mode("off"):
            self.read_amp_status()
            if self.amp_bypassed():
                self._radio_for_amp(in_line=False)
                self.radio_set_for = "OFF"
                return True
        self.read_amp_status()
        return False

    def _follow_amp(self, mode):
        """Set the radio up for the amp's mode, if it isn't already: OFF - the
        Stop commands; QRP - see _enter_qrp; PTT, COR (or unknown) - the
        limit at once, then the Start commands."""
        if self.amp_detached or not self.hr:
            return
        if mode is None:
            # No answer (it may be busy transmitting): unknown, so the limit
            # applies (see _hold_power), but nothing is sent to the radio - its
            # commands mid-transmission would do more harm than good.
            self.amp_unknown = True
            return
        cat = amp_category(mode)
        if cat == self.radio_set_for:
            if self.amp_unknown and cat == "QRP":
                self._set_qrp_power()   # the limit held it down meanwhile
            self.amp_unknown = False
            return
        self.amp_unknown = False
        a = self.args
        if cat == "QRP":
            self._enter_qrp(panel=True)
        elif cat == "OFF":
            log.info("The amp is OFF; setting the %s up without it.", a.rig_name)
            self._radio_for_amp(in_line=False)
            self.radio_set_for = "OFF"
        else:
            p = enforce_max_power(self.rig, a)   # first: it may be amplifying now
            self._set(rig_power=p)
            log.info("The amp is %s; setting the %s up for it.",
                     "in %s mode" % mode if mode else "in an unknown mode",
                     a.rig_name)
            self._radio_for_amp(in_line=True)
            self.radio_set_for = "IN_LINE"
            self._hold_power()

    def _look_for_amp(self, now):
        """The HR-50 didn't answer at Start (switched off?): ask it every few
        seconds, never while the radio is keyed, and set it up once it answers.
        Until then the radio stays at the limit: an HR-50 switched on comes
        up in the mode it had, which can be COR."""
        if now - self.last_amp_probe < AMP_PROBE_EVERY or self.status.get("tuning"):
            return
        self.last_amp_probe = now
        if self.rig.ptt(max_age=1.0):
            return
        band = self.hr.get_band(tries=1)
        if band is None:
            return
        a = self.args
        self.amp_waiting = False
        self._set(amp_ok=True)
        if a.hr50_off:
            log.info("The HR-50 answers now; setting it OFF (HR-50 control off).")
            if self._detach_amp():
                self._radio_for_amp(in_line=False)
                self.radio_set_for = "OFF"
            return
        log.info("The HR-50 answers now (band number %d); setting it up.", band)
        p = enforce_max_power(self.rig, a)
        self._set(rig_power=p)
        self.cur_band = band
        self.sent_freq = None   # send it the frequency and band again
        self.first = True       # as at Start: no automatic tune for this one
        self._amp_at_start(p)
        self._reports_off()
        self.read_amp_status()
        self._follow_amp(self.status.get("amp_mode"))

    def _amp_at_start(self, p):
        """--amp-mode / --atu at Start; p is the radio's power after the start
        commands and the power check."""
        a = self.args
        if a.amp_mode:
            self._amp_to(a.amp_mode, p)
        if a.atu:
            self.hr.set_atu(a.atu)

    def _amp_at_stop(self):
        """--stop-amp-mode / --stop-atu, before the radio stop command. Returns
        False if the amp didn't confirm the mode (so the radio stays at low
        power rather than driving an amp that may still be amplifying)."""
        a = self.args
        if not (a.stop_amp_mode or a.stop_atu):
            return True
        if self.amp_switched_off():
            return True  # HR-50 control off: already OFF (or powered off)
        if not self.hr:
            log.warning("The HR-50 isn't open; can't set its mode for Stop.")
            return not a.stop_amp_mode
        ok = True
        try:
            if a.stop_amp_mode:
                ok = self.hr.set_mode(a.stop_amp_mode)
            if a.stop_atu:
                self.hr.set_atu(a.stop_atu)
        except Exception as e:
            log.error("Could not set the amp for Stop: %s", e)
            ok = not a.stop_amp_mode
        return ok

    def send_radio_cmd(self, text, when):
        """Send raw radio commands (if set), never while transmitting. The
        effect is checked afterwards by the power check, not trusted."""
        if not text:
            return
        try:
            if self.rig.ptt():
                log.warning("%s is transmitting; not sending the %s commands.",
                            self.args.rig_name, when)
                return
            try:
                self.rig.raw(text)
                log.info("Sent the %s commands to the %s: %s", when,
                         self.args.rig_name, text)
            except RigError as e:
                # rigctld may report an error just because the radio sent no
                # reply; the commands may still have been sent.
                log.info("Sent the %s commands to the %s: %s (rigctld said: %s)",
                         when, self.args.rig_name, text, e)
            time.sleep(1.5)  # let the radio act on them
            try:
                log.info("%s power is now %g W.", self.args.rig_name, self.rig.power())
            except RIG_ERRORS:
                pass
        except RIG_ERRORS as e:
            log.error("Could not send the %s commands: %s", when, e)

    def _reports_off(self, why=None):
        if not self.hr:
            return
        self._set_reports(why)

    def _set_reports(self, why=None):
        """Set the amp's automatic transmit reports for the session: off, or on
        with --tx-reports (Last TX). With them on, the HR-50 was seen in earlier
        testing to miss the start of transmissions in COR mode, so they're off by
        default and tunes turn them on for their few seconds only. Sent without
        asking first, so it works even if the amp doesn't answer the question."""
        if self.args.tx_reports:
            self.hr.set_auto_report(True)
            if not why:
                log.info("Amp transmit reports are on (Last TX). If a transmission "
                         "is ever missed, turn them off in Settings.")
            return
        self.hr.set_auto_report(False)
        if why:
            log.warning("The amp sent a transmit report (%s), so its automatic "
                        "reports were on; turned them off.", why)

    def stop(self):
        a = self.args
        if self.rig:
            try:
                if self.rig.ptt():
                    self.rig.unkey()
            except Exception:
                pass
        amp_ok = self._amp_at_stop() if self.started else True  # before stop cmds
        if self.rig:
            if a.radio_stop_cmd and self.started:
                if amp_ok:
                    self.send_radio_cmd(a.radio_stop_cmd, "stop")
                else:
                    log.warning("*** Not sending the stop commands: the amp didn't "
                                "confirm %s mode, so the %s stays at low power. ***",
                                a.stop_amp_mode.upper(), a.rig_name)
            self.rig._close()
        if self.hr:
            if a.tx_reports and self.started:
                try:
                    self.hr.set_auto_report(False)  # leave the amp as it was
                except Exception:
                    pass
            self.hr.close()
            self.hr = None
        if self.rigctld:
            if a.leave_rigctld and self.rigctld.owned:
                log.info("Leaving rigctld running (--leave-rigctld).")
                self.rigctld.owned = False
            self.rigctld.stop()
            self.rigctld = None

    # ---- actions (for the GUI) ----------------------------------------------
    def stop_amp(self):
        """HR-50 control off: the amp to OFF with its ATU bypassed (it must
        confirm OFF), then let go of its port. The radio keeps running, without
        the power limit, and the amp is left alone until start_amp()."""
        if self.amp_switched_off() or not self.hr:
            return
        if self.status.get("tuning"):
            log.warning("Not stopping the HR-50 control while tuning.")
            return
        if self.rig.ptt():
            log.warning("Not stopping the HR-50 control while transmitting.")
            return
        silent = self.amp_waiting or self.hr.get_band(tries=1) is None
        if silent or self._detach_amp():
            if silent:
                self._off_silent()
            self._radio_for_amp(in_line=False)
            self.radio_set_for = "OFF"

    def _detach_amp(self):
        """The amp to OFF with its ATU bypassed; once it confirms OFF, close
        its port and leave it alone (no power limit). True if done."""
        a = self.args
        if not self.hr.set_mode("off"):
            log.error("*** The HR-50 didn't confirm OFF; its control stays on (and "
                      "the %s at or below %g W). ***", a.rig_name, a.max_power)
            self.read_amp_status()
            return False
        self.hr.set_atu("bypass")
        if a.tx_reports:
            try:
                self.hr.set_auto_report(False)
            except serial.SerialException:
                pass
        self.hr.close()
        self.hr = None
        self.amp_detached = True
        self.amp_off_silent = False
        self.amp_waiting = False
        self.args.hr50_off = True
        self.radio_set_for = None   # the caller sends the Stop commands
        self._set(amp_detached=True, amp_ok=None, amp_mode="OFF", atu="BYPASS",
                  tuning=False)
        log.info("HR-50 control off: the amp is OFF with its ATU bypassed, and "
                 "Stentor has let go of its port. No power limit on the %s until "
                 "the HR-50 control is on again.", a.rig_name)
        return True

    def start_amp(self):
        """HR-50 control on: open its port again and carry on with it as it is - its
        mode and ATU aren't changed. Band following resumes, and the power
        limit applies again unless the amp is OFF."""
        a = self.args
        if self.amp_off_silent:
            # Back on, but the amp still doesn't answer: the limit at once and
            # the Start commands, then set up as soon as it answers.
            self.amp_off_silent = False
            a.hr50_off = False
            self._set(amp_detached=False, amp_ok=False)
            p = enforce_max_power(self.rig, a)
            self._set(rig_power=p)
            self._radio_for_amp(in_line=True)
            self.radio_set_for = "IN_LINE"
            self._hold_power()
            log.warning("*** HR-50 control on, but the HR-50 doesn't answer: the "
                        "%s stays at or below %g W until it does. ***",
                        a.rig_name, a.max_power)
            return
        if not self.amp_detached:
            return
        hr = HR50(a.port, a.baud, a.startup_wait)  # may raise SerialException
        band = hr.get_band()
        if band is None:
            hr.close()
            log.warning("*** The HR-50 doesn't answer: is it switched on? Its "
                        "control stays off. ***")
            return
        a.hr50_off = False
        self.hr = hr
        self.amp_detached = False
        self.cur_band = band
        self._set(amp_detached=False, amp_ok=True, amp_mode=None, atu=None)
        self.read_amp_status()       # its mode and ATU, as they are
        self._reports_off()          # transmit reports as set (Last TX)
        self.radio_set_for = "OFF"   # set up barefoot while the control was off
        self._follow_amp(self.status.get("amp_mode"))
        self.sent_freq = None        # send it the frequency and band again
        self.first = True            # no automatic tune for that one
        log.info("HR-50 control on: amp left in %s, ATU %s.",
                 self.status.get("amp_mode") or "an unknown mode",
                 (self.status.get("atu") or "unknown").title())

    def _amp_stopped(self, what):
        """True (and says so) if the HR-50 control is off."""
        if self.amp_switched_off():
            log.warning("Not %s: the HR-50 control is off (switch it on first).",
                        what)
            return True
        return False

    def tune_here(self):
        """Tune now at the current frequency (a deliberate request, so it also
        works on --no-tune bands; the 60m segment rule still applies)."""
        if self._amp_stopped("tuning the HR-50"):
            return
        f = self.sent_freq or self.pending
        if not f or self._amp_band(f)[0] is None:
            log.warning("No HR-50 band frequency yet; can't tune.")
            return
        self._set(tuning=True)
        try:
            tune(self.hr, self.rig, self.args, f)
            self._note_tune()
            self.hr.read_messages()
        finally:
            self._set(tuning=False)
            self.last_rtx_poll = time.time()  # its keying isn't for Last TX

    def radio_tune(self):
        """Start the radio's own ATU tune (Hamlib's TUNE operation). Only while
        the amp is bypassed: the radio tunes at its own tune power, which this
        program doesn't hold to the limit, so it must not drive the amp."""
        a = self.args
        if self.status.get("tuning"):
            log.warning("Not starting a %s tune while the HR-50 is tuning.", a.rig_name)
            return
        if self.rig.ptt():
            log.warning("Not starting a %s tune while transmitting.", a.rig_name)
            return
        mode = "OFF" if self.amp_detached else self.hr.amp_mode()
        self._set(amp_mode=mode)
        if mode != "OFF":
            log.warning("*** Not tuning the %s: the amp is %s. The %s tunes at its own "
                        "tune power, which may be above %g W, so its tune is only "
                        "allowed with the amp OFF (e.g. HR50 Off). ***", a.rig_name,
                        "in %s mode" % mode if mode else "in an unknown mode",
                        a.rig_name, a.max_power)
            return
        self.rig.vfo_op("TUNE")
        self.radio_tune_at = time.time()  # its transmission becomes Last Tune
        log.info("%s ATU tune started (the result shows on the radio; if its ATU "
                 "is set to bypass, it won't tune).", a.rig_name)

    METERS = (("watts", "RFPOWER_METER_WATTS"), ("swr", "SWR"))

    def watch_radio_tx(self, freq):
        """One look at the radio's PTT. While it transmits, read its power and
        SWR meters; when it stops, the transmission becomes the Radio section's
        Last TX - or Last Tune, if it followed Tune <radio>."""
        now = time.time()
        prev, self.last_rtx_poll = self.last_rtx_poll, now
        try:
            keyed = bool(self.rig.ptt())
        except RIG_ERRORS:
            return
        if not keyed and self.rtx is None and self.rig.keyed_seen_at > prev:
            # Another read (e.g. the bypass check) saw a transmission that was
            # over by now: count it, without meter readings.
            tune = self.radio_tune_at is not None and now - self.radio_tune_at < 10
            self.rtx = {"kind": "tune" if tune else "tx", "time": now,
                        "freq": freq, "watts": None, "swr": None}
        if keyed:
            if self.rtx is None:
                tune = (self.radio_tune_at is not None
                        and now - self.radio_tune_at < 10)
                self.rtx = {"kind": "tune" if tune else "tx", "time": now,
                            "freq": freq, "watts": None, "swr": None}
            for key, level in self.METERS:
                if level in self.dead_meters:
                    continue
                try:
                    v = self.rig.level(level)
                except RIG_ERRORS as e:
                    self.dead_meters.add(level)
                    log.warning("The %s didn't answer the %s read (%s); not reading "
                                "it again until the next Start.", self.args.rig_name,
                                level, e)
                    continue
                if key == "watts":
                    self.rtx["watts"] = max(v, self.rtx["watts"] or 0.0)
                elif v >= 1.0:
                    self.rtx["swr"] = v
            return
        if self.rtx is not None:
            r, self.rtx = self.rtx, None
            r["time"] = now
            if r["kind"] == "tune":
                self.radio_tune_at = None  # the next transmission is your own
                self._set(radio_last_tune=r)
            else:
                self._set(radio_last_tx=r)
            log.info("%s %s: %s", self.args.rig_name,
                     "tune" if r["kind"] == "tune" else "transmission", describe_meters(r))
        elif self.radio_tune_at is not None and now - self.radio_tune_at >= 10:
            self.radio_tune_at = None
            log.warning("No transmission seen from the %s's tune: it didn't transmit "
                        "(no TX on this band, or its ATU set to bypass?) or was over "
                        "in under a quarter of a second.", self.args.rig_name)

    # ---- the window's radio buttons -------------------------------------------
    CONTROLS = {  # button -> (read, change); each reads/sets one thing via rigctld
        "split": (lambda r: r.split(), lambda r, on: r.set_split(on)),
        "att": (lambda r: r.level("ATT") > 0,
                lambda r, on: r.set_level("ATT", r.step("attenuator") if on else 0)),
        "pre": (lambda r: r.level("PREAMP") > 0,
                lambda r, on: r.set_level("PREAMP", r.step("preamp") if on else 0)),
        "nb": (lambda r: r.nb(), lambda r, on: r.set_nb(on)),
    }

    def _temp_volts_from(self, rep):
        """Keep Temp and Volts current from a transmit report (it carries
        both), without asking the amp anything. The report's temperature has
        no unit: the one from the amp's last status read is kept."""
        t, v = rep.get("T", "").strip(), rep.get("V", "").strip().rstrip("Vv")
        if t.isdigit():
            old = str(self.status.get("temp") or "")
            unit = old[-1] if old[-1:] in ("F", "C") else ""
            self._set(temp=t + unit)
        try:
            float(v)
            self._set(volts=v)
        except ValueError:
            pass

    def _note_tx(self, mx, prev_report=0.0):
        """Say whether this program had the radio keyed for a transmission the
        amp reported, so one keyed by something else stands out.
        prev_report: when the amp sent the report before this one."""
        if self.rig.keyed:
            return  # PTT button: expected
        seen = max(getattr(self.rig, "keyed_seen_at", 0) or 0, prev_report or 0)
        # Seen keyed lately, or part of a run of reports (a session's short
        # acknowledgements can be too brief for the PTT reading to catch).
        if time.time() - seen <= TX_SEEN_WINDOW:
            # Keyed by another program (VARA, fldigi...) but seen on the radio:
            # expected, so not in the log each time.
            log.debug("Amp reported a transmission the %s was seen making: %s",
                      self.args.rig_name, describe_hrmx(mx))
            return
        ago = ("%.0f s ago" % (time.time() - self.rig.last_unkey)
               if self.rig.last_unkey else "never, this run")
        log.info("Amp reported a transmission Stentor didn't key and didn't see "
                 "the %s make (Stentor last unkeyed the radio %s): %s",
                 self.args.rig_name, ago, describe_hrmx(mx))

    def read_controls(self):
        """Read the radio buttons' states (each on its own: one the radio
        can't report just shows as unknown)."""
        self.last_controls_read = time.time()
        got = dict(self.status["controls"])
        for name, getter in [("vfo", lambda r: r.vfo()),
                             ("ptt", lambda r: bool(r.ptt(max_age=1.0)))] + \
                [(k, v[0]) for k, v in self.CONTROLS.items()]:
            if name in self.dead_controls:
                continue
            try:
                got[name] = getter(self.rig)
            except RIG_ERRORS as e:
                # Don't keep asking: on a KX2, Hamlib's NB read failed on every
                # try, and each failed read flickered the radio's TX LED.
                got[name] = None
                self.dead_controls.add(name)
                self._set(dead_controls=sorted(self.dead_controls))
                log.warning("The %s didn't answer the %s read (%s); not reading "
                            "it again until the next Start.", self.args.rig_name,
                            name.upper(), e)
        self._set(controls=got)

    def rig_button(self, name):
        """One of the window's radio buttons: vfoa, vfob, ab, split, att, pre,
        nb or ptt."""
        a = self.args
        if self.status.get("tuning"):
            log.warning("Not changing the radio while tuning.")
            return
        keyed = bool(self.rig.ptt())
        if name != "ptt" and keyed:
            log.warning("Not changing the radio while it's transmitting.")
            return
        if name in ("vfoa", "vfob"):
            self.rig.set_vfo("VFOA" if name == "vfoa" else "VFOB")
            log.info("%s on %s.", a.rig_name, "VFO A" if name == "vfoa" else "VFO B")
        elif name == "ab":
            mfg = self.rig.radio_name()[0].lower()
            if not (mfg.startswith("elecraft") or mfg.startswith("kenwood")):
                log.warning("A/B swap needs an Elecraft or Kenwood radio.")
                return
            self.rig.swap_ab()
            log.info("%s: VFO A and B swapped.", a.rig_name)
        elif name in self.CONTROLS:
            if name in self.dead_controls:
                log.warning("%s can't be changed: the %s didn't answer its read "
                            "(see above).", name.upper(), a.rig_name)
                return
            getter, setter = self.CONTROLS[name]
            on = not getter(self.rig)
            setter(self.rig, on)
            log.info("%s %s %s.", a.rig_name, name.upper(), "on" if on else "off")
        elif name == "ptt":
            if keyed:
                self.rig.unkey()
                log.info("%s unkeyed (PTT button).", a.rig_name)
            else:
                p = self._hold_power()  # never key above the limit
                if p is None:
                    log.warning("Not keying: couldn't read the %s's power.", a.rig_name)
                    return
                self.rig.set_ptt(True)
                log.warning("%s keyed by the PTT button (%g W). Press PTT again "
                            "to unkey.", a.rig_name, p)
        else:
            log.error("Unknown radio button %r.", name)
            return
        time.sleep(0.2)
        self.read_controls()
        self.read_rig_mode()

    def amp_bypassed(self):
        """True only when the amp is known to be OFF (bypassed), or its control
        is off (which puts it OFF, or it's powered off). Only then may the radio
        run above the power limit."""
        return self.amp_switched_off() or self.status.get("amp_mode") == "OFF"

    def amp_switched_off(self):
        """The HR-50 control is off: the amp confirmed OFF and let go of, or not
        answering (powered off) and to be set OFF when it does."""
        return self.amp_detached or self.amp_off_silent

    def _off_silent(self):
        """HR-50 control off, but the amp doesn't answer (powered off): run the
        radio barefoot (the caller sends the Stop commands). It's still looked
        for, and set OFF as soon as it answers."""
        self.amp_off_silent = True
        self.amp_waiting = True
        self.args.hr50_off = True
        self._set(amp_detached=True, amp_ok=False, amp_mode=None, atu=None,
                  tuning=False)
        log.warning("The HR-50 doesn't answer (powered off?). The HR-50 control is "
                    "off, so the %s runs without the amp and without the power "
                    "limit. If the amp is switched on, Stentor sets it OFF within "
                    "a few seconds.", self.args.rig_name)

    def command_button(self, label, text, amp=""):
        """One of your own buttons: send its radio commands. amp "" holds the
        radio to the power limit afterwards (unless the amp is bypassed);
        "off" bypasses the amp and its ATU first, then lifts the limit;
        "on" brings the radio to the limit first, then sets the amp to its
        --amp-mode (COR unless that is PTT) and its ATU to --atu (Bypass or
        Active; left alone if --atu isn't set)."""
        a = self.args
        if self.status.get("tuning"):
            log.warning("Not sending %r while tuning.", label)
            return
        if self.rig.ptt():
            log.warning("Not sending %r while the %s is transmitting.", label, a.rig_name)
            return
        if amp == "on" and self._amp_stopped("sending %r" % label):
            return
        if amp == "off" and self.hr and not self.amp_switched_off():
            # (HR-50 control off: already OFF, or powered off)
            self.hr.set_mode("off")
            self.hr.set_atu("bypass")
            self.read_amp_status()
            if not self.amp_bypassed():
                log.warning("*** Not sending %s: the amp didn't confirm OFF, so the "
                            "%s stays at or below %g W. ***", label, a.rig_name,
                            a.max_power)
                return
        if text:
            self._send_button(label, text)
        if amp == "off":
            self.radio_set_for = "OFF"
        elif amp == "on":
            self.radio_set_for = "IN_LINE"
        # A button may have set the radio higher. Amp On: turn it down even if
        # the amp is bypassed now, since it's about to amplify.
        if amp == "on":
            p = enforce_max_power(self.rig, a)
            if p is not None:
                self._set(rig_power=p)
        else:
            p = self._hold_power()
        if amp == "off":
            log.info("Amp bypassed: no power limit until it amplifies again "
                     "(the %s is at %s).", a.rig_name,
                     "unknown power" if p is None else "%g W" % p)
        elif amp == "on":
            if self._amp_to(a.amp_mode if a.amp_mode in ("ptt", "cor") else "cor", p):
                if a.atu:
                    self.hr.set_atu(a.atu)
            self.read_amp_status()
        self.read_rig_mode()
        self.read_controls()

    def _send_button(self, label, text):
        try:
            self.rig.raw(text)
        except RigError as e:
            log.info("%s: rigctld said %s", label, e)
        log.info("Sent %s: %s", label, text)
        time.sleep(0.3)

    def _read_power(self, freq_age=0.0):
        try:
            p = self.rig.power(freq_age=freq_age)
            self._set(rig_power=p)
            return p
        except RIG_ERRORS:
            return None

    def read_rig_mode(self):
        try:
            mode, bw = self.rig.mode_bw()
            before = self.status.get("rig_mode")
            self._set(rig_mode=mode, rig_bw=bw, rig_filters=self.filter_choices(mode))
        except RIG_ERRORS:
            return
        finally:
            self.last_mode_read = time.time()
        if (before and qrp_group(before) != qrp_group(mode)
                and self.radio_set_for == "QRP"
                and self.status.get("amp_mode") == "QRP"):
            self._qrp_mode_changed(mode)

    def _qrp_mode_changed(self, mode):
        """In QRP the radio's mode changed group (CW, Data, SSB): its QRP
        power - or, if that one is empty, the amp OFF."""
        miss = self._qrp_missing(mode)
        if miss:
            log.warning("*** The %s is now in %s, but %s is empty in Settings "
                        "(Amplifier section); setting the amp OFF. ***",
                        self.args.rig_name, mode, " and ".join(miss))
            try:
                self._amp_off_and_follow()
            except serial.SerialException:
                pass
            return
        self._set_qrp_power()

    def filter_choices(self, mode):
        """Filter widths to offer for a mode (Hz): the KX2's and KX3's own
        steps (any width in them; Hamlib lists only a few); for other radios
        Hamlib's list for the mode, or the Elecraft steps if it has none."""
        top = getattr(self.args, "filter_top", 4000) or 4000
        mfg, model = self.rig.radio_name()
        if mfg.lower().startswith("elecraft") and model in ("KX2", "KX3"):
            return filter_widths(top)
        return self.rig.filters(mode) or filter_widths(top)

    def set_rig_mode(self, mode):
        """Your choice of mode (from the radio's own list); the radio keeps its
        filter width for that mode."""
        if self.status.get("tuning"):
            log.warning("Not changing the mode while tuning.")
            return
        if self.rig.ptt():
            log.warning("Not changing the mode while transmitting.")
            return
        self.rig.set_mode(mode)
        log.info("%s mode set to %s.", self.args.rig_name, mode)
        time.sleep(0.2)
        self.read_rig_mode()

    ELECRAFT_BANDS = 11  # BN 00-10: 160m to 6m (16 and up are transverters)

    def band_step(self, direction):
        """Band up (+1) or down (-1), as the radio's own band keys do: the
        radio goes back to where it was on that band. Elecraft: its BN command,
        skipping bands the radio doesn't have (it keeps the band it's on).
        Others: Hamlib's BAND_UP/BAND_DOWN, where rigctld offers them."""
        name = self.args.rig_name
        if self.status.get("tuning"):
            log.warning("Not changing bands while tuning.")
            return
        if self.rig.ptt():
            log.warning("Not changing bands while transmitting.")
            return
        word = "up" if direction > 0 else "down"
        if self.rig._elecraft():
            cur = self.rig.band_number()
            if cur >= self.ELECRAFT_BANDS:
                log.warning("The %s is on a transverter band; use its own band "
                            "keys.", name)
                return
            for k in range(1, self.ELECRAFT_BANDS):
                n = (cur + direction * k) % self.ELECRAFT_BANDS
                self.rig.set_band_number(n)
                time.sleep(0.2)
                if self.rig.band_number() == n:
                    break
            else:
                log.warning("The %s didn't change bands.", name)
                return
        else:
            op = "BAND_UP" if direction > 0 else "BAND_DOWN"
            if op not in self.rig.vfo_ops():
                log.warning("Band %s isn't available: rigctld offers no %s for "
                            "the %s.", word, op, name)
                return
            self.rig.vfo_op(op)
            time.sleep(0.2)
        f = self.rig.freq()
        self._set(freq=f)
        log.info("%s band %s: %s (%.6f MHz).", name, word,
                 band_for(f)[1] or "not an amp band", f / 1e6)

    def set_rig_bw(self, hz):
        if self.status.get("tuning"):
            log.warning("Not changing the filter while tuning.")
            return
        self.rig.set_bw(hz)
        time.sleep(0.2)
        self.read_rig_mode()
        got = self.status.get("rig_bw")
        if got is not None and got != int(hz):
            log.info("%s filter set to %d Hz (asked for %d Hz).",
                     self.args.rig_name, got, int(hz))
        else:
            log.info("%s filter set to %d Hz.", self.args.rig_name, int(hz))

    def set_amp_mode(self, name):
        """The amp's Mode buttons, with the radio set to match:
        PTT/COR: the radio Start commands (KX2: its ATU off, 1 W) and the power
        limit first, then the amp; QRP: see _enter_qrp; OFF: the amp first,
        then (once it confirms OFF) the radio Stop commands (KX2: its ATU on,
        5 W)."""
        if self._amp_stopped("changing the amp's mode"):
            return
        if self.rig.ptt():
            log.warning("Not changing the amp's mode while transmitting.")
            return
        mode = name.upper()
        if mode == "OFF":
            self._amp_off_and_follow()
        elif mode == "QRP":
            self._enter_qrp(panel=False)
        else:  # amplifying: turn the radio down first
            self._radio_for_amp(in_line=True)
            self.radio_set_for = "IN_LINE"
            p = enforce_max_power(self.rig, self.args)
            if p is not None:
                self._set(rig_power=p)
            self._amp_to(name, p)
        self.read_amp_status()
        self._read_power()

    def _radio_for_amp(self, in_line):
        """The radio Start commands when the amp goes into line (KX2: its ATU
        off, 1 W), the Stop commands when it goes out (ATU on, 5 W)."""
        a = self.args
        self.send_radio_cmd(a.radio_start_cmd if in_line else a.radio_stop_cmd,
                            "start" if in_line else "stop")

    def set_atu(self, name):
        if self._amp_stopped("changing the amp's ATU"):
            return
        if self.rig.ptt():
            log.warning("Not changing the ATU while transmitting.")
            return
        self.hr.set_atu(name)
        self.read_amp_status()

    # ---- one pass of the loop ----------------------------------------------
    def step(self):
        """Do one pass. Returns seconds to wait before the next pass (shorter
        just after Tune <radio>, to catch its tune)."""
        try:
            return self._step()
        finally:
            self._show_ptt()

    def _show_ptt(self):
        """Show the newest PTT reading from any check (Last TX's once a second,
        a band switch, a tune...), not just the 5 s button read. No extra
        questions to the radio."""
        p, when = self.rig._ptt_seen
        if p is None or when <= self._ptt_shown_at:
            return
        self._ptt_shown_at = when
        c = self.status.get("controls") or {}
        if c.get("ptt") != bool(p):
            self._set(controls=dict(c, ptt=bool(p)))

    def _step(self):
        a = self.args
        try:
            f = self.rig.freq()
            # PTT is asked only right before acting (band switch, tune), to keep
            # traffic to the radio down.
            now = time.time()
            act = (f == self.pending and f != self.sent_freq
                   and now - self.pending_since >= a.settle)
            self._set(rig_ok=True, freq=f)
            if self.rig_errors:
                log.info("%s is answering again.", self.rig.name)
                self.rig_errors = 0
            if f != self.pending:
                self.pending, self.pending_since = f, now
            elif act:
                if self.rig.ptt():  # never switch while transmitting
                    return a.poll
                self._act_on(f)
        except RIG_ERRORS as e:
            self._set(rig_ok=False)
            self.rig_errors += 1
            rc = self.rigctld.proc.poll() if (self.rigctld and self.rigctld.proc) else None
            if rc is not None and self.rig_errors == 1:
                log.error("*** rigctld has stopped (exit code %s): %s ***", rc,
                          " | ".join(self.rigctld.lines) or "(no output)")
            # One line when it starts, then a reminder every ~30 s, not every try.
            if self.rig_errors == 1 or self.rig_errors % 15 == 0:
                log.warning("%s isn't answering (%s); it may be busy with another "
                            "program. Retrying...", self.rig.name, e)
            return 2.0
        except serial.SerialException as e:
            if not self.hr:
                return a.poll
            self._set(amp_ok=False)
            log.warning("Serial problem (%s); reopening %s in 3 s...", e, a.port)
            time.sleep(3)
            try:
                self.hr.reopen()
                self.sent_freq = None  # resend frequency/band after reconnecting
                self.cur_band = self.hr.get_band()
                self._set(amp_ok=self.cur_band is not None)
                self._reports_off()
            except serial.SerialException as e2:
                log.warning("Reopen failed: %s", e2)
            return a.poll

        try:
            # Anything the amp sends unasked is discarded - but a transmit report
            # means its automatic reports are on, which they shouldn't be.
            msgs = self.hr.read_messages() if self.hr else []
            mx = [m for m in msgs if m.startswith("HRMX")]
            if mx and self.args.tx_reports and not self.hr.in_tune:
                rep = parse_hrmx(mx[-1])
                self._set(last_tx={"time": time.time(), "freq": self.sent_freq,
                                   "report": rep})
                self._temp_volts_from(rep)
                prev_report = self.last_amp_report
                self.last_amp_report = time.time()
                k = rep.get("K", "").upper()
                if k in HR50.MODE_NAMES.values():
                    self._set(amp_mode=k)   # its mode, without asking it
                log.debug("Last TX: %s", mx[-1])
                self._note_tx(mx[-1], prev_report)
            elif (mx and not self.hr.in_tune
                    and time.time() - self.last_reports_off > 10):
                self.last_reports_off = time.time()
                self._reports_off(why="outside a tune")
        except serial.SerialException:
            pass  # handled on the next pass

        now = time.time()
        if self.amp_waiting:
            try:
                self._look_for_amp(now)
            except (RIG_ERRORS + (serial.SerialException,)):
                pass  # handled on the next pass
        if not self.status.get("tuning") and now - self.last_mode_read >= a.mode_poll:
            self.read_rig_mode()  # follows mode/filter changes made on the radio
        # Right after Tune <radio>, look 4 times a second: a quick ATU tune
        # (seen on the KX2 when it had a match stored) can be over in under 1 s.
        rtx_poll = a.radio_tx_poll
        if self.radio_tune_at is not None and now - self.radio_tune_at < 10:
            rtx_poll = min(rtx_poll, 0.25) if rtx_poll > 0 else 0.25
        if (not self.status.get("tuning") and rtx_poll > 0
                and now - self.last_rtx_poll >= rtx_poll):
            self.watch_radio_tx(f)
        if (not self.status.get("tuning") and a.controls_poll > 0
                and now - self.last_controls_read >= a.controls_poll):
            self.read_controls()  # follows buttons pressed on the radio
        if now - self.last_power_check >= a.power_check:
            self.last_power_check = now
            if (self.hr and not self.amp_waiting and not self.status.get("tuning")
                    and now - self.last_amp_check >= AMP_MODE_CHECK_EVERY
                    and self._radio_idle_for(now) >= AMP_IDLE_BEFORE_CHECK):
                # Follow the amp: its mode may be changed on its front panel.
                # Only once the radio has been idle a while (see
                # AMP_IDLE_BEFORE_CHECK), and not transmitting.
                self.last_amp_check = now
                try:
                    # A read from this pass (Last TX's) will do: the amp's
                    # own reply takes about as long.
                    if not self.rig.ptt(max_age=0.6):
                        # No answer -> unknown -> the limit applies again.
                        m = self._read_amp_mode()
                        self._follow_amp(m)
                except RIG_ERRORS:
                    pass
            # This pass read the frequency a moment ago: reuse it (0.6 s).
            # quiet: the next frequency poll reports rigctld problems.
            self._hold_power(quiet=True, freq_age=0.6)
        if a.status_every > 0 and now - self.last_status_read >= a.status_every:
            self.last_status_read = now
            try:
                # The amp doesn't answer while transmitting, and questions sent
                # then can upset it, so only ask when the radio isn't keyed.
                if not self.rig.ptt():
                    self.read_amp_status()
            except (RIG_ERRORS + (serial.SerialException,)):
                pass
        if self.radio_tune_at is not None and time.time() - self.radio_tune_at < 10:
            return min(a.poll, 0.25)
        return a.poll

    def _amp_band(self, f):
        """(HRBN number, name, in an amateur band?) for the amp. Off the
        amateur bands, (None, None, True) unless a local add-on gives one."""
        if ADDON and hasattr(ADDON, "amp_band"):
            r = ADDON.amp_band(self.args, f, BANDS)
            if r:
                return r
        num, name = band_for(f)
        return num, name, True

    def _act_on(self, f):
        a, hr = self.args, self.hr
        if self.amp_switched_off():   # HR-50 control off: just note the band
            self.sent_freq, self.first = f, False
            self._set(band=band_for(f)[1])
            return
        band, name, ham = self._amp_band(f)
        # Mark this frequency as handled *before* doing anything that can fail.
        # Otherwise a rigctld timeout in the middle (e.g. during a tune)
        # makes the next pass handle the same frequency again - and tune again.
        first = self.first
        self.sent_freq = f
        self.first = False
        if band is None:
            log.info("%.6f MHz is outside the HR-50's bands; ignoring.", f / 1e6)
        else:
            if ham:
                hr.set_freq(f)
            # Off the amateur bands the amp gets only the band number, so its
            # own frequency handling can't pick a different band.
            band_changed = band != self.cur_band
            where = name if ham else "outside the ham bands; amp on %s, the next band up" % name
            if band_changed:
                hr.set_band(band)
                log.info("%.6f MHz -> %s (HRBN%d)", f / 1e6, where, band)
                self.cur_band = band
                time.sleep(0.5)  # let the relays settle
            else:
                log.info("%.6f MHz (%s)", f / 1e6, where)
            self._set(band=name)

            seg = low_power_segment(f)
            if seg:
                m = hr.amp_mode()
                if m not in AMP_NOT_AMPLIFYING:
                    log.warning("*** %.4f MHz is in the %s and the amp is "
                                "%s. Check your ERP before transmitting. ***",
                                f / 1e6, seg, m or "in an unknown mode")
            if first:
                do_tune = a.tune_now
            else:
                do_tune = band_changed and a.tune != "never"
            if do_tune and not ham:
                log.info("Not tuning automatically outside the ham bands. Press "
                         "Tune now if you need to.")
                do_tune = False
            if do_tune and name in a.no_tune:
                log.info("Not tuning on %s (--no-tune).", name)
                do_tune = False
            if do_tune:
                # Nothing for the HR-50 to tune: say so quietly, once per band.
                why = ("the amp is OFF" if hr.amp_mode() == "OFF" else
                       "the amp's ATU is bypassed" if hr.atu() == "BYPASS" else None)
                if why:
                    log.info("Not tuning automatically: %s.", why)
                    do_tune = False
            if do_tune and not first and self._in_data_mode():
                log.info("The %s is in a data mode, so not tuning "
                         "automatically. Press Tune now if you need to.", a.rig_name)
                do_tune = False
            if do_tune:
                self._set(tuning=True)
                try:
                    tune(hr, self.rig, a, f)
                    self._note_tune()
                finally:
                    self._set(tuning=False)

    def _in_data_mode(self):
        """True if the radio is in a data mode and --tune-in-data is off."""
        if self.args.tune_in_data:
            return False
        try:
            m = (self.rig.mode() or "").upper()
        except RIG_ERRORS:
            return True  # can't tell: don't key up on our own
        return any(w in m for w in ("DATA", "PKT", "DIG"))

# --------------------------------------------------------------------------
def main():
    ap = build_parser()
    args = ap.parse_args()

    if args.list_ports:
        list_ports()
        return
    if not args.port:
        ap.error("--port is required (use --list-ports to find the HR-50's port)")
    err = check_args(args)
    if err:
        ap.error(err)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(message)s", datefmt="%H:%M:%S")

    if args.set_only and not (args.amp_mode or args.atu):
        ap.error("--set-only needs --amp-mode and/or --atu")
    if args.set_only:
        try:
            hr = HR50(args.port, args.baud, args.startup_wait)
        except serial.SerialException as e:
            sys.exit("Could not open %s: %s" % (args.port, e))
        try:
            ok = True
            if args.amp_mode:
                ok &= hr.set_mode(args.amp_mode)
            if args.atu:
                ok &= hr.set_atu(args.atu)
        finally:
            hr.close()
        sys.exit(0 if ok else 1)

    if args.ask:
        names = [x.strip().upper().rstrip(";") for x in args.ask.split(",") if x.strip()]
        bad = [n for n in names if n not in READ_ONLY]
        if bad or not names:
            ap.error("--ask only allows these read-only commands: %s"
                     % ", ".join(sorted(READ_ONLY)))
        try:
            hr = HR50(args.port, args.baud, args.startup_wait)
        except serial.SerialException as e:
            sys.exit("Could not open %s: %s" % (args.port, e))
        try:
            ask(hr, names)
        finally:
            hr.close()
        return

    import signal

    def _quit(signum, frame):
        raise KeyboardInterrupt
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, _quit)  # closing the terminal also runs the Stop steps

    fol = Follower(args)
    try:
        fol.start()
    except serial.SerialException as e:
        sys.exit("Could not open %s: %s" % (args.port, e))
    except RIG_ERRORS as e:
        fol.stop()
        sys.exit("Could not start radio control: %s" % e)
    try:
        while True:
            time.sleep(fol.step())
    except KeyboardInterrupt:
        print()
        log.info("Stopping.")
    finally:
        fol.stop()


if __name__ == "__main__":
    main()
