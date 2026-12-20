"""Shared parts of the simulated radios: a pseudo-terminal for the real
rigctld, the radio's own state (radio.json), and a summary of it for the
simulated HR-50 and the tests (state.json: f, mode, ptt, w).

Each simulator speaks its radio's own CAT language, so rigctld runs its real
backend code for that radio against it.
"""
import json
import os
import pty


class RadioSim:
    DEFAULT = {}

    def __init__(self, folder):
        self.dir = folder
        self.sf = os.path.join(folder, "radio.json")
        self.view_file = os.path.join(folder, "state.json")

    # ---- state ----
    def load(self):
        try:
            with open(self.sf) as f:
                s = json.load(f)
        except (OSError, ValueError):
            s = {}
        for k, v in self.DEFAULT.items():
            s.setdefault(k, json.loads(json.dumps(v)))
        return s

    def save(self, s):
        tmp = self.sf + ".tmp"
        with open(tmp, "w") as f:
            json.dump(s, f)
        os.replace(tmp, self.sf)
        self.publish(s)

    def publish(self, s):
        """state.json: what the amp and the tests look at (keeps their keys)."""
        try:
            with open(self.view_file) as f:
                v = json.load(f)
        except (OSError, ValueError):
            v = {}
        v.update(self.view(s))
        if v.get("ptt"):  # the most power seen while transmitting
            v["max_tx_w"] = max(v.get("max_tx_w", 0.0), v.get("w", 0.0))
            v["tx_modes"] = sorted(set(v.get("tx_modes", [])) | {v.get("mode")})
        tmp = self.view_file + ".rtmp"
        with open(tmp, "w") as f:
            json.dump(v, f)
        os.replace(tmp, self.view_file)

    def view(self, s):
        """{"f": Hz, "mode": Hamlib mode name, "ptt": 0/1, "w": watts}"""
        raise NotImplementedError

    def take_requests(self, s):
        """Tests ask for changes 'at the radio' through state.json
        ("radio_set": {...}): applied before the next command."""
        try:
            with open(self.view_file) as f:
                v = json.load(f)
        except (OSError, ValueError):
            return
        req = v.get("radio_set")
        if req:
            self.apply(s, req)
            v.pop("radio_set", None)
            tmp = self.view_file + ".rtmp"
            with open(tmp, "w") as f:
                json.dump(v, f)
            os.replace(tmp, self.view_file)

    def apply(self, s, req):
        """Change the radio's state as if from its front panel."""
        raise NotImplementedError

    # ---- the port ----
    def open_port(self):
        m, sl = pty.openpty()
        with open(os.path.join(self.dir, "radio_port"), "w") as f:
            f.write(os.ttyname(sl))
        return m

    def log(self, what, c):
        print("RADIO %s %s" % (what, c), flush=True)


class AsciiRadio(RadioSim):
    """Kenwood/Elecraft/Yaesu style: commands end with ';'."""

    def reply(self, s, c):
        raise NotImplementedError

    def run(self):
        m = self.open_port()
        self.save(self.load())
        buf = b""
        while True:
            ch = os.read(m, 1)
            if ch in (b"\r", b"\n"):
                continue
            if ch != b";":
                buf += ch
                continue
            c, buf = buf.decode(errors="replace").strip(), b""
            if not c:
                continue
            self.log("got", c)
            s = self.load()
            self.take_requests(s)
            r = self.reply(s, c)
            self.save(s)
            if r == "?;":
                self.log("unknown", c)
            if r:
                os.write(m, r.encode())
