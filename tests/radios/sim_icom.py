"""Simulated Icom IC-705 for the real rigctld, speaking CI-V.

    python3 sim_icom.py IC-705 STATE_DIR

Frames are FE FE <to> <from> <cmd> [sub] [data] FD; the radio answers FB
(OK), FA (NG) or the data asked for. No echo (as over the IC-705's USB with
"CI-V USB Echo Back" off). Power: the RF power level 0-255 is 0-10 W.
See radio_base.py.
"""
import os
import sys
import time

from radio_base import RadioSim

RADIO, CTRL = 0xA4, 0xE0
MAX_W = 10.0
# Icom mode codes
MODES = {0x00: "LSB", 0x01: "USB", 0x02: "AM", 0x03: "CW", 0x04: "RTTY",
         0x05: "FM", 0x06: "WFM", 0x07: "CWR", 0x08: "RTTYR", 0x17: "D-STAR"}
DATA = {"USB": "PKTUSB", "LSB": "PKTLSB", "FM": "FM-D", "AM": "AM-D"}


def bcd_freq(hz):
    """5 bytes, least significant pair first."""
    s = "%010d" % hz
    return bytes(int(s[i:i + 2], 16) for i in range(8, -1, -2))


def freq_bcd(b):
    return int("".join("%02x" % x for x in reversed(b[:5])))


def bcd(n, nbytes):
    s = "%0*d" % (nbytes * 2, n)
    return bytes(int(s[i:i + 2], 16) for i in range(0, len(s), 2))


def from_bcd(b):
    return int("".join("%02x" % x for x in b))


class Icom(RadioSim):
    DEFAULT = {"fa": 14060000, "fb": 14061000, "md": 0x03, "fil": 1, "data": 0,
               "pwr": 128, "tx": 0, "pre": 0, "att": 0, "nb": 0, "split": 0,
               "tuner": 0, "tunes": 0, "swr": 30}

    def view(self, s):
        mode = MODES.get(s["md"], "?")
        if s["data"]:
            mode = DATA.get(mode, mode)
        return {"f": s["fa"], "mode": mode, "ptt": s["tx"],
                "w": round(s["pwr"] / 255.0 * MAX_W, 2)}

    def apply(self, s, req):
        if "f" in req:
            s["fa"] = int(req["f"])
        if "ptt" in req:
            s["tx"] = int(req["ptt"])
        if "w" in req:
            s["pwr"] = int(round(float(req["w"]) / MAX_W * 255))

    def answer(self, s, cmd, body):
        """Returns the data bytes of the reply (cmd included), FB, FA or None."""
        OK, NG = b"\xfb", b"\xfa"
        c = cmd
        sub = body[0] if body else None
        if c == 0x19 and sub == 0x00:
            return bytes([0x19, 0x00, RADIO])
        if c in (0x03,):
            return bytes([0x03]) + bcd_freq(s["fa"])
        if c in (0x05, 0x00) and len(body) >= 5:
            s["fa"] = freq_bcd(body)
            return OK if c == 0x05 else None
        if c == 0x25:
            key = "fa" if sub == 0x00 else "fb"
            if len(body) == 1:
                return bytes([0x25, sub]) + bcd_freq(s[key])
            s[key] = freq_bcd(body[1:])
            return OK
        if c == 0x04:
            return bytes([0x04, s["md"], s["fil"]])
        if c in (0x06, 0x01) and body:
            s["md"] = body[0]
            if len(body) > 1:
                s["fil"] = body[1]
            s["data"] = 0
            return OK if c == 0x06 else None
        if c == 0x26:
            if len(body) == 1:
                return bytes([0x26, sub, s["md"], s["data"], s["fil"]])
            s["md"] = body[1]
            if len(body) > 2:
                s["data"] = body[2]
            if len(body) > 3:
                s["fil"] = body[3]
            return OK
        if c == 0x1A and sub == 0x06:
            if len(body) == 1:
                return bytes([0x1A, 0x06, s["data"], s["fil"] if s["data"] else 0])
            s["data"] = body[1]
            return OK
        if c == 0x14 and sub == 0x0A:
            if len(body) == 1:
                return bytes([0x14, 0x0A]) + bcd(s["pwr"], 2)
            s["pwr"] = max(0, min(255, from_bcd(body[1:3])))
            return OK
        if c == 0x1C and sub == 0x00:
            if len(body) == 1:
                return bytes([0x1C, 0x00, s["tx"]])
            s["tx"] = body[1]
            return OK
        if c == 0x1C and sub == 0x01:
            if len(body) == 1:
                return bytes([0x1C, 0x01, s["tuner"]])
            if body[1] == 0x02:
                s["tunes"] += 1
                s["_tuned"] = True
            else:
                s["tuner"] = body[1]
            return OK
        if c == 0x15 and sub in (0x11, 0x12, 0x02, 0x01, 0x13, 0x14, 0x15, 0x16):
            v = 0
            if sub == 0x11 and s["tx"]:
                v = s["pwr"]                    # Po meter: about the set power
            elif sub == 0x12 and s["tx"]:
                v = s["swr"]                    # SWR meter
            elif sub == 0x02:
                v = 120                         # S meter
            return bytes([0x15, sub]) + bcd(v, 2)
        if c == 0x16 and sub in (0x02, 0x22, 0x40, 0x41, 0x44, 0x45, 0x46, 0x47,
                                 0x48, 0x4F, 0x50, 0x56):
            key = {0x02: "pre", 0x22: "nb"}.get(sub)
            if len(body) == 1:
                return bytes([0x16, sub, s.get(key, 0) if key else 0])
            if key:
                s[key] = body[1]
            return OK
        if c == 0x11:
            if not body:
                return bytes([0x11, s["att"]])
            s["att"] = body[0]
            return OK
        if c == 0x07:
            return OK
        if c == 0x0F:
            if not body:
                return bytes([0x0F, s["split"]])
            if body[0] in (0x00, 0x01):
                s["split"] = body[0]
            return OK
        if c == 0x18:
            return OK
        if c == 0x1A and sub == 0x05:           # menu items: a plausible 0/1
            if len(body) == 3:
                return bytes([0x1A, 0x05, body[1], body[2], 0x00])
            return OK
        if c == 0x1A and sub == 0x03:           # filter width
            if len(body) == 1:
                return bytes([0x1A, 0x03, 0x09])
            return OK
        if c == 0x1A and sub == 0x01:
            return NG
        if c == 0x21:                           # RIT
            if len(body) == 1:
                return bytes([0x21, sub]) + (b"\x00\x00\x00" if sub == 0 else b"\x00")
            return OK
        if c == 0x14:                           # other levels
            if len(body) == 1:
                return bytes([0x14, sub, 0x01, 0x28])
            return OK
        return NG

    def run(self):
        m = self.open_port()
        self.save(self.load())
        buf = b""
        while True:
            buf += os.read(m, 256)
            while b"\xfd" in buf:
                frame, buf = buf.split(b"\xfd", 1)
                i = frame.find(b"\xfe\xfe")
                if i < 0:
                    continue
                frame = frame[i + 2:]
                if len(frame) < 3:
                    continue
                to, frm, cmd, body = frame[0], frame[1], frame[2], frame[3:]
                if to not in (RADIO, 0x00):
                    continue
                self.log("got", "%02X %s" % (cmd, body.hex(" ").upper()))
                s = self.load()
                self.take_requests(s)
                r = self.answer(s, cmd, body)
                tuned = s.pop("_tuned", False)
                self.save(s)
                if r == b"\xfa":
                    self.log("unknown", "%02X %s" % (cmd, body.hex(" ").upper()))
                if r:
                    os.write(m, b"\xfe\xfe" + bytes([frm, RADIO]) + r + b"\xfd")
                if tuned:                       # the ATU's short carrier
                    self.save(dict(s, tx=1))
                    time.sleep(0.6)
                    self.save(s)


if __name__ == "__main__":
    Icom(sys.argv[2]).run()
