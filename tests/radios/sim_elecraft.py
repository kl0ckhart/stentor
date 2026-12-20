"""Simulated Elecraft KX2 / KX3 for the real rigctld.

    python3 sim_elecraft.py KX3 STATE_DIR

Speaks the radio's own CAT language (K3/KX3 programmer's reference), so
rigctld runs its real Elecraft code against it. See radio_base.py.
Commands it doesn't know get "?;", as the radio answers them.
"""
import sys
import time

from radio_base import AsciiRadio

MODEL = sys.argv[1].upper()               # KX2 or KX3

# BN 00-10 = 160m..6m: (low edge Hz, where the band starts out)
BANDS = [(1800000, 1830000), (3500000, 3560000), (5330000, 5371500),
         (7000000, 7030000), (10100000, 10110000), (14000000, 14060000),
         (18068000, 18080000), (21000000, 21060000), (24890000, 24910000),
         (28000000, 28060000), (50000000, 50100000)]
HAS_6M = MODEL == "KX3"                   # the KX2 has no 6m
# The radio's maximum: 15 W on 80-20m, 12 W on 160m and 17-10m, 10 W on 6m.
MAX_W = {0: 12, 1: 15, 2: 15, 3: 15, 4: 15, 5: 15, 6: 12, 7: 12, 8: 12, 9: 12, 10: 10}
# MD: 1 LSB, 2 USB, 3 CW, 4 FM, 5 AM, 6 DATA, 7 CW-REV, 9 DATA-REV
MODES = {1: "LSB", 2: "USB", 3: "CW", 4: "FM", 5: "AM", 7: "CWR"}


def band_of(f):
    n = 0
    for i, (lo, _start) in enumerate(BANDS):
        if f >= lo:
            n = i
    return n


def _reply(s, c):
    """The radio's answer to one command (without ';'), or None for none."""
    w = lambda x: x + ";"  # noqa: E731
    if c == "ID":
        return w("ID017")
    if c in ("K2", "K3"):
        return w(c + "2" if c == "K2" else c + "1")
    if c.startswith(("K2", "K3")) and c[2:].isdigit():
        return None
    if c == "OM":
        # "OM " + 10 option letters + "0" + model: 1 = KX2, 2 = KX3. P = KXPA100.
        opts = ("A" + ("P" if s["kxpa100"] else "-")).ljust(10, "-")
        return w("OM " + opts + "0" + ("1" if MODEL == "KX2" else "2"))
    if c.startswith("RV") and len(c) == 3:      # firmware revisions: RVM main...
        return w(c + {"M": "02.88", "D": "01.12", "A": "01.00", "R": "01.03",
                      "F": "01.04", "P": "01.01"}.get(c[2], "01.00"))
    if c == "SN":                                # serial number
        return w("SN%05d" % (12345 if MODEL == "KX3" else 4321))
    if c == "PS":
        return w("PS1")
    if c == "AI":
        return w("AI0")
    if c.startswith("AI"):
        return None
    for vfo in ("FA", "FB"):
        if c == vfo:
            return w("%s%011d" % (vfo, s[vfo.lower()]))
        if c.startswith(vfo) and c[2:].isdigit():
            f = int(c[2:])
            if vfo == "FA" and band_of(f) != band_of(s["fa"]):
                s["band_f"][str(band_of(s["fa"]))] = s["fa"]
            s[vfo.lower()] = f
            return None
    if c == "IF":
        # IF[f 11][5 blanks][rit offset -0000][rit][xit][ ][mem 00][tx][md][vfo]
        # [scan][split][0][0][1][ ]  (tx at index 28, as rigctld reads it)
        return w("IF%011d     -000000 00%d%d%d0%d001 " %
                 (s["fa"], s["tx"], s["md"], s["vfo_rx"], s["split"]))
    if c == "MD":
        return w("MD%d" % s["md"])
    if c.startswith("MD") and c[2:].isdigit():
        s["md"] = int(c[2:])
        return None
    if c == "MD$":
        return w("MD$%d" % s["md"])
    if c.startswith("MD$") and c[3:].isdigit():
        return None
    if c == "DT":
        return w("DT%d" % s["dt"])
    if c.startswith("DT") and c[2:].isdigit():
        s["dt"] = int(c[2:])
        return None
    if c in ("BW", "FW"):
        return w("%s%04d" % (c, s["bw"]))
    if c.startswith(("BW", "FW")) and c[2:].isdigit():
        s["bw"] = int(c[2:])
        return None
    if c in ("BW$", "FW$"):
        return w("%s%04d" % (c, s["bw"]))
    if c == "PC":
        # K22 format: PCnnnx, x = 0: tenths of a watt (up to 15 W), 1: watts
        if s["pc"] > 150:
            return w("PC%03d1" % (s["pc"] // 10))
        return w("PC%03d0" % s["pc"])
    if c.startswith("PC") and c[2:].isdigit():
        v = c[2:]
        if len(v) == 4:
            n, unit = int(v[:3]), v[3]
            s["pc"] = n * 10 if unit == "1" else n
        else:
            s["pc"] = int(v) * 10
        cap = MAX_W[band_of(s["fa"])] * 10 if not s["kxpa100"] else 1100
        s["pc"] = max(1, min(cap, s["pc"]))
        return None
    if c == "TQ":
        return w("TQ%d" % s["tx"])
    if c == "TX":
        s["tx"] = 1
        return None
    if c == "RX":
        s["tx"] = 0
        return None
    if c == "BN":
        return w("BN%02d" % band_of(s["fa"]))
    if c.startswith("BN") and c[2:].isdigit():
        n = int(c[2:])
        if n < len(BANDS) and (n < 10 or HAS_6M):
            s["band_f"][str(band_of(s["fa"]))] = s["fa"]
            s["fa"] = s["band_f"].get(str(n), BANDS[n][1])
        return None
    if c in ("NB", "NB$"):
        return w("%s%d0" % (c, s["nb"]))
    if c.startswith(("NB", "NB$")) and c.lstrip("NB$").isdigit():
        s["nb"] = int(c.lstrip("NB$")[0])
        return None
    if c in ("PA", "PA$"):
        return w("%s%d" % (c, s["pa"]))
    if c.startswith("PA") and c.lstrip("PA$").isdigit():
        s["pa"] = int(c.lstrip("PA$"))
        return None
    if c in ("RA", "RA$"):
        return w("%s%02d" % (c, s["ra"]))
    if c.startswith("RA") and c.lstrip("RA$").isdigit():
        s["ra"] = int(c.lstrip("RA$")) and 1
        return None
    if c == "FR":
        return w("FR%d" % s["vfo_rx"])
    if c == "FT":
        return w("FT%d" % s["split"])
    if c.startswith("FT") and c[2:].isdigit():
        s["split"] = int(c[2:])
        return None
    if c.startswith("FR") and c[2:].isdigit():
        return None
    if c == "PO":                      # KX2/KX3: power output, tenths of a watt
        return w("PO%03d" % (s["pc"] if s["tx"] else 0))
    if c == "SW":                      # KX3 SWR, tenths
        return w("SW%03d" % (s["swr"] if s["tx"] else 0))
    if c.startswith("SWT") or c.startswith("SWH"):
        if c in ("SWT20", "SWH20", "SWT19", "SWH19", "SWT44", "SWH44"):
            s["atu_tunes"] += 1    # ATU tune: a short carrier
            s["_tuned"] = True
        return None
    if c.startswith(("MN", "MP", "KS", "RT", "XT", "RC", "LK", "VX", "AP",
                     "UP", "DN", "SB", "AG", "RG", "MG", "SQ", "GT")):
        if c in ("MN", "MP", "KS", "RT", "XT", "LK", "VX", "AP", "SB", "AG",
                 "RG", "MG", "SQ", "GT"):
            return w(c + {"MN": "255", "MP": "002", "KS": "020", "AG": "180",
                          "RG": "250", "MG": "030", "SQ": "000", "GT": "004"}
                     .get(c, "0"))
        return None
    if c == "BG":
        return w("BG%02d" % (min(10, s["pc"] // 10) if s["tx"] else 0))
    return "?;"


class Elecraft(AsciiRadio):
    DEFAULT = {"fa": 14060000, "fb": 14061000, "md": 3, "dt": 0, "bw": 50,
               "pc": 50, "tx": 0, "nb": 0, "pa": 0, "ra": 0, "band_f": {},
               "kxpa100": False, "swr": 13, "atu_tunes": 0, "split": 0,
               "vfo_rx": 0}

    def reply(self, s, c):
        r = _reply(s, c)
        if c.startswith(("SWT", "SWH")) and s.get("_tuned"):
            s.pop("_tuned")
            self.save(dict(s, tx=1))     # the ATU's short carrier
            time.sleep(0.6)
        return r

    def view(self, s):
        md = s["md"]
        mode = MODES.get(md) or ("RTTY" if s["dt"] == 2 else "PKTUSB" if md == 6
                                 else "RTTYR" if s["dt"] == 2 else "PKTLSB")
        return {"f": s["fa"], "mode": mode, "ptt": s["tx"], "w": s["pc"] / 10.0}

    def apply(self, s, req):
        if "f" in req:
            s["fa"] = int(req["f"])
        if "ptt" in req:
            s["tx"] = int(req["ptt"])
        if "w" in req:
            s["pc"] = int(round(float(req["w"]) * 10))
        if "kxpa100" in req:
            s["kxpa100"] = bool(req["kxpa100"])


if __name__ == "__main__":
    Elecraft(sys.argv[2]).run()
