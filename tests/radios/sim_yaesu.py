"""Simulated Yaesu FTX-1 (Field Head) for the real rigctld, speaking its CAT
commands (FTX-1 CAT Operation Reference, as Hamlib 4.7.2 uses them).

    python3 sim_yaesu.py FTX-1 STATE_DIR

Power: PC1xxx in watts, 0.5-10 W on 12 V ("head": "12v", the default) or
0.5-6 W on its battery ("head": "battery"). Commands it doesn't know get "?;".
See radio_base.py.
"""
import re
import sys
import time

from radio_base import AsciiRadio

# MD0x codes
MODES = {"1": "LSB", "2": "USB", "3": "CW", "4": "FM", "5": "AM", "6": "RTTY",
         "7": "CWR", "8": "PKTLSB", "9": "RTTYR", "A": "FM-D", "B": "FM",
         "C": "PKTUSB", "D": "AM"}
# band select order for BU/BD: (low edge, where it starts out)
BANDS = [(1800000, 1830000), (3500000, 3560000), (5330000, 5371500),
         (7000000, 7030000), (10100000, 10110000), (14000000, 14060000),
         (18068000, 18080000), (21000000, 21060000), (24890000, 24910000),
         (28000000, 28060000), (50000000, 50100000)]


def band_of(f):
    n = 0
    for i, (lo, _s) in enumerate(BANDS):
        if f >= lo:
            n = i
    return n


class FTX1(AsciiRadio):
    DEFAULT = {"fa": 14060000, "fb": 14061000, "md": "3", "pc": 5.0, "tx": 0,
               "pa": 0, "ra": 0, "nb": 0, "head": "12v", "band_f": {}, "ft": 0,
               "sh": 10, "ac": 0, "tunes": 0, "swr": 20, "vs": 0}

    def max_w(self, s):
        return 6.0 if s["head"] == "battery" else 10.0

    def view(self, s):
        return {"f": s["fa"], "mode": MODES.get(s["md"], "?"), "ptt": 1 if s["tx"] else 0,
                "w": float(s["pc"])}

    def apply(self, s, req):
        if "f" in req:
            s["fa"] = int(req["f"])
        if "ptt" in req:
            s["tx"] = int(req["ptt"])
        if "w" in req:
            s["pc"] = float(req["w"])

    def reply(self, s, c):
        w = lambda x: x + ";"  # noqa: E731
        if c == "ID":
            return w("ID0840")
        if c == "PS":
            return w("PS1")
        if c == "AI":
            return w("AI0")
        if c.startswith("AI"):
            return None
        for vfo in ("FA", "FB"):
            if c == vfo:
                return w("%s%09d" % (vfo, s[vfo.lower()]))
            if c.startswith(vfo) and c[2:].isdigit():
                f = int(c[2:])
                if vfo == "FA" and band_of(f) != band_of(s["fa"]):
                    s["band_f"][str(band_of(s["fa"]))] = s["fa"]
                s[vfo.lower()] = f
                return None
        if c in ("MD0", "MD1"):
            return w(c + s["md"])
        if re.fullmatch(r"MD[01][0-9A-H]", c):
            s["md"] = c[3]
            return None
        if c == "PC":
            p = s["pc"]
            if p != int(p) or p < 1:
                return w("PC1%.1f" % p)
            return w("PC1%03d" % int(p))
        if c.startswith("PC1"):
            v = float(c[3:])
            if v > self.max_w(s):          # the battery head refuses 8 W
                return "?;"
            s["pc"] = max(0.5, v)
            return None
        if c.startswith("PC2"):
            return "?;"                    # no SPA-1
        if c in ("VE4",):
            return "?;"                    # no SPA-1 to report a version
        if c.startswith("VE"):
            return w(c + "0100")
        if c == "TX":
            return w("TX%d" % s["tx"])
        if c in ("TX0", "TX1", "TX2"):
            s["tx"] = int(c[2])
            return None
        if c == "IF":
            # IF [mem 000][f 9][clar +0000][rx clar][tx clar][md][vfo/mem][ctcss][00][shift]
            return w("IF000%09d+000000%s000000" % (s["fa"], s["md"]))
        if c == "OI":
            return w("OI000%09d+000000%s000000" % (s["fb"], s["md"]))
        if c in ("PA0",):
            return w("PA0%d" % s["pa"])
        if re.fullmatch(r"PA0\d", c):
            s["pa"] = int(c[3])
            return None
        if c in ("RA0",):
            return w("RA0%d" % s["ra"])
        if re.fullmatch(r"RA0\d", c):
            s["ra"] = int(c[3])
            return None
        if c in ("NB0",):
            return w("NB0%d" % s["nb"])
        if re.fullmatch(r"NB0\d", c):
            s["nb"] = int(c[3])
            return None
        if c in ("BU0", "BD0"):
            n = band_of(s["fa"]) + (1 if c == "BU0" else -1)
            n %= len(BANDS)
            s["band_f"][str(band_of(s["fa"]))] = s["fa"]
            s["fa"] = s["band_f"].get(str(n), BANDS[n][1])
            return None
        if c == "BS":
            return w("BS%02d" % band_of(s["fa"]))
        if c == "FT":
            return w("FT%d" % s["ft"])
        if re.fullmatch(r"FT\d", c):
            s["ft"] = int(c[2])
            return None
        if c == "ST":
            return w("ST0")
        if c.startswith("ST"):
            return None
        if c == "VS":
            return w("VS%d" % s["vs"])
        if c.startswith("VS"):
            s["vs"] = int(c[2:] or 0)
            return None
        if c in ("SH0",):
            return w("SH00%02d" % s["sh"])
        if c.startswith("SH0"):
            return None
        if c == "AC":
            return w("AC00%d" % s["ac"])
        if c.startswith("AC"):
            if c.endswith("2"):
                s["tunes"] += 1
                s["_tuned"] = True
            else:
                s["ac"] = int(c[-1])
            return None
        if re.fullmatch(r"RM\d", c):
            n = int(c[2])
            if not s["tx"]:
                v = 0
            elif n == 5:                    # PO
                v = int(s["pc"] / self.max_w(s) * 255)
            elif n == 6:                    # SWR
                v = s["swr"]
            else:
                v = 0
            return w("RM%d%03d000" % (n, v))
        if c.startswith("EX"):
            return w(c + "0") if len(c) <= 8 else None
        if c in ("SM0",):
            return w("SM0100")
        if c in ("KS",):
            return w("KS020")
        if c.startswith(("KS", "AG", "RG", "MG", "SQ", "CN", "CT", "OS", "RC",
                         "RT", "XT", "LK", "VX", "BI", "CO", "NR", "NL", "GT")):
            if len(c) <= 3:
                return w(c + "0" * (3 if c[:2] in ("AG", "RG", "MG", "SQ") else 1))
            return None
        if c == "SC":
            return w("SC0")
        if c.startswith("MC"):
            return w("MC000001") if c == "MC" else None
        if c == "VM":
            return w("VM000")
        if c.startswith("VM"):
            return None
        return "?;"

    def run(self):
        super().run()


class FTX1Tuning(FTX1):
    def reply(self, s, c):
        r = super().reply(s, c)
        if s.pop("_tuned", False):         # the tuner's short carrier
            self.save(dict(s, tx=1))
            time.sleep(0.6)
        return r


if __name__ == "__main__":
    FTX1Tuning(sys.argv[2]).run()
