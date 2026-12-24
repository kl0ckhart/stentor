# Changelog

All versions were tested with an Elecraft KX2, a HobbyPCB Hardrock-50 and
Hamlib 4.7.2 on macOS unless noted.

## 0.9.9

- "Amp reported a transmission Stentor didn't key and didn't see" is no longer
  logged for a report that comes within 10 s of the one before: VARA's short
  acknowledgements can be too brief for the PTT reading to catch.
- New icons, in an `icons` folder (replacing `stentor_icon.png`): `make_app.sh`
  puts `stentor.icns` in the Mac app and the Linux sizes (16–512 px) in
  `~/.local/share/icons/hicolor`, and the window uses them too. Run
  `make_app.sh` again to get them. On Linux it removes the old
  `~/.local/share/icons/stentor.png`.
- README: the 0.9.8 hang fix confirmed in Winlink and VarAC sessions on macOS
  and Xubuntu; a note on MacWinlink Helper stopping `rigctld`.

## 0.9.8

- The amp isn't asked its mode while the radio is in use: only once the radio
  has been idle 10 s. A question arriving as a VARA transmission started hung
  the HR-50 in transmit until it was powered off. While in use, the mode comes
  from the amp's transmit reports.
- Fixed: with the amp not answering, Stentor asked HRRX twice before HRMD.
- Settings fits small screens (e.g. an 11" MacBook Air under Xubuntu,
  1366×768): the Defaults, Cancel and Save buttons stay at the bottom, always
  visible, and the settings above them scroll when they don't fit.

## 0.9.7

- The radio can be used without the amp powered on: with the HR-50 switch
  off and the amp not answering, Start sends the Stop commands (KX2: ATU on,
  5 W) with no power limit, and the HR50 Off button works. Before, the radio
  was held at 1 W until the amp could be confirmed OFF. Stentor keeps looking
  for the amp, and sets it OFF within a few seconds once it's switched on.
- The same when the switch is turned off while the amp is silent. Turned on
  again while it's still silent: the limit and Start commands at once.
- With the HR-50 switch on, a silent amp still means the 1 W limit.

## 0.9.6

- Efficiency: the amp's status reply is read in one place; the 2 s amp
  check reuses Last TX's PTT reading from the same pass instead of asking
  the radio again.
- An amp mode check with no answer (the amp busy, or a moment without power)
  no longer sends the Start commands to the radio, which could happen in the
  middle of a transmission. The limit still applies until it answers, and in
  QRP the QRP power is put back afterwards.

## 0.9.5

- "Amp reported a transmission Stentor didn't key" is now logged only when
  the radio wasn't seen transmitting either (within 10 s). Transmissions
  keyed by VARA, fldigi and the like no longer fill the log.
- The over-5 W warning writes to the log when it's shown, accepted or
  cancelled, and every Settings save logs the power limit with the amp.

## 0.9.4

- QRP fixed: the power check pulled the radio back to the 1 W limit right
  after QRP put it up, and COR to QRP stayed at 1 W.
- QRP settings (Amplifier section): **Amp ATU in QRP** (Bypass: the Stop
  commands, radio's own ATU on, HR-50 ATU bypassed; Active: the Start
  commands, HR-50 ATU active), **QSK board installed** (QRP maximum 5 W;
  otherwise the T/R relay, 20 W, from the HR-50 manual), and **QRP power** for
  CW, Data and SSB/AM/FM. All start empty; QRP is refused until they're set,
  and a QRP power above the maximum isn't accepted.
- Into QRP: the amp first (it must confirm), then the radio. In QRP the power
  is held at the setting for the mode (pulled back if higher, left if lower),
  and a mode change sets that mode's power.
- Stentor follows the amp: its mode is read every 2 s (not while
  transmitting), and a change on its front panel sets the radio to match. QRP
  found with a setting empty, or a mode change to an empty one: the amp is set
  OFF with the Stop commands.
- A power limit above 5 W needs a warning accepted in Settings, or
  `--accept-over-5w` on the command line.
- A tune in QRP puts the radio back to its QRP power, not the 1 W limit.
- The amp's temperature and voltage are read with its mode, every 2 s.

## 0.9.3

- The radio is set to match the amp, with your radio Start and Stop commands
  (KX2: its ATU off and 1 W, or its ATU on and 5 W):
  - Mode PTT or COR: Start commands and the limit first, then the amp.
  - Mode QRP (the HR-50's ATU only, no amplifier): Start commands, then the
    power put back as it was.
  - Mode OFF: the amp first; once it confirms OFF, the Stop commands.
  - HR-50 switch off while running: amp OFF + bypass, then Stop commands.
  - HR-50 switch on: as the amp is found (PTT/COR, QRP, or OFF: no change).
  - Start with the HR-50 switch off: the Stop commands, not the Start ones
    (the Start commands only while the amp can't be confirmed OFF).

## 0.9.2

- The HR-50 button is now a switch, **HR-50 on / HR-50 off**, remembered
  between sessions and usable before Start. With it off, Start sets the amp
  OFF with its ATU bypassed (it must confirm) and never to COR, then leaves it
  alone; the radio has no power limit. If the amp doesn't answer, the radio is
  held at the limit until it can be set OFF.
- The HR-50 dot is amber while the switch is off.
- The **Start rigctld** button is gone: it left the amp unmanaged with no power
  limit. "Leave rigctld running at Stop" still keeps rigctld for Winlink, VARA
  or fldigi between sessions.
- Cleanup: unused code removed (an amp report query, the rigctld button's
  handling).

## 0.9.1

- **Stop HR-50 / Start HR-50** button in the top row, while Stentor runs.
  Stop HR-50: the amp OFF with its ATU bypassed (it must confirm OFF), then
  Stentor lets go of its port; the radio keeps running with no power limit,
  and nothing more is sent to the amp. Start HR-50: the amp taken back as it
  is (mode and ATU unchanged), band following resumed, the limit back unless
  it's OFF.

## 0.9.0

- The radio's firmware revisions are read at Start and shown in the Radio
  section under Last TX, e.g. "KX2 firmware: MCU 02.88, DSP 01.12" (Elecraft
  RVM and RVD; nothing is shown for radios Stentor can't read them on).
- The KX2's serial number can't be read: it answers `?;` when its SER NUM
  menu (026) is read over CAT, as Elecraft's programmer's reference says.

## 0.8.9

- With the amp's transmit reports on (Last TX), Temp and Volts follow each
  report the amp sends after a transmission, without asking the amp anything.
  Before, they were only read at Start, after tunes and after amp changes.

## 0.8.8

- Filter widths offered are each radio's own: KX2 and KX3 50-950 Hz in 50s,
  then 1000-4000 Hz in 100s (it was 10-100 Hz in 10s, which the KX2 doesn't
  have); other radios, Hamlib's list for the mode (IC-705 CW: 250, 500,
  1200 Hz). The list follows the mode.
- Frequencies outside the ham bands leave the amp where it was again, as
  before 0.8.6. A local add-on file (stentor_local.py, not part of Stentor)
  can change that; see the comment near the top of stentor.py.

## 0.8.7

- An experiment with frequencies outside the ham bands (taken out in 0.8.8).
- An HR-50 that doesn't answer at Start (switched off) is looked for every
  3 seconds; when it answers it gets the band, its mode and ATU, and its
  reports setting. Until then the radio stays at or below the power limit.
- Simulated KX3, IC-705 and FTX-1 radios, run through the real `rigctld`
  (tests/test_radios.py). What they found:
  - FTX-1: power is now read and set with its own PC command in watts;
    Hamlib's 100 W scale read 1 W as 10 W, and the amp was never set to COR.
  - Only the usual HF modes get a mode button (the FTX-1 lists 30 modes).

## 0.8.6

- An experiment with frequencies outside the ham bands (taken out in 0.8.8).

## 0.8.5

- The amp's ATU is bypassed by default, for an external tuner. The setting
  "Amp ATU at Start" is now "Amp ATU at Start and HR50 On": HR50 On sets the
  ATU to it (it used to always set Active). Saved settings keep their value.
- With the amp OFF or its ATU bypassed, a band change logs "Not tuning
  automatically: ..." once, instead of a warning. Tune now still explains why
  it won't tune.

## 0.8.4

- The amp's Last Tune shows "– (amp ATU bypassed)" while its ATU is bypassed
  (Bypass, or HR50 Off), instead of an old result. The result comes back when
  the ATU is active again.

## 0.8.3

- Band ▼ and ▲ buttons in the Radio section, with the band shown between them.
  On the KX2 they use its BN command, so each band comes back where you left
  it, and a band the radio doesn't have (6m) is skipped. Refused while
  transmitting or tuning.
- Mode buttons in place of the mode dropdown: the radio's own modes, five to
  a row, the current one green. PKTUSB and PKTLSB are shown as PKT-U and PKT-L.

## 0.8.2

- The PTT button now lights and goes out within about a second of the radio
  keying or unkeying (it could lag up to 5 seconds). It uses the once-a-second
  transmit check Stentor already makes, so the radio gets no extra questions.
- README: notes that Stentor is a personal tool shared as is.

## 0.8.1

- Tune KX2: a quick tune (under a second, e.g. with a stored match) is no longer
  missed. For 10 seconds after the press the radio is checked 4 times a second,
  and a transmission seen by any of Stentor's PTT reads counts. Seen on 40m and
  30m, where the tune left no Last Tune.

## 0.8.0

- Fewer questions to the radio while idle (about 48 every 10 seconds, down from
  59): one PTT read shared by Last TX and the button states, the frequency read
  once per pass, and the mode and filter read every 2 seconds instead of every
  second (`--mode-poll`). Checks that guard keying, band switches, tunes and the
  power limit still ask the radio fresh.
- Code cleanup: one place decides when the amp may amplify; buttons saved before
  0.7.0 are converted once when the settings load.
- README: the notes on the KX2, Hamlib and the HR-50 are written as current
  facts; history moved here. Flrig and the old program names are mentioned only
  where they help (no Flrig needed; close it before starting).
- GPL-3.0-or-later license, `.gitignore`, and notes that the program is
  vibe-coded and used at your own risk.
- Faster test suite.

## 0.7.x

- **0.7.5** A tune where the amp reports 0 W (e.g. no antenna for the band) shows
  as NOT tuned, with a warning. Tune KX2: only the first transmission within
  10 seconds counts as its tune.
- **0.7.4** The KX2's power scale is looked up per mode *and band* (Hamlib uses
  15 W full scale on 80m-20m and 12 W on 160m and 17m-10m). Before, a scale read
  on 15m could make 1.2 W on 20m read as 0.96 W, under the limit.
- **0.7.3** Layout fixes at narrow window widths; Last Tune / Last TX lines wrap.
- **0.7.2** Tune KX2 moved to the Radio section, with the radio's own Last Tune
  and Last TX (its power and SWR meters). `make_app.sh` makes a double-click app
  (macOS) or menu entry (Linux), with an icon.
- **0.7.1** Tune now is refused while the amp is OFF or its ATU is bypassed (the
  HR-50 can't tune then, and was left armed). New Tune KX2 button, allowed only
  with the amp OFF.
- **0.7.0** Your own buttons get an Amp setting. HR50 Off: amp and ATU to bypass
  first, then the commands, no power limit while bypassed. HR50 On: radio to the
  limit first, then the amp to COR and the ATU active. The amp's PTT and COR
  buttons turn the radio down first. Fixed a transmit report being lost when it
  arrived with the amp's reply to a question.

## 0.6.x

- **0.6.6** NB uses the radio's own `NB;` command on Elecraft radios.
- **0.6.5** ATT and PRE use the values Hamlib lists for the radio (PRE was
  refused before).
- **0.6.4** A control the radio won't report is read once and left alone. The
  failing NB read every 5 seconds was flickering the KX2's TX LED.
- **0.6.3** DTR and RTS held off on the radio's serial port.
- **0.6.2** Power converted on the scale Hamlib really uses for the KX2. Before,
  1 W read as 0.8 W and setting 1 W (tunes, the power limit) gave 1.25 W. Every
  power setting is now read back. A transmission the amp reports that Stentor
  didn't key is logged.
- **0.6.1** The log is read-only; Cmd+A / Copy all; new lines wait while you
  select.
- **0.6.0** Radio buttons (VFO A, VFO B, A/B, Split, ATT, PRE, NB, PTT) and eight
  of your own command buttons; the radio status panel was removed.

## 0.5.x and earlier

- **0.5.4** Raw radio commands through rigctld's `W` read the reply reliably
  (no more timeouts at Start and Stop).
- **0.5.x** Radio section next to the amp's, rigctld Start/Stop button and log,
  settings in one place.
- **0.4.1** Renamed Stentor (was `hr50rig`).
- **0.4.0** Cleanup: automated test suite, fewer radio questions, one settings
  normalizer.
- Earlier versions (`hr50rig`, and before that `hr50_follow`, which worked
  through Flrig) added band following, tuning from DATA with a no-RF retry, the
  1 W limit, Start/Stop commands, modes and filter widths, and Last TX.
