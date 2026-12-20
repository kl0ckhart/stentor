# Changelog

All versions were tested with an Elecraft KX2, a HobbyPCB Hardrock-50 and
Hamlib 4.7.2 on macOS unless noted.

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
