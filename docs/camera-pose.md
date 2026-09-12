# Camera pose repeatability

A fixed camera that drifts between sessions quietly poisons a dataset. The policy
learns pixel positions, so a tripod knocked 2 cm sideways on day three means the
episodes recorded on day three disagree with days one and two about where the board
is — and at rollout time the arm reaches for where the board *was*. Nothing in the
recording pipeline notices; you find out when the policy misses.

`scripts/check_camera.sh` makes that measurable. Four printed ArUco tags give the
camera something rigid to measure itself against, and the check reports drift in
millimetres and degrees against a saved reference.

Nothing about it is chess-specific — the tags define the reference frame, so it
works for any fixed-camera tabletop task.

## 1. Print the tags

```bash
./scripts/check_camera.sh --generate-markers tags.png
```

Writes an A4 sheet of four 40 mm ArUco tags (IDs 0–3). **Print at 100% scale** — no
"fit to page", no "shrink to printable area". The sheet has a 100 mm bar on it;
measure it with a ruler after printing. If it isn't 100 mm, the millimetre figures
will all be scaled by the same error, so reprint.

Different size: `--marker-mm 30 --generate-markers tags.png`, and set
`POSE_MARKER_MM` in `config.env` to match. Bigger tags are detected more precisely;
they just have to fit outside the arm's working area.

## 2. Stick them on

Stick the tags **on the board itself** — its white margin, outside the playing grid —
not on the table.

This matters. The tags are the reference frame, so the check measures *camera
relative to whatever the tags are stuck to*. On a loose vinyl mat that slides
around, tags on the table would report a perfect PASS while the board itself had
crept 5 mm. Tags on the mat measure camera-vs-board, which is what the policy
actually cares about.

Requirements: all four flat (a curled tag reads as tilt), spread as far apart as
they fit, all visible in frame, and clear of where the arm and the pieces go. Tape
them down properly — a tag that shifts is indistinguishable from a camera that moved.

## 3. Aim the camera, once

```bash
./scripts/check_camera.sh --live
```

A window shows the live view: **blue outlines** where the tags were in the reference,
**green** where they are now, an orange arrow for the drift (exaggerated 8×), and the
live numbers. Nudge the tripod until everything reads `ok`.

The arrow shows how the board has drifted *in frame* — nudge the camera the same
direction to cancel it (moving the camera right slides the image content left).

Press **s** to save what you see as the new reference, **q** to quit. The first time
through you have no reference yet, so aim by eye and save with:

```bash
./scripts/check_camera.sh --save-reference
```

That writes `camera_reference.json` (plus a `.png` of the frame, for eyeballing
later). It's machine-specific, like `config.env` — commit it in your fork if you
want the setup pinned, or leave it untracked.

## 4. Check it every session

```bash
./scripts/check_camera.sh
```

```
reference: saved 2026-08-29T11:58:50+02:00, 4 tags
tags seen: 0, 1, 2, 3 (4/4)   scale: 0.2669 mm/px

  metric    measured    tolerance
  shift     13.37 mm    <= 3.00 mm    FAIL  12.5 mm right, 4.7 mm up in frame
  rotation  1.40 deg    <= 0.50 deg   FAIL  rolled clockwise
  scale     3.00 %      <= 1.00 %     FAIL  camera lower / closer
  tilt      0.03 mm     <= 2.00 mm    PASS

RESULT: FAIL - camera has moved; re-aim it or re-save the reference.
```

Exit code is 0 on pass, 1 when something is out of tolerance, 2 when the tags
couldn't be read — so it chains as a gate:

```bash
./scripts/check_camera.sh && ./scripts/record.sh
```

## Reading the four numbers

The four are independent — each isolates one way a tripod moves:

| Metric | What moved | Fix |
|---|---|---|
| `shift` | Camera panned sideways, or the board slid | Nudge the camera the direction the arrow points |
| `rotation` | Roll about the lens axis — head not level | Level the tripod head |
| `scale` | Camera height changed (+1% ≈ 1% closer) | Raise or lower the column |
| `tilt` | Pitch or yaw — no longer square to the board | Re-level the head; this is the fiddly one |

`tilt` is the residual: how much the tags' *shape* changed after accounting for the
other three. It's what separates "the camera is square-on but in the wrong place"
(easy to fix) from "the camera is looking at the board from a different angle"
(harder, and worse for the dataset).

All four are in physical units on the board plane, so the tolerances hold at any
capture resolution — resolution changes precision, not correctness.

## Tuning the tolerances

Defaults in `config.env`:

```
POSE_TOLERANCE='{"shift_mm": 3, "rotation_deg": 0.5, "scale_pct": 1.0, "tilt_mm": 2}'
```

Pick real ones by measuring your own noise floor: with everything bolted down and
untouched, run the check ten times. Whatever it reports is measurement noise —
lighting flicker, sensor noise, auto-exposure. Set each tolerance several times
that, and well under the drift that would actually hurt: for a 30 mm chess square,
a 3 mm shift is a tenth of a square.

Tighter isn't better. A tolerance inside your noise floor produces failures you
can't fix by adjusting anything, and you'll start ignoring the check.

## Limits worth knowing

- **The tags are the reference frame.** Everything is measured relative to them. If
  a tag peels off and gets re-stuck slightly differently, the check reports camera
  drift that never happened. Re-save the reference after touching the tags.
- **Fewer than 4 tags visible** is reported as a warning, and the result says so.
  Below 3, `tilt` reads `n/a` rather than `0.00` — two tags barely constrain
  rotation about the axis joining them, so a zero there would be a false all-clear.
- **It measures pose, not the picture.** Focus, exposure, white balance and lighting
  can all change while the pose is perfect. The camera being in the right place is
  necessary, not sufficient.
- **Needs macOS camera permission**, so run it from Terminal like the other
  camera-facing commands.
