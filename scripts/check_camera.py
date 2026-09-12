#!/usr/bin/env python
"""Verify the fixed camera is back in (approximately) the same pose as last time.

Four printed ArUco tags stuck to the work surface give the camera something rigid
to measure itself against. --save-reference records where their corners landed in
the frame; every later run re-detects them and reports how far the camera has
drifted, in millimetres and degrees on the board plane:

    shift     the surface slid sideways in frame  -> camera panned, or board moved
    rotation  in-plane roll about the optical axis -> tripod head not level
    scale     the surface got bigger or smaller   -> camera height changed
    tilt      its *shape* changed, not just its position -> camera pitched or
              yawed, i.e. it is no longer square-on

Nothing here knows about chess: the tags define the reference frame, so this works
for any fixed-camera tabletop task.

Usage (run from a Terminal that has macOS camera permission):

    uv run scripts/check_camera.py --generate-markers tags.png  # print at 100% scale
    uv run scripts/check_camera.py --live            # nudge the tripod, watch the HUD
    uv run scripts/check_camera.py --save-reference  # pin this setup as "correct"
    uv run scripts/check_camera.py                   # one-shot check

Exits 0 when every metric is inside --tolerance, 1 when any is outside, 2 when the
tags could not be read -- so `./scripts/check_camera.sh && ./scripts/record.sh`
refuses to record through a camera that has moved.
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REFERENCE = REPO_ROOT / "camera_reference.json"
DEFAULT_TOLERANCE = {"shift_mm": 3.0, "rotation_deg": 0.5, "scale_pct": 1.0, "tilt_mm": 2.0}
MARKER_IDS = (0, 1, 2, 3)
FONT = cv2.FONT_HERSHEY_SIMPLEX


# ─── ArUco detection ─────────────────────────────────────────────────────────

def make_dictionary(name):
    attr = f"DICT_{name}"
    if not hasattr(cv2.aruco, attr):
        sys.exit(f"unknown ArUco dictionary {name!r} (expected e.g. 4X4_50)")
    return cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, attr))


def make_detector(dictionary):
    params = cv2.aruco.DetectorParameters()
    # Sub-pixel refinement; without it corner noise swamps sub-degree rotations.
    params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    return cv2.aruco.ArucoDetector(dictionary, params)


def detect(detector, frame):
    corners, ids, _ = detector.detectMarkers(frame)
    if ids is None:
        return {}
    return {int(i): c.reshape(4, 2).astype(np.float64) for i, c in zip(ids.ravel(), corners)}


def mm_per_px(markers, marker_mm):
    """Board-plane millimetres per pixel, from the known printed edge length."""
    edges = [np.linalg.norm(c[i] - c[(i + 1) % 4]) for c in markers.values() for i in range(4)]
    return marker_mm / float(np.mean(edges))


# ─── Pose comparison ─────────────────────────────────────────────────────────

def similarity_fit(src, dst):
    """Least-squares rotation + uniform scale + translation taking src onto dst.

    Closed form (Umeyama), so it uses every point and never drops one the way a
    RANSAC fit can. Whatever it cannot explain is left in the residual, which is
    exactly the out-of-plane tilt we want to measure separately.
    """
    mu_s, mu_d = src.mean(axis=0), dst.mean(axis=0)
    s0, d0 = src - mu_s, dst - mu_d
    dot = float((s0 * d0).sum())
    cross = float((s0[:, 0] * d0[:, 1] - s0[:, 1] * d0[:, 0]).sum())
    theta = float(np.arctan2(cross, dot))
    scale = float(np.hypot(dot, cross) / (s0 ** 2).sum())
    rot = np.array([[np.cos(theta), -np.sin(theta)], [np.sin(theta), np.cos(theta)]])
    return scale, theta, rot, mu_d - scale * (rot @ mu_s)


def compare(ref_markers, cur_markers, marker_mm):
    """Return (metrics, shared_ids); metrics is None when too few tags are visible."""
    shared = sorted(set(ref_markers) & set(cur_markers))
    if len(shared) < 2:
        return None, shared
    src = np.vstack([ref_markers[i] for i in shared])
    dst = np.vstack([cur_markers[i] for i in shared])
    scale, theta, rot, offset = similarity_fit(src, dst)
    residual = np.linalg.norm(dst - ((scale * (rot @ src.T)).T + offset), axis=1)
    px2mm = mm_per_px({i: ref_markers[i] for i in shared}, marker_mm)
    delta = dst.mean(axis=0) - src.mean(axis=0)
    return {
        "shift_mm": float(np.linalg.norm(delta) * px2mm),
        "shift_xy_mm": [float(delta[0] * px2mm), float(delta[1] * px2mm)],
        "rotation_deg": float(np.degrees(theta)),
        "scale_pct": float((scale - 1.0) * 100.0),
        "tilt_mm": float(np.sqrt((residual ** 2).mean()) * px2mm),
        "mm_per_px": float(px2mm),
    }, shared


def evaluate(metrics, tol, n_tags):
    """[(name, measured, limit, unit, ok), ...], overall_ok; ok is None for n/a."""
    rows = [
        ("shift", abs(metrics["shift_mm"]), tol["shift_mm"], "mm"),
        ("rotation", abs(metrics["rotation_deg"]), tol["rotation_deg"], "deg"),
        ("scale", abs(metrics["scale_pct"]), tol["scale_pct"], "%"),
        ("tilt", abs(metrics["tilt_mm"]), tol["tilt_mm"], "mm"),
    ]
    # Two tags pin down position, roll and scale, but barely constrain rotation
    # about the axis joining them -- so with fewer than three, tilt is unmeasurable
    # rather than zero, and reporting it as 0.00 PASS would be a false all-clear.
    checked = [(n, v, t, u, None if (n == "tilt" and n_tags < 3) else v <= t)
               for n, v, t, u in rows]
    return checked, all(ok for *_, ok in checked if ok is not None)


def hint(name, m):
    """Which way it drifted, in words. Only meaningful once the value is non-trivial."""
    dx, dy = m["shift_xy_mm"]
    if name == "shift":
        return (f"{abs(dx):.1f} mm {'right' if dx > 0 else 'left'}, "
                f"{abs(dy):.1f} mm {'down' if dy > 0 else 'up'} in frame")
    if name == "rotation":
        return f"rolled {'clockwise' if m['rotation_deg'] > 0 else 'counter-clockwise'}"
    if name == "scale":
        return "camera lower / closer" if m["scale_pct"] > 0 else "camera higher / further"
    return "camera not square-on: pitch or yaw changed"


def notes(rows, metrics):
    """Direction hints for the metrics that have actually moved (>1/4 of tolerance).

    Below that the sign is just sensor noise, and naming a direction for it reads
    as a real finding when it is not.
    """
    return [hint(n, metrics) for n, v, t, _, ok in rows if ok is not None and v > 0.25 * t]


# ─── Reference file ──────────────────────────────────────────────────────────

def save_reference(path, frame, markers, args):
    payload = {
        "created": datetime.now().astimezone().isoformat(timespec="seconds"),
        "dictionary": args.dict,
        "marker_mm": args.marker_mm,
        "frame_size": [int(frame.shape[1]), int(frame.shape[0])],
        "mm_per_px": mm_per_px(markers, args.marker_mm),
        "markers": {str(k): v.tolist() for k, v in sorted(markers.items())},
    }
    path.write_text(json.dumps(payload, indent=2) + "\n")
    cv2.imwrite(str(path.with_suffix(".png")), frame)
    print(f"saved reference: {path}  ({len(markers)} tags: "
          f"{', '.join(str(k) for k in sorted(markers))})")
    print(f"saved reference image: {path.with_suffix('.png')}")


def load_reference(path, marker_mm):
    if not path.exists():
        sys.exit(f"no reference at {path}\n"
                 "Position the camera how you want it, then run with --save-reference.")
    data = json.loads(path.read_text())
    data["markers"] = {int(k): np.array(v, dtype=np.float64) for k, v in data["markers"].items()}
    if abs(data.get("marker_mm", marker_mm) - marker_mm) > 1e-6:
        print(f"warning: reference was saved with --marker-mm {data['marker_mm']}, "
              f"now running with {marker_mm}; millimetre figures will be off.")
    return data


# ─── Capture ─────────────────────────────────────────────────────────────────

def open_camera(index, width, height):
    cap = cv2.VideoCapture(index)
    if not cap.isOpened():
        sys.exit(f"could not open camera {index}.\n"
                 "On macOS this also happens when the calling process has no camera "
                 "grant -- run it from Terminal, not from another app's shell.")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    return cap


def grab(cap, warmup):
    """Read and discard `warmup` frames so auto-exposure/white-balance settle."""
    frame = None
    for _ in range(max(warmup, 1)):
        ok, frame = cap.read()
        if not ok:
            sys.exit("camera opened but returned no frame")
    return frame


# ─── Printable tag sheet ─────────────────────────────────────────────────────

def generate_marker_sheet(path, dictionary, dict_name, marker_mm, dpi):
    ppmm = dpi / 25.4
    side = int(round(marker_mm * ppmm))
    quiet = int(round(marker_mm * 0.25 * ppmm))  # ArUco needs a white border to detect
    cell, gap = side + 2 * quiet, int(round(25 * ppmm))
    page_w, page_h = int(round(210 * ppmm)), int(round(297 * ppmm))  # A4 portrait
    page = np.full((page_h, page_w), 255, np.uint8)
    scale, thick = dpi / 150.0, max(1, int(dpi / 150))

    cv2.putText(page, f"ArUco DICT_{dict_name} - {marker_mm:g} mm tags", (int(15 * ppmm), int(20 * ppmm)),
                FONT, scale, 0, thick, cv2.LINE_AA)
    cv2.putText(page, "PRINT AT 100% - no 'fit to page', no scaling", (int(15 * ppmm), int(28 * ppmm)),
                FONT, scale * 0.7, 0, thick, cv2.LINE_AA)

    x0 = (page_w - (2 * cell + gap)) // 2
    y0 = int(round(45 * ppmm))
    for n, mid in enumerate(MARKER_IDS):
        row, col = divmod(n, 2)
        x = x0 + col * (cell + gap) + quiet
        y = y0 + row * (cell + gap) + quiet
        page[y:y + side, x:x + side] = cv2.aruco.generateImageMarker(dictionary, mid, side)
        cv2.rectangle(page, (x - quiet, y - quiet), (x + side + quiet, y + side + quiet), 200, thick)
        cv2.putText(page, f"ID {mid}", (x, y + side + quiet + int(7 * ppmm)),
                    FONT, scale * 0.7, 0, thick, cv2.LINE_AA)

    # Scale bar: if this does not measure 100 mm, the printer scaled the page.
    bar_y = y0 + 2 * (cell + gap) + int(12 * ppmm)
    bar_x, bar_len = int(15 * ppmm), int(round(100 * ppmm))
    cv2.line(page, (bar_x, bar_y), (bar_x + bar_len, bar_y), 0, thick)
    for end in (bar_x, bar_x + bar_len):
        cv2.line(page, (end, bar_y - int(3 * ppmm)), (end, bar_y + int(3 * ppmm)), 0, thick)
    cv2.putText(page, "100 mm - measure this after printing", (bar_x, bar_y + int(11 * ppmm)),
                FONT, scale * 0.7, 0, thick, cv2.LINE_AA)

    cv2.imwrite(str(path), page)
    print(f"wrote {path}  ({marker_mm:g} mm tags, IDs {', '.join(map(str, MARKER_IDS))}, {dpi} dpi A4)")
    print("Print at 100% scale, check the 100 mm bar with a ruler, then stick the tags")
    print("flat on the work surface -- outside the arm's reach, inside the camera's view.")


# ─── Reporting ───────────────────────────────────────────────────────────────

def print_report(metrics, shared, ref, tol):
    print(f"reference: saved {ref['created']}, {len(ref['markers'])} tags")
    print(f"tags seen: {', '.join(map(str, shared))} ({len(shared)}/{len(ref['markers'])})"
          f"   scale: {metrics['mm_per_px']:.4f} mm/px")
    missing = sorted(set(ref["markers"]) - set(shared))
    if missing:
        print(f"WARNING: reference tag(s) {', '.join(map(str, missing))} not visible - "
              "occluded, out of frame, or fallen off.\n"
              "         The remaining tags cover less of the surface, so this check is "
              "weaker than usual.")
    print()
    rows, ok = evaluate(metrics, tol, len(shared))
    print(f"  {'metric':<10}{'measured':<12}{'tolerance':<14}")
    for name, value, limit, unit, passed in rows:
        if passed is None:
            print(f"  {name:<10}{'n/a':<12}{'':<14}----  not measurable with "
                  f"{len(shared)} tags; needs 3")
            continue
        note = hint(name, metrics) if value > 0.25 * limit else ""
        measured, allowed = f"{value:.2f} {unit}", f"<= {limit:.2f} {unit}"
        print(f"  {name:<10}{measured:<12}{allowed:<14}"
              f"{'PASS' if passed else 'FAIL'}  {note}".rstrip())
    print()
    if not ok:
        print("RESULT: FAIL - camera has moved; re-aim it or re-save the reference.")
    elif missing:
        print(f"RESULT: PASS on what could be measured, but only {len(shared)} of "
              f"{len(ref['markers'])} tags were visible - fix that before trusting it.")
    else:
        print("RESULT: PASS - camera matches the reference setup.")
    return ok


# ─── Live HUD ────────────────────────────────────────────────────────────────

def draw_hud(frame, ref, cur, metrics, shared, tol):
    vis = frame.copy()
    for corners in ref["markers"].values():
        cv2.polylines(vis, [corners.astype(np.int32)], True, (255, 170, 0), 2)  # reference
    for mid, corners in cur.items():
        colour = (0, 220, 0) if mid in ref["markers"] else (0, 200, 255)
        cv2.polylines(vis, [corners.astype(np.int32)], True, colour, 2)
        cv2.putText(vis, str(mid), tuple(corners[0].astype(int)), FONT, 1.0, colour, 2, cv2.LINE_AA)

    lines, colour = [], (0, 220, 0)
    if metrics is None:
        lines = [f"only {len(shared)} reference tag(s) visible - need 2"]
        colour = (0, 200, 255)
    else:
        rows, ok = evaluate(metrics, tol, len(shared))
        colour = (0, 220, 0) if ok else (0, 80, 255)
        lines = [f"{n:<9}{v:7.2f} {u:<3} / {t:.2f}   {'n/a' if p is None else 'ok' if p else 'OFF'}"
                 for n, v, t, u, p in rows]
        if len(shared) < len(ref["markers"]):
            colour = (0, 200, 255)
            lines.append(f"only {len(shared)}/{len(ref['markers'])} tags visible")
        lines += [""] + (notes(rows, metrics) or ["in position"])
        # Exaggerate the drift so a sub-millimetre error is still visible.
        src = np.vstack([ref["markers"][i] for i in shared]).mean(axis=0)
        dst = np.vstack([cur[i] for i in shared]).mean(axis=0)
        if np.linalg.norm(dst - src) > 1.0:
            tip = src + (dst - src) * 8.0
            cv2.arrowedLine(vis, tuple(src.astype(int)), tuple(tip.astype(int)), colour, 3, tipLength=0.25)
    lines.append("")
    lines.append("q quit   s save this as the reference")

    panel = vis[0:30 * len(lines) + 20, 0:640].copy()
    cv2.rectangle(vis, (0, 0), (640, 30 * len(lines) + 20), (0, 0, 0), -1)
    cv2.addWeighted(panel, 0.35, vis[0:panel.shape[0], 0:640], 0.65, 0, vis[0:panel.shape[0], 0:640])
    for i, text in enumerate(lines):
        cv2.putText(vis, text, (14, 34 + i * 30), FONT, 0.62, colour, 2, cv2.LINE_AA)

    if vis.shape[1] > 1280:
        vis = cv2.resize(vis, (1280, int(1280 * vis.shape[0] / vis.shape[1])))
    return vis


def run_live(cap, detector, args, tol):
    ref = load_reference(args.reference, args.marker_mm)
    cv2.namedWindow("camera pose", cv2.WINDOW_AUTOSIZE)
    while True:
        ok, frame = cap.read()
        if not ok:
            sys.exit("camera stopped returning frames")
        cur = detect(detector, frame)
        metrics, shared = compare(ref["markers"], cur, args.marker_mm)
        cv2.imshow("camera pose", draw_hud(frame, ref, cur, metrics, shared, tol))
        key = cv2.waitKey(1) & 0xFF
        if key in (ord("q"), 27):
            break
        if key == ord("s"):
            if len(cur) < 2:
                print("not saving: fewer than 2 tags visible")
            else:
                save_reference(args.reference, frame, cur, args)
                ref = load_reference(args.reference, args.marker_mm)
    cv2.destroyAllWindows()


# ─── Entry point ─────────────────────────────────────────────────────────────

def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--camera", type=int, default=0, help="OpenCV camera index (default: 0)")
    p.add_argument("--image", type=Path, help="read a still image instead of the camera")
    p.add_argument("--width", type=int, default=1920, help="capture width (default: 1920)")
    p.add_argument("--height", type=int, default=1080, help="capture height (default: 1080)")
    p.add_argument("--warmup", type=int, default=10, help="frames discarded before capture (default: 10)")
    p.add_argument("--reference", type=Path, default=DEFAULT_REFERENCE, help="reference JSON path")
    p.add_argument("--marker-mm", type=float, default=40.0, help="printed tag edge length in mm")
    p.add_argument("--dict", default="4X4_50", help="ArUco dictionary (default: 4X4_50)")
    p.add_argument("--tolerance", default="{}", help="JSON overriding any of "
                   + json.dumps(DEFAULT_TOLERANCE))
    p.add_argument("--save-reference", action="store_true", help="store this pose as the reference")
    p.add_argument("--live", action="store_true", help="live overlay for aiming the camera")
    p.add_argument("--generate-markers", type=Path, metavar="PNG", help="write a printable tag sheet")
    p.add_argument("--dpi", type=int, default=300, help="tag sheet resolution (default: 300)")
    args = p.parse_args()

    tol = {**DEFAULT_TOLERANCE, **json.loads(args.tolerance)}
    dictionary = make_dictionary(args.dict)

    if args.generate_markers:
        generate_marker_sheet(args.generate_markers, dictionary, args.dict, args.marker_mm, args.dpi)
        return 0

    detector = make_detector(dictionary)

    if args.live:
        if args.image:
            sys.exit("--live needs a camera, not --image")
        cap = open_camera(args.camera, args.width, args.height)
        try:
            run_live(cap, detector, args, tol)
        finally:
            cap.release()
        return 0

    if args.image:
        frame = cv2.imread(str(args.image))
        if frame is None:
            sys.exit(f"could not read image {args.image}")
    else:
        cap = open_camera(args.camera, args.width, args.height)
        try:
            frame = grab(cap, args.warmup)
        finally:
            cap.release()

    markers = detect(detector, frame)
    if len(markers) < 2:
        print(f"detected {len(markers)} tag(s); need at least 2.", file=sys.stderr)
        print("Check the tags are flat, unoccluded, in frame, and not blown out by glare.",
              file=sys.stderr)
        return 2

    if args.save_reference:
        save_reference(args.reference, frame, markers, args)
        return 0

    ref = load_reference(args.reference, args.marker_mm)
    if ref["frame_size"] != [frame.shape[1], frame.shape[0]]:
        print(f"warning: reference captured at {ref['frame_size'][0]}x{ref['frame_size'][1]}, "
              f"now {frame.shape[1]}x{frame.shape[0]} - precision differs.")
    metrics, shared = compare(ref["markers"], markers, args.marker_mm)
    if metrics is None:
        print(f"only {len(shared)} of the reference tags are visible; need 2.", file=sys.stderr)
        return 2
    return 0 if print_report(metrics, shared, ref, tol) else 1


if __name__ == "__main__":
    sys.exit(main())
