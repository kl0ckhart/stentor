# Stentor (version 0.9.9, beta)

*Named for Stentor, the herald in Homer's Iliad whose voice was as loud as fifty
men: the radio's voice, made louder by the Hardrock-50.*

> **Vibe-coded.** Stentor was written by an AI assistant (Anthropic's Claude) in
> conversation with its author, who described what he wanted, ran each version
> on his radio and amp, and sent back the logs. He didn't write or review the
> code line by line. It has been tested a lot (see Tested with), but read it
> with that in mind.
>
> **Use at your own risk.** Stentor controls a transmitter and an amplifier. Its
> power limit, its amp-mode checks and every other safeguard are software, and
> software can fail: watch your radio, amp and antenna while you use it. It has
> been tested with one Elecraft KX2 and one HobbyPCB Hardrock-50 only. The author
> accepts no responsibility for any damage, loss, interference, rule violation
> or anything else that happens when using this software. It is provided as is,
> without any warranty; see the GNU General Public License, version 3
> (`LICENSE`), sections 15 and 16.
>
> **A personal tool, shared as is.** Stentor was written for the author's own
> station. Feature requests will be considered, but don't assume any feature
> will be added.

Makes a HobbyPCB Hardrock-50 follow an Elecraft KX2 (or another radio Hamlib
supports) through Hamlib's `rigctld`; no Flrig is needed. The program starts
`rigctld` for the radio, switches the amp to the new band when you change bands,
and can tune the amp's ATU. A window (`stentor_gui.py`) shows the frequency, the
radio's band and mode (with buttons to change them), its filter (a dropdown)
and the amp's status, with buttons for the amp's mode, ATU and tuning.

- **It runs `rigctld` for you,** starting it at Start and stopping it at Stop.
  If a `rigctld` is already running on the port, it uses that one and leaves it
  running.
- **Your own radio commands at Start and Stop.** By default (in the window):
  `MN023;MP001;MN255;PC010;` at Start (KX2 internal ATU off, 1 W) and
  `MN023;MP002;MN255;PC050;` at Stop (ATU on, 5 W).
- **Winlink, VARA and other programs connect to the same `rigctld`** (see below).

The program talks only to `rigctld` on this computer (127.0.0.1) and to the
amp's USB serial port. It doesn't reach the internet or write files other than
the window's settings. Its only add-on library is pyserial.

This is beta software. Watch the radio and amp while you use it. What changed
in each version is in `CHANGELOG.md`.

## Tested with

An Elecraft KX2 and a HobbyPCB Hardrock-50, through Hamlib 4.7.2 on macOS
(Homebrew), 80m to 10m. Tested on the radio:

- Start and Stop, band following, HR-50 tunes, and the power limit on each band.
- Mode and filter, including the KX2 filter widths (50–950 Hz in 50s, then
  100s to 4000).
- The radio buttons (VFO A/B, A/B, Split, ATT, PRE, NB, PTT, and the faster
  PTT display), band ▼/▲ and the mode buttons.
- Your own buttons, including HR50 On and HR50 Off, and Tune KX2.
- The amp's ATU in bypass at Start by default.
- An HR-50 switched on after Start: found within a few seconds and set up.
- The HR-50 switch: off and on while running, and remembered across a restart.
- The radio set to match the amp's Mode buttons (PTT/COR, QRP, OFF) and changes
  made on the amp's front panel (QRP to COR, COR to OFF).
- QRP with "Amp ATU in QRP" set to Bypass: the QRP power for each mode, held
  there when turned up on the radio, following mode changes, and refused with
  a setting empty; a QRP power above 5 W refused with the QSK board selected.
- The over-5 W warning for the power limit with the amp.
- Temp and Volts, the amp's Last Tune and Last TX, including during VARA
  sessions on 80m, 40m, 20m and 15m, with only unexpected transmissions logged.
- Winlink (VARA HF) and VarAC sessions on 0.9.8 on macOS and Xubuntu, hours
  at a time, with no amp hangs: the amp isn't asked anything while the radio
  is in use, and an amp check that gets no answer sends the radio nothing.
- rigctld logging, the firmware line (matches the KX2's own FW REVS), and the
  double-click app on macOS.
- Linux, partly: Xubuntu on an 11" MacBook Air, with Ubuntu's Hamlib 4.6.5
  (`/usr/bin/rigctld`, ports `/dev/ttyUSB0` and `/dev/ttyUSB1`). Start, the
  power limit, band following, the amp's mode, and the Winlink (Pat with
  VARA HF) and VarAC sessions above.

There is also an automated test suite (see Tests) built from that radio's and
amp's replies.

**Not yet tested on the radio:**

- HR50 On following the "Amp ATU at Start and HR50 On" setting (0.8.5).
- QRP with "Amp ATU in QRP" set to Active (the HR-50's ATU in QRP).
- The radio's power and transmit readings (Radio section's Last TX) during a
  long carrier: once, a long key-down showed only 1-2 seconds of transmit and
  0 W.
- The Linux launcher made by `make_app.sh`, and the new icons (0.9.9) in the
  Mac app, the Linux menu and the window.
- The rest of Linux: the Settings window on a small screen (scrolling, buttons
  in view), and the other features listed above.
- Any radio other than the KX2.

**Simulated, not on real radios:** the KX3, IC-705 and FTX-1 (Field Head),
each through the real `rigctld` of Hamlib 4.7.2 against a simulated radio that
speaks the radio's own CAT commands (see Tests). Start, the power limit, band
following, tunes, PTT, mode buttons, controls and band buttons all pass for
each. A simulator is only as good as what it was
written from (the radios' CAT references and Hamlib's source), so check on the
real radio the first time.

**Check on the radio the first time:** after Start, the KX2 should show its
internal ATU off and 1 W; after Stop, ATU on and 5 W. The program sends these
with rigctld's raw-command feature (`W`), and doesn't take its word for it: it
checks the power through
normal Hamlib commands afterwards, and sets the amp to COR only once the power
reads at or below the limit.

## What it does

- **Start, in this order:** starts `rigctld`; sends your Start commands to the
  radio; checks the power and turns it down to the limit if needed; then sets
  the amp to COR with its ATU bypassed (in the window, by default; set "Amp
  ATU at Start and HR50 On" to Active to use the HR-50's tuner). The amp is set
  to COR or PTT only if the radio is at or below the power limit.
- **Follows the radio.** When the frequency has been still for the settle time,
  it sends the amp the frequency and, on a band change, the band. Off the ham
  bands the amp is left where it was.
- **An HR-50 switched on after Start is found:** Stentor asks it every 3
  seconds and sets it up when it answers. Until then the radio stays at or
  below the power limit, since an HR-50 comes on in the mode it had.
- **Tunes on a band change:** AM at 1 W, the amp armed with `HRTU1;`, keyed for
  up to 3 seconds, then the radio's mode and power put back. Not on 30m, not in
  data modes, and not on the first frequency at Start. **Tune now** tunes on
  demand.
- **Reports tune results honestly:** SWR and output power after a tune, "NOT
  matched" above 2.0:1, and "NOT tuned" if the amp never went into transmit. If
  the amp is left armed, it warns you.
- **Radio band, mode and filter from the window.** Band ▼ and ▲ step through
  the radio's bands as its own band keys do, back to where it was on each band
  (Elecraft: its BN command, skipping bands the radio doesn't have; other
  radios: Hamlib's band up/down, where rigctld offers it). Not while
  transmitting or tuning; the amp follows and auto-tunes as for any band
  change. The mode buttons are the radio's own modes, as Hamlib names them
  (PKT-U and PKT-L are PKTUSB and PKTLSB). Filter widths are the radio's own: on the KX2
  and KX3, 50–950 Hz in steps of 50, then every 100 Hz up to 4000 (Settings →
  "Widest filter offered"); on other radios, Hamlib's list for the mode (for
  the IC-705 in CW: 250, 500 and 1200 Hz). Changing the mode leaves the filter to the radio, which remembers
  one per mode; if the radio can't do a width, it picks the nearest one it can
  and the window shows that. Changes made on the radio itself show up within a
  second. A tune puts back the mode and filter it found.
- **Transmissions Stentor didn't key or see:** with Last TX on, a transmit
  report the amp sends when Stentor hasn't keyed the radio, and hasn't seen it
  transmitting in the last 10 seconds, and no other report came in those 10
  seconds, is logged as "Amp reported a transmission Stentor didn't key and
  didn't see the KX2 make", with how long ago Stentor last unkeyed it.
  Transmissions keyed by VARA, fldigi and the like are seen on the radio or
  come in a run of reports, so they aren't logged each time.
- **Last TX (optional, off by default):** power and SWR after every
  transmission, from the amp's automatic transmit reports (Settings → Amplifier
  → "Amp transmit reports", or `--tx-reports`). In earlier testing the HR-50
  was seen to miss the start of transmissions in COR mode with the reports on,
  but misses also happened with them off, so the reports may not have been the
  cause. If you turn them on, watch for missed transmissions; if any
  come back, turn them off again. With them off, the reports are on only during
  tunes, as before.
- **Radio buttons:** VFO A, VFO B, A/B (swap), Split, ATT, PRE, NB and PTT,
  green when on (PTT red while keyed), read back from the radio every 5 seconds
  so changes made on the radio show too. PTT shows within about a second of
  the radio keying or unkeying, from the transmit check Stentor already makes
  once a second (no extra questions to the radio). PTT keys the radio only at or below the
  power limit; while it's keyed, everything else is grayed out. A/B uses the
  radio's own FA/FB commands (Elecraft and Kenwood), since Hamlib has no A/B swap
  for the KX2.
- **Your own buttons:** eight, each with a label, radio commands and an **Amp** setting, set with **Edit buttons…**. They start
  as HR50 On, HR50 Off, DATA and CW, with four empty. None of them work while
  tuning or transmitting.
  - **Amp –** (DATA, CW): sends the commands, then turns the radio back down to
    the limit if they set it higher (unless the amp is bypassed).
  - **Amp On** (HR50 On): sends the commands, brings the radio to the limit, and
    only then sets the amp to COR (PTT if that's your Start mode) and its ATU
    as at Start (Bypass by default). If the power can't be confirmed, the amp is
    left alone.
  - **Amp Off** (HR50 Off): sets the amp to OFF and the ATU to bypass first; only
    if the amp confirms OFF are the commands sent (HR50 Off's sets 5 W), and the
    radio is then left at that power.
- **Keeps the radio at or below 1 W** (`--max-power`), checking every 2 seconds,
  whenever the amp may amplify. Only while the amp is known to be OFF (bypassed)
  is there no limit; in QRP the QRP power for the mode is the limit (see
  below). A limit above 5 W needs you to accept a warning (see below).
- **Follows the amp.** Every 2 seconds, once the radio has been idle for 10
  seconds (no transmission seen, no transmit report from the amp), Stentor
  asks the amp its mode. It doesn't ask while the radio is in use: a question
  arriving as a transmission starts once hung the HR-50 in transmit until it
  was powered off. While in use, each transmit report gives the amp's mode
  instead (with "Amp transmit reports" on). (To check the radio isn't
  transmitting, it reuses Last TX's PTT reading from the same moment rather
  than asking the radio again.) A change on the amp's front panel during a
  busy session is noticed at its next transmit report, or 10 seconds after
  the session goes quiet. If it was changed on the amp's front panel,
  the radio is set to match, as with the Mode buttons below. If the amp
  doesn't answer, its mode counts as unknown and the limit applies at once,
  but no commands are sent to the radio (it may be transmitting); in QRP, the
  QRP power is put back once the amp answers in QRP again.
- **The amp's Mode buttons set the radio to match,** using your radio Start
  and Stop commands (on the KX2: its ATU off and 1 W, or its ATU on and 5 W):

  | Mode button | Radio |
  |---|---|
  | PTT or COR | Start commands and the power limit first, then the amp |
  | QRP (no amplifier) | The amp first (it must confirm QRP), then the radio set up for QRP (see QRP below) |
  | OFF | The amp first; once it confirms OFF, the Stop commands |

- **QRP.** In QRP mode the HR-50's power amplifier is bypassed and the radio's
  output goes straight to the HR-50's ATU. Its manual gives the most it can
  take in QRP: **20 W with the T/R relay, 5 W with the QSK board.** Settings
  (Amplifier section):

  | Setting | What it does |
  |---|---|
  | Amp ATU in QRP | **Bypass:** your Stop commands (KX2: its own ATU on), the HR-50's ATU bypassed. **Active:** your Start commands (KX2: its ATU off), the HR-50's ATU active. Empty until you choose. |
  | QSK board installed | **yes** if your HR-50 has the QSK board (QRP maximum 5 W); **no** means the T/R relay (20 W). |
  | QRP power, CW / Data / SSB/AM/FM | The radio's power in QRP for each kind of mode. Empty until you fill them in. Data is DATA, PKT, DIG and RTTY modes; SSB/AM/FM is everything that isn't CW or Data. A number above the QRP maximum isn't accepted, and ticking QSK isn't accepted while one is above 5 W. |

  Going into QRP (the Mode button, or the amp's front panel): the amp first,
  then the radio commands and the amp's ATU as chosen, then the QRP power for
  the radio's mode. While in QRP:
  - **A mode change on the radio** to another kind (say CW to SSB) sets that
    kind's QRP power, higher or lower.
  - **Turned higher on the radio**, the power is pulled back to the setting
    within about 2 seconds. Turned lower, it's left alone.
  - **An empty setting is refused.** The QRP button does nothing, and the log
    says which setting to fill in. If the amp is put in QRP on its front panel
    (or found in QRP) with a setting empty, or the radio changes to a mode whose
    QRP power is empty, Stentor sets the amp **OFF** and sends your Stop commands.
  - A tune puts the radio back to its QRP power afterwards, not to the 1 W
    limit.
  - Leaving QRP works like the other Mode buttons: PTT or COR gets the Start
    commands and the limit before the amp amplifies.
- **A power limit above 5 W** (Radio power limit with amp): saving it brings up
  a warning that more than 5 W into the HR-50 while it amplifies is your
  responsibility. Cancel is the default; to go ahead you press **Use … anyway**.
  The accepted value is remembered; a higher one asks again. The log shows
  when the warning appears and whether it was accepted or cancelled, and each
  Settings save logs the power limit. On the command
  line the same needs `--accept-over-5w`, or Stentor won't start.
- **Tune now (HR-50)** is grayed out, and auto-tune skipped, while the amp is
  OFF or its ATU is in bypass (a band change then logs one line, "Not tuning
  automatically: ...", not a warning): the HR-50 only tunes when it goes into transmit,
  which it doesn't in OFF (seen on the radio: the tune failed and left the amp
  armed for the next transmission).
- **A tune where no power reached the amp** (its report says 0 W, e.g. on a
  band with no antenna) is shown as NOT tuned with a warning, not as the amp's
  "Timed Out" alone. Add such bands to "Never auto-tune on".
- **Tune KX2** starts the radio's own ATU tune (Hamlib's `G TUNE`). It works only
  while the amp is OFF (e.g. after HR50 Off), since the radio tunes at its own
  tune power, which Stentor doesn't hold to the limit. If the radio's ATU is set
  to bypass, it won't tune. The first transmission within 10 seconds of the
  press is its tune; anything after that is yours (Last TX). For those 10
  seconds Stentor checks 4 times a second, since a KX2 tune with a stored match
  can be over in under a second.
- **60m:** in 5351.5–5366.5 kHz the HR-50 won't tune unless the amp is in QRP.
- **Stop, in this order:** unkeys the radio; sets the amp to OFF with the ATU
  bypassed (in the window, by default); sends your Stop commands (5 W) only if
  the amp confirmed OFF; then stops `rigctld`. Closing the window or pressing
  Ctrl-C in Terminal does the same.

## Before you start

- **Close Flrig, or any other program using the radio's serial port.** Only one
  program can use it at a time, and `rigctld` needs it.
- **Install Hamlib:** `brew install hamlib` (Mac) or
  `sudo apt install libhamlib-utils` (Ubuntu). Check with `rigctld --version`.
- **Python 3.8 or newer with Tkinter and pyserial.** On a Mac with Homebrew:
  `brew install python python-tk`; on Ubuntu: `sudo apt install python3-tk
  python3-venv`. Then make a Python environment for Stentor with pyserial in it:
  ```bash
  python3 -m venv ~/stentor/venv && ~/stentor/venv/bin/pip install pyserial
  ```

## Setup

1. Make a folder and put `stentor.py`, `stentor_gui.py`, `make_app.sh`,
   this README and the `icons` and `tests` folders in it:
   ```bash
   mkdir -p ~/stentor
   ```
2. Start the window:
   ```bash
   ~/stentor/venv/bin/python ~/stentor/stentor_gui.py
   ```
3. The first time, Settings (⚙) opens. Pick the **HR-50 serial port** and the
   **radio serial port** (two different ports), check the radio's baud rate
   (38400 unless your KX2's RS232 menu says otherwise), and press **Save**.
4. Press **Start**.

### Double-click to start

```bash
cd ~/stentor && chmod +x make_app.sh && ./make_app.sh
```

- **macOS:** makes `~/Applications/Stentor.app` with the horn icon. Open it from
  Launchpad, Spotlight or `~/Applications`, and drag it to the Dock to keep it
  there. Its errors go to `~/Library/Logs/Stentor.log`. While it runs, the Dock may
  show a second icon for Python (the window is Python's): that's normal.
- **Linux:** adds Stentor to the applications menu
  (`~/.local/share/applications/stentor.desktop`). The serial ports need your
  user in the `dialout` group (`sudo usermod -aG dialout $USER`, then log out
  and in).

The script uses `venv/bin/python` in the Stentor folder if it's there, else `python3`; for
another, give it: `./make_app.sh /path/to/python`. It bakes in the folder and
Python paths, so run it again if either moves. It changes nothing else.

Or, for a Terminal shortcut, add to `~/.zshrc`:

```bash
alias stentor='~/stentor/venv/bin/python ~/stentor/stentor_gui.py'
```

Settings are kept in `stentor_settings.json` next to the program.

## Finding the ports

```bash
~/stentor/venv/bin/python ~/stentor/stentor.py --list-ports
```

The amp is the one you already use (e.g. `/dev/cu.usbserial-DO019R5Y`); the KX2
is the other (e.g. `/dev/cu.usbserial-833110`). Not sure? Unplug one USB cable,
press Refresh in Settings, and see which port disappears.

## The HR-50 switch

**HR-50 on / HR-50 off** in the top row says whether Stentor controls the amp.
It's remembered between sessions, and can be switched before Start or while
running.

- **HR-50 off at Start:** the amp is set to OFF with its ATU bypassed, and only
  once it confirms OFF does Stentor let go of its port. It's never set to COR.
  The radio then gets your **Stop** commands (KX2: its ATU on, 5 W), not the
  Start ones. If the amp doesn't answer (powered off), the radio runs without
  it all the same: the Stop commands and no power limit, and your HR50 Off
  button works. Stentor keeps looking for the amp; if it's switched on, it's
  set OFF with its ATU bypassed within a few seconds. (In those seconds an
  amp that powers up in COR or PTT could see the radio's power, 5 W with your
  Stop commands, within what the HR-50 takes: 6 W continuous.)
- **While it's off:** nothing is sent to the amp (no band following, no tunes;
  its buttons, Tune now, and any button of yours set to Amp On are grayed
  out). The radio has no power limit, and everything on the radio side works,
  including Tune KX2. The HR-50 dot is **amber**.
- **Switched off while running:** the same, from that moment (not while
  transmitting or tuning), then the radio Stop commands. If the amp doesn't
  answer at all (powered off), as at Start: the Stop commands, no limit, and
  it's set OFF when it answers. If it answers but doesn't confirm OFF, its
  control stays on and the radio isn't changed.
- **Switched on while running:** Stentor opens the amp's port again and takes
  it **as it is**: its mode and ATU aren't changed. Band following and its
  status resume. The radio is set to match the amp as found: in PTT or COR,
  the power limit at once and then your Start commands; in QRP, the QRP
  setup (or, with a QRP setting empty, the amp OFF); in OFF, nothing changes.
  If the amp still doesn't answer, the power limit and your Start commands at
  once, and it's set up as soon as it answers.
- **HR-50 on at Start:** Start works as always (radio to the limit, then the
  amp's mode and ATU from Settings). If the amp doesn't answer, the radio
  stays at the limit until it does: with the switch on, a silent amp may be a
  loose cable or the wrong port, not a powered-off amp. To use the radio
  without the amp, switch it off first.
- **Stop** with it off sends your radio Stop commands and nothing to the amp,
  which is already OFF.

## Winlink, VARA and other programs

While the program is running, `rigctld` listens on 127.0.0.1, port 4532. Set the
other programs to Hamlib's **NET rigctl** (model 2) at `127.0.0.1:4532`.

- **Start this program first**, so `rigctld` is running when they connect.
- **At Stop the program stops the `rigctld` it started,** and the other programs
  lose the radio. To keep it running, set Settings → rigctld → "Leave rigctld
  running at Stop" to **yes** (`--leave-rigctld`): Stop then leaves it running,
  the next Start uses it, and it keeps running after the window closes. To
  stop it, set that back to **no** and close the window. A `rigctld` started
  some other way (e.g. in Terminal) is used as it is and never stopped.
- `rigctld` is started with `-T 127.0.0.1`, so both `127.0.0.1` and `localhost`
  work.
- **MacWinlink:** if the log shows `rigctld: ... caught signal 15` right after
  MacWinlink starts, with no "Stopping rigctld." before it, something else
  stopped `rigctld`. Here that went away with a MacWinlink Helper update
  (December 2026); until you update, start MacWinlink first, or press Stop
  and then Start.

**fldigi:** Configure → Rig Control → Hamlib: tick **Use Hamlib**, Rig
**Hamlib NET rigctl**, Device `127.0.0.1:4532`; for fldigi to key the radio,
tick **PTT via Hamlib command**; then **Initialize** and **Save**. Don't let
fldigi open the radio's serial port itself (only `rigctld` can have it), and
leave its power control alone: while the amp is amplifying, Stentor turns the
radio back down to the limit within a few seconds. Audio still goes through
your sound card interface.

## The window

- **Top row:** Start/Stop, ⚙ Settings, the Log checkbox, the HR-50 switch
  (green when on), and dots for `rigctld` and the HR-50: green when connected,
  red when not answering, amber while the HR-50 switch is off.
- **Settings on a small screen** (such as an 11" laptop): the settings scroll
  (scroll bar or mouse wheel), and the Defaults, Cancel and Save buttons stay
  at the bottom, always in view.
- **Frequency**, in Arial 24 bold.
- **Radio** on the left and **Amplifier** with **Amp tuning** under it on the right,
  the same width.
  - **Radio:** Band ▼/▲ with the band it's on, the Filter (Hz) dropdown,
    the mode buttons (the radio's mode green; all grayed out while stopped,
    tuning or transmitting), the radio's power and limit, **Tune KX2**, the radio's **Last Tune**
    and **Last TX** (its own power and SWR meters, read once a second while it
    transmits; orange above 2:1, red above 3:1), the radio's firmware (read
    at Start; KX2 and KX3 only), the radio buttons, your own
    buttons and **Edit buttons…**. A short transmission (under a second) can be
    missed.
  - **Amplifier:** Mode (OFF, PTT, COR, QRP) and ATU (Bypass, Active) buttons,
    with the amp's temperature and supply voltage under them (read with the
    amp's mode every 2 seconds while not transmitting, and from each transmit
    report when "Amp transmit reports" is on). The active setting is green.
  - **Tuning:** Tune now, the Auto-tune checkbox, the last tune's result, SWR,
    power, band and time ("– (amp ATU bypassed)" while the amp's ATU is
    bypassed), and Last TX (SWR, power, band and time of the last
    transmission, when the reports are on). SWR above 2.0:1 shows orange, above
    3:1 red.
- **Log** (optional), newest line at the top. "Show every command and reply"
  adds the amp's and `rigctld`'s traffic; "Show rigctld output" shows what
  `rigctld` itself prints (in light blue). How much it prints is Settings → rigctld →
  "rigctld log detail" (0 = its normal output, 5 = everything, for a Hamlib bug
  report); it applies to a `rigctld` this program starts.
  The log is read-only. Cmd+A (Ctrl+A on Linux) selects it all and Cmd+C copies;
  **Copy all** copies the whole log in one go. New lines wait while you hold the
  mouse button to select, and the view doesn't jump while something is selected.

The window is 730 pixels wide by default; Settings → Window takes 640–730.

**Settings** are in two columns: Radio (name, port, baud rate,
Hamlib model, commands at Start and Stop, widest filter offered, poll and settle
times) and rigctld (port, leave running at Stop, log detail, path) on the left; Amplifier (port,
baud rate, power limit, mode and ATU at Start and Stop ("Amp ATU at Start and
HR50 On"; Bypass by default), transmit reports, "Read status every" for the
amp's status), Tuning (auto-tune, data modes, bands never auto-tuned, tune mode, power
and time) and Window (width) on the right.

## The command line

```bash
~/stentor/venv/bin/python ~/stentor/stentor.py \
  --port /dev/cu.usbserial-DO019R5Y --baud 19200 \
  --radio-port /dev/cu.usbserial-833110 \
  --radio-start-cmd 'MN023;MP001;MN255;PC010;' \
  --radio-stop-cmd 'MN023;MP002;MN255;PC050;' \
  --amp-mode cor --atu active --stop-amp-mode off --stop-atu bypass
```

Ctrl-C stops it, running the Stop steps first. `--ask` and `--set-only` set the
amp's mode and ATU and exit (they don't start `rigctld`).

## No SWR interlock

The program doesn't watch SWR during your transmissions: it would have to
question the amp while it transmits, which locked the HR-50 up in testing. Rely
on the HR-50's own protection.

## Notes on the KX2, Hamlib 4.7.2 and the HR-50

Found while testing, and handled by Stentor. They may help anyone else using
these together.

**The KX2 through Hamlib**

- **Firmware:** `RVM;` and `RVD;` give the MCU and DSP revisions (e.g.
  `RVM02.88;`); Stentor reads them at Start and shows them under Last TX.
- **The serial number can't be read over CAT:** the KX2 answers `?;` when its
  SER NUM menu (026) is read (`MN026;MP;`), as Elecraft's programmer's
  reference says.
- **Voltage, PA temperature and amp-hours** have no command of their own: the
  only way is to switch VFO B's display to them (`DB02`, `DB05`, `DB09`) and
  read its text, which changes what VFO B shows. Stentor doesn't read them.

- **Power has two scales, and one of them changes with the band.** Hamlib's
  `l`/`L RFPOWER` and `\power2mW` agree: 15 W full scale on 80m, 40m and 20m,
  12 W on 160m, 17m, 15m, 12m and 10m (PC010, 1.0 W, reads as level 0.0667 on
  20m). `\mW2power` uses yet another scale and isn't used. Stentor looks the
  scale up per mode and band, with a fresh frequency, rounds down when setting,
  and reads every setting back; if the radio ends up above what was asked, it
  says so and doesn't key. A scale from the wrong band would read 1.2 W as
  0.96 W, under a 1 W limit.
- **`PC` is in tenths of a watt.** Hamlib puts the KX2 in Elecraft's extended
  mode (`K22;`) when it opens the radio, so `PC010;` is 1.0 W and `PC050;` is
  5.0 W. (In the radio's normal mode `PC001;` is 1 W.)
- **Hamlib's NB read fails** (`u NB` gives RPRT -8; the radio answers `NB00;`,
  two digits). Each failed read flickered the KX2's TX LED, with no RF. Stentor
  uses the radio's own `NB;` / `NB1;` / `NB0;` on Elecraft radios, and any other
  control the radio won't report is read once, logged, grayed out and left
  alone.
- **ATT and PRE take only the values Hamlib lists** (dump_caps "Attenuator:"
  10 dB and "Preamp:" 1 dB on the KX2); anything else is refused (RPRT -1).
- **Hamlib has no A/B swap for the KX2,** so the A/B button uses the radio's own
  `FA`/`FB` commands.
- **Raw commands go through rigctld's `W` (send_cmd_rx), not `w`.** `w` waits for
  an end of line, which Elecraft replies never have, so it always timed out.
  `W … ;` stops at the radio's `;`. rigctld may send that reply without the
  `RPRT` line its other answers end with, so Stentor takes the reply as soon as
  it arrives and drops the connection after each raw command. Commands with no
  reply get `ID;` added, so the radio always answers.
- **The KX2's own ATU tune** is Hamlib's `G TUNE`. It tunes at the radio's tune
  power, not the power setting.
- **Hamlib's "passband" is the filter width.** Stentor sets the mode with
  passband `-1` ("no change"), so the radio keeps its own width for each mode.

**rigctld**

- **DTR and RTS are held off** (`-C dtr_state=OFF,rts_state=OFF`). Opening a
  serial port on macOS or Linux turns them on, and the KX2 can treat them as PTT
  or a CW key (menu PTT-KEY). `--dtr-rts leave` leaves them as the port opens.
- **On macOS, `rigctld` without `-T 127.0.0.1` may listen only on IPv6,** so
  `127.0.0.1` gets no answer. Stentor always starts it with `-T 127.0.0.1`.
- **Ctrl-C in Terminal goes to every program started from it.** `rigctld` is
  started in its own session, so it keeps running until Stentor has unkeyed the
  radio and sent its Stop settings, and only then is stopped.

**Other radios (found by simulating them through the real Hamlib 4.7.2)**

- **KX2 and KX3: Hamlib takes the power scale from the band the radio says
  it's on** (`BN`), not from the frequency. With a KXPA100 connected it uses a
  110 W scale.
- **FTX-1: Hamlib gives a 100 W scale** (`\power2mW`) but sets and reads the
  power against the Field Head's 6 W (battery) or 10 W (12 V). 1 W would read
  as 10 W, so Stentor reads and sets the FTX-1's power with its own `PC`
  command, in watts. Its lowest power is 0.5 W.
- **IC-705: the power is set in steps of 1/255 of 10 W,** so 1 W reads as
  0.98 W. Off its transmit ranges Hamlib falls back to a 100 W scale. Hamlib can't read its VFO (A/B); Stentor
  stops asking after the first try.
- **The FTX-1 and IC-705 list many modes** (C4FM, D-STAR, WFM...): only the
  usual HF modes get a button.
- **A raw command that sends no reply** (e.g. setting the power) makes
  `rigctld` wait one of the radio's timeouts (1 s on the KX2, 2 s on the FTX-1)
  before it answers. Stentor only does this at Start, tunes and Stop.

**The Hardrock-50**

- **It can't tune while it's OFF:** it never goes into transmit, and is left
  armed to tune on the next transmission. Tune now is grayed out while the amp
  or its ATU is bypassed.
- **A tune with no power reaching the amp** (e.g. on a band with no antenna)
  reports "Timed Out" and 0 W; Stentor shows it as NOT tuned.
- **Keyed in DATA, the radio puts out no RF,** so the amp never tunes and stays
  armed. A tune waits after the mode change, retries once if the amp sees no RF,
  and warns you if the amp is left armed.
- **Don't question it while it transmits.** Frequent questions during transmit
  locked the HR-50 up until it was power-cycled, so Stentor doesn't.
- **Its automatic transmit reports are off by default** except during tunes;
  with them on, it was seen in earlier testing to miss the start of
  transmissions in COR mode. Last TX turns them on for the whole session.
- **If something on the amp stops responding** (e.g. the ATU setting is accepted
  but not acted on), power-cycle the amp.

## Options

A local add-on file, `stentor_local.py` next to `stentor.py`, can add options
and change how frequencies outside the ham bands are handled. It isn't part of
Stentor; without it, nothing changes (see the comment near the top of
`stentor.py`).

| Option | What it does |
|---|---|
| `--port` | HR-50 serial port (required) |
| `--baud` | HR-50 baud rate (default 9600; the window uses 19200) |
| `--startup-wait` | Seconds to wait after opening the amp's port (default 2) |
| `--radio-port` | The radio's serial port (needed unless `rigctld` is already running) |
| `--radio-model` | Hamlib model number (default 2044 = KX2; `rigctl -l` lists them) |
| `--radio-baud` | The radio's baud rate (default 38400) |
| `--rigctld-port` | Port `rigctld` listens on (default 4532) |
| `--rigctld-host` | Where `rigctld` is (default 127.0.0.1; only started on this computer) |
| `--dtr-rts` | DTR and RTS on the radio's port for a rigctld Stentor starts: `off` (default) or `leave` |
| `--rigctld-path` | Full path of `rigctld`, if it isn't found automatically |
| `--rigctld-verbose` | How much `rigctld` itself reports, 0–5 (default 0) |
| `--leave-rigctld` | Leave the `rigctld` this program started running at Stop |
| `--radio-start-cmd` | Raw radio commands at Start, before the power check (no spaces) |
| `--radio-stop-cmd` | Raw radio commands at Stop; not sent if the amp didn't confirm `--stop-amp-mode` |
| `--amp-mode` | Amp keying mode at Start: `off`, `ptt`, `cor`, `qrp` |
| `--atu` | Amp ATU at Start and HR50 On: `bypass` or `active` |
| `--stop-amp-mode` | Amp keying mode at Stop, before the Stop commands |
| `--stop-atu` | Amp ATU at Stop |
| `--set-only` | With `--amp-mode`/`--atu`: set them and exit |
| `--ask` | Read amp settings, print them and exit (read-only commands only) |
| `--list-ports` | List serial ports and exit |
| `--poll` | Seconds between frequency polls (default 0.5) |
| `--mode-poll` | Seconds between mode and filter reads, for the window (default 2) |
| `--settle` | Frequency must be still this long before acting (default 1.5; the window uses 0.5) |
| `--tune` | `band` (default): tune on a band change; `never` |
| `--tune-now` | Also tune at Start |
| `--tune-mode` | Mode for the tuning carrier (default AM) |
| `--tune-power` | Radio power while tuning (default 1 W; never more than `--max-power`) |
| `--tune-seconds` | Time to stay keyed while tuning (default 3) |
| `--no-tune` | Bands never auto-tuned (default 30m; `none` for every band) |
| `--tx-reports` | Keep the amp's transmit reports on, for Last TX (off by default) |
| `--hr50-off` | HR-50 control off: at Start the amp is set OFF with its ATU bypassed (it must confirm), then left alone; no power limit (the window's HR-50 switch) |
| `--tune-in-data` | Allow automatic tunes in data modes |
| `--max-power` | Highest radio power with the amp (default 1 W); above 5 W needs `--accept-over-5w` |
| `--accept-over-5w` | Accept a `--max-power` above 5 W (at your own risk) |
| `--qrp-atu` | In QRP: `bypass` (Stop commands, radio's own ATU; HR-50 ATU bypassed) or `active` (Start commands; HR-50 ATU active). No default: QRP is refused until set |
| `--qsk` | The HR-50 has the QSK board (QRP maximum 5 W; without it 20 W) |
| `--qrp-power-cw`, `--qrp-power-data`, `--qrp-power-ssb` | Radio power in QRP for CW, data modes, and everything else. No default: QRP is refused in that mode until set |
| `--power-check` | Seconds between power checks (default 2) |
| `--radio-tx-poll` | Seconds between PTT reads for the Radio section's Last TX and Last Tune (default 1; 0 = off) |
| `--controls-poll` | Seconds between reads of VFO, split, ATT, PRE, NB and PTT (default 5) |
| `--status-every` | Also read the amp's status this often (default 0 = off) |
| `--rig-name` | Radio name in messages (default KX2) |
| `-v`, `--verbose` | Show every command and reply, including `rigctld`'s own output |

## Hardrock-50 commands used

| Command | Meaning |
|---|---|
| `FA00007074000;` | The radio's frequency, in Hz |
| `HRBN7;` / `HRBN;` | Set / read band (0 = 6m … 5 = 20m, 6 = 30m, 7 = 40m, 8 = 60m, 9 = 80m, 10 = 160m) |
| `HRTU1;` / `HRTU;` | Arm the ATU to tune on the next transmission / read whether it's armed |
| `HRTS;` | Result of the last tune |
| `HRRP0;` / `HRRP1;` | Turn off / on automatic transmit reports (on only during tunes, unless Last TX is on) |
| `HRMX-P…-A…-S…-T…-K…-B…-V…-;` | Transmit report: peak power, average power, SWR×10, temperature, keying mode, band, voltage |
| `HRRX;` | Status: keying mode, band, temperature, voltage |
| `HRMD0;`–`HRMD3;` / `HRMD;` | Set / read keying mode: 0 = OFF, 1 = PTT, 2 = COR, 3 = QRP |
| `HRAT1;` / `HRAT2;` / `HRAT;` | ATU bypass / active / read |

## Tests

The `tests` folder holds an automated test suite: a simulated HR-50 on a
pseudo-terminal and a fake `rigctld` that answers like a KX2 through Hamlib
4.7.2 (its two power scales, `PC` in tenths of a watt, per-mode filter widths).
They run the program through Start and Stop, band following, tuning from DATA,
the no-RF retry and "still armed" warning, the 60m rule, mode and filter
changes, the radio buttons and your own buttons, the power limit and its scale on
each band, the amp's bypass, the transmit reports and Ctrl-C.

```bash
~/stentor/venv/bin/pip install pytest
cd ~/stentor && ~/stentor/venv/bin/python -m pytest -q tests
```

It takes about two and a half minutes, and needs no radio or amp. The
program's waits for real hardware run 4 times faster in the tests
(`STENTOR_TEST_SPEED=1` for full length).

`tests/test_radios.py` also runs Stentor through the **real `rigctld`**
against simulated KX2, KX3, IC-705 and FTX-1 radios (`tests/radios/`), which
speak each radio's own CAT commands (Elecraft, Icom CI-V, Yaesu), so Hamlib's
own code for each radio is what's tested. It needs Hamlib built in
`$HAMLIB_PREFIX` (`bin/rigctld`, `lib/`) and is skipped otherwise; it takes
about five minutes.

## Uninstall

Delete the `stentor` folder, remove the `stentor` alias from `~/.zshrc` if you
added one, and delete
`~/Applications/Stentor.app` (macOS) or
`~/.local/share/applications/stentor.desktop` and the `stentor.png` files in
`~/.local/share/icons/hicolor/*/apps/` (Linux).
Hamlib can be removed with `brew uninstall hamlib`.

## License

Copyright (C) 2026 the Stentor author.

Stentor is free software: you can redistribute it and/or modify it under the
terms of the GNU General Public License as published by the Free Software
Foundation, version 3 of the License, or (at your option) any later version.
It is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY;
without even the implied warranty of MERCHANTABILITY or FITNESS FOR A
PARTICULAR PURPOSE. See `LICENSE` for the full text.

Hamlib, which Stentor runs as a separate program, is LGPL; pyserial is BSD.
