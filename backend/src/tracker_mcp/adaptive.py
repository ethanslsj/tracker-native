"""Point-centred, occlusion-tolerant normalized template tracking."""
from __future__ import annotations

import math
from bisect import bisect_left

from .video import FIELDS, _anchors, metadata, open_video, read_frame


def _patch(cv2, gray, center, size):
    return cv2.getRectSubPix(gray, (size, size), tuple(map(float, center))).astype('float32')


def _subpixel(scores, x, y):
    offsets = []
    for before, peak, after in (
        (scores[y, x - 1], scores[y, x], scores[y, x + 1]) if 0 < x < scores.shape[1] - 1 else (0, 0, 0),
        (scores[y - 1, x], scores[y, x], scores[y + 1, x]) if 0 < y < scores.shape[0] - 1 else (0, 0, 0),
    ):
        curvature = float(before) - 2 * float(peak) + float(after)
        offset = .5 * (float(before) - float(after)) / curvature if curvature < -1e-6 else 0.0
        offsets.append(max(-.5, min(.5, offset)))
    return offsets


def _circular_path(np, series):
    """Use angular interpolation only for a resolved, consistent arc."""
    if len(series) < 5:
        return None
    times = np.array([f for f, _ in series])
    xy = np.array([point for _, point in series])
    mean = xy.mean(axis=0)
    delta = xy - mean
    design = np.column_stack((2 * delta, np.ones(len(series))))
    fit, _, rank, _ = np.linalg.lstsq(design, (delta**2).sum(axis=1), rcond=None)
    if rank < 3:
        return None
    center = mean + fit[:2]
    offsets = xy - center
    radii = np.linalg.norm(offsets, axis=1)
    radius = radii.mean()
    if radius < 5 or np.max(np.abs(radii - radius)) > max(2.5, .04 * radius):
        return None
    angles = np.unwrap(np.arctan2(offsets[:, 1], offsets[:, 0]))
    steps = np.diff(angles)
    rates = steps / np.diff(times)
    if (abs(angles[-1] - angles[0]) < np.pi or np.max(np.abs(steps)) > 2.8
            or np.max(np.abs(rates - rates.mean())) > .25 * abs(rates.mean())):
        return None
    return center, radius, angles, times


def _anchor_motion(np, series, frame_no, circle=None):
    """Interpolate only inside a measured anchor interval, never extrapolate."""
    right = bisect_left(series, (frame_no,))
    if right == 0 or right == len(series):
        return None
    if circle is not None:
        center, radius, angles, times = circle
        angle = np.interp(frame_no, times, angles)
        offset = angle - angles[right - 1]
        point = center + radius * np.array([math.cos(angle), math.sin(angle)])
        return point, offset, 3.0, right
    first = max(0, min(len(series) - 4, right - 2))
    selected = series[first:first + 4]
    times = np.array([item[0] - frame_no for item in selected], dtype=float)
    points = np.array([item[1] for item in selected], dtype=float)
    coefficients = np.polynomial.polynomial.polyfit(times, points, len(selected) - 1)
    point = coefficients[0]
    gap = series[right][0] - series[right - 1][0]
    # Wider spacing admits curvature, but never opens an unbounded search.
    uncertainty = max(3.0, min(18.0, gap * .8))
    return point, None, uncertainty, right


def _locate(cv2, np, gray, state, frame_no, size, radius, motion=None, references=()):
    height, width = gray.shape
    elapsed = frame_no - state['frame']
    predicted_point = state['point'] + state['velocity'] * min(elapsed, 6)
    if motion is not None:
        predicted_point = motion[0]
    predicted = predicted_point - state['offset']
    predicted = np.clip(predicted, (0, 0), (width - 1, height - 1))
    misses = state['misses']
    speed = float(np.linalg.norm(state['velocity']))
    reach = min(radius, max(12.0, speed * .8 + 10) * (1 + .15 * min(misses, 4))) if state['observations'] > 1 else radius
    if motion is not None:
        reach = min(radius, motion[2] * 3)
    left, top = max(0, math.floor(predicted[0] - reach)), max(0, math.floor(predicted[1] - reach))
    right, bottom = min(width, math.ceil(predicted[0] + reach + 1)), min(height, math.ceil(predicted[1] + reach + 1))
    half = size // 2
    # Pad only the local search window, including at image boundaries.
    window = gray[max(0, top-half):bottom+half, max(0, left-half):right+half]
    search = cv2.copyMakeBorder(window, max(0, half-top), max(0, bottom+half-height),
                                max(0, half-left), max(0, right+half-width), cv2.BORDER_REPLICATE).astype(np.float32)
    templates = [state['original'], state['template'], *references]
    if motion is not None and motion[1] is not None:
        rotate = cv2.getRotationMatrix2D((half, half), -math.degrees(motion[1]), 1)
        templates.append(cv2.warpAffine(state['original'], rotate, (size, size), borderMode=cv2.BORDER_REFLECT))
    # A mildly blurred reference tolerates defocus and moderate motion blur.
    templates.append(cv2.GaussianBlur(state['original'], (5, 5), 1.1))
    templates.append(cv2.GaussianBlur(state['original'], (9, 1), 1.8))
    templates.append(cv2.GaussianBlur(state['original'], (1, 9), 1.8))
    maps = []
    margin = max(0, (size - max(7, (size // 2) | 1)) // 2)
    for patch in templates:
        full = cv2.matchTemplate(search, patch, cv2.TM_CCOEFF_NORMED)
        if margin and patch[margin:-margin, margin:-margin].std() >= 2:
            inner = patch[margin:-margin, margin:-margin]
            central = cv2.matchTemplate(search[margin:-margin, margin:-margin], inner, cv2.TM_CCOEFF_NORMED)
            full = .4 * full + .6 * central
        maps.append(full)
    scores = np.maximum.reduce(maps)
    scores = np.nan_to_num(scores, nan=-1.0, posinf=-1.0, neginf=-1.0)
    yy, xx = np.indices(scores.shape, dtype=np.float32)
    distances = (xx + left - predicted[0]) ** 2 + (yy + top - predicted[1]) ** 2
    objective = scores.copy()
    if motion is not None:
        objective -= .12 * distances / (motion[2] ** 2)
    elif state['observations'] > 1:
        objective -= .08 * distances / max(8.0, speed * .35 + 4) ** 2
    objective[distances > reach ** 2] = -2
    _, _, _, location = cv2.minMaxLoc(objective)
    x, y = location
    score = float(scores[y, x])
    competitors = objective.copy()
    exclusion = max(4, size // 3)
    competitors[max(0, y - exclusion):y + exclusion + 1, max(0, x - exclusion):x + exclusion + 1] = -1
    runner_up = float(competitors.max())

    if score < (.48 if motion is not None else .58):
        return None, float(score), 'template_similarity_low'
    if motion is None and misses and score < .85:
        return None, float(score), 'reacquisition_unverified'
    if float(objective[y, x]) - runner_up < .035:
        return None, float(score), 'ambiguous_match'
    dx, dy = _subpixel(objective, x, y)
    point = np.array((left + x + dx, top + y + dy), dtype=np.float64) + state['offset']
    if not (0 <= point[0] < width and 0 <= point[1] < height):
        return None, float(score), 'template_similarity_low'
    if motion is None:
        displacement = float(np.linalg.norm(point - state['anchor']))
        age = frame_no - state['anchor_frame']
        if age >= 4 and displacement < 2 and speed < 1 and score < .98:
            return None, score, 'stationary_candidate'
        if age > 8 and score < .68:
            return None, score, 'motion_uncertain'
    return point, float(score), ''


def _check_anchor(cv2, reference, center, previous, search_radius):
    """Check whether an unconstrained visual peak agrees with a manual correction."""
    size = previous.shape[0]
    radius = min(int(search_radius), size + size // 2)
    area = _patch(cv2, reference, center, size + 2 * radius)
    scores = cv2.matchTemplate(area, previous, cv2.TM_CCOEFF_NORMED)
    _, best, _, location = cv2.minMaxLoc(scores)
    distance = math.hypot(location[0] - radius, location[1] - radius)
    return best, distance, best - scores[radius, radius]


def track_adaptive(path, anchors, start_frame, end_frame, frame_step=1, patch_size=31, search_radius=80):
    """Track point centres and retain references while an object is occluded.

    Anchors and rows use the same source-pixel point coordinates and schema as
    :func:`video.track_points`. Missing or ambiguous matches produce null
    coordinates, and every track remains eligible for later reacquisition.
    The diagnostic ``lk_error`` field remains null because this algorithm does
    not calculate Lucas-Kanade residuals.
    """
    if any(type(value) is not int for value in (start_frame, end_frame, frame_step)) or not 0 <= start_frame <= end_frame or end_frame - start_frame > 5000 or not 1 <= frame_step <= 100:
        raise ValueError('Use integer frame indices, a range of up to 5001 frames and frame_step from 1 to 100.')
    if type(patch_size) is not int or not 7 <= patch_size <= 151 or patch_size % 2 != 1:
        raise ValueError('patch_size must be an odd integer from 7 to 151.')
    if not isinstance(search_radius, (int, float)) or isinstance(search_radius, bool) or not math.isfinite(search_radius) or not 1 <= search_radius <= 2000:
        raise ValueError('search_radius must be finite and between 1 and 2000 pixels.')
    anchor_frames, names = _anchors(anchors, start_frame, end_frame)
    import numpy as np
    series = {name: [(number, values[name]) for number, values in sorted(anchor_frames.items()) if name in values] for name in names}
    circles = {name: _circular_path(np, marks) for name, marks in series.items()}
    rows, states = [], {}
    decode_failed_at = None
    with open_video(path) as (cv2, video):
        info = metadata(cv2, video)
        if info['frame_count'] and end_frame >= info['frame_count']:
            raise ValueError(f"end_frame must be below {info['frame_count']}.")
        anchor_patches = {}
        checks = {name: [] for name in names}
        # Consecutive manual marks never need look-ahead templates.
        needed = {(name, right[0]) for name, marks in series.items()
                  for left, right in zip(marks, marks[1:]) if right[0] > left[0] + 1}
        for number, corrections in sorted(anchor_frames.items()):
            if not any((name, number) in needed for name in corrections):
                continue
            try:
                reference = cv2.cvtColor(read_frame(cv2, video, number), cv2.COLOR_BGR2GRAY)
            except ValueError:
                continue
            height, width = reference.shape
            size = min(patch_size, width - (width + 1) % 2, height - (height + 1) % 2)
            half = size // 2
            for name, point in corrections.items():
                center = np.clip(point, (half, half), (width - half - 1, height - half - 1))
                if (name, number) in needed and len(anchor_patches) * size * size * 4 < 64 * 1024**2:
                    patch = _patch(cv2, reference, center, size)
                    if patch.std() >= 2:
                        anchor_patches[name, number] = patch
                        if circles[name] is None and len(series[name]) >= 8:
                            index = bisect_left(series[name], (number,))
                            previous = anchor_patches.get((name, series[name][index - 1][0]))
                            if previous is not None:
                                checks[name].append(_check_anchor(cv2, reference, center, previous, search_radius))
        # Repeated strong off-centre peaks indicate that the local template
        # follows a different feature from the user's marked point.
        unreliable = set()
        for name, results in checks.items():
            if len(results) >= 6:
                best, distance, improvement = np.median(results, axis=0)
                if best > .8 and distance > patch_size / 2 and improvement > .3:
                    unreliable.add(name)
        for frame_no in range(start_frame, end_frame + 1):
            try:
                frame = read_frame(cv2, video, frame_no)
            except ValueError:
                if frame_no == start_frame:
                    raise
                decode_failed_at = frame_no
                break
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            height, width = gray.shape
            corrections = anchor_frames.get(frame_no, {})
            for name in sorted(names):
                score = None
                if name in corrections:
                    x, y = corrections[name]
                    if not (0 <= x < width and 0 <= y < height):
                        raise ValueError(f"Anchor for {name!r} on frame {frame_no} is outside {width}×{height}.")
                    point = np.array((x, y), dtype=np.float64)
                    size = min(patch_size, width - (width + 1) % 2, height - (height + 1) % 2)
                    half = size // 2
                    center = np.clip(point, (half, half), (width - half - 1, height - half - 1))
                    patch = _patch(cv2, gray, center, size)
                    # Keep the clicked point's offset when an edge clips its neighbourhood.
                    states[name] = dict(
                        point=point, anchor=point, anchor_frame=frame_no, offset=point - center,
                        size=size, velocity=np.zeros(2), frame=frame_no, original=patch,
                        template=patch.copy(), misses=0, observations=1,
                    )
                    status, reason = 'anchor', 'manual_anchor'
                else:
                    state = states[name]
                    motion = _anchor_motion(np, series[name], frame_no, circles[name])
                    references = []
                    if motion is not None:
                        future_frame = series[name][motion[3]][0]
                        future_patch = anchor_patches.get((name, future_frame))
                        if future_patch is not None and np.linalg.norm(state['offset']) < .01:
                            references.append(future_patch)
                    if motion is not None and name in unreliable:
                        point, score, reason = None, None, 'motion_conflict'
                    elif motion is None and state['misses'] > 12:
                        point, score, reason = None, None, 'motion_uncertain'
                    elif float(state['original'].std()) < 2.0:
                        point, score, reason = None, None, 'template_texture_low'
                    else:
                        point, score, reason = _locate(cv2, np, gray, state, frame_no, state['size'], search_radius, motion, references)
                    if point is None:
                        state['misses'] += 1
                        status = 'review' if reason in ('ambiguous_match', 'stationary_candidate', 'motion_conflict') else 'lost'
                    else:
                        elapsed = frame_no - state['frame']
                        measured = (point - state['point']) / elapsed
                        state['velocity'] = measured if state['observations'] == 1 else .75 * measured + .25 * state['velocity']
                        recovered = state['misses'] > 0
                        state.update(point=point, frame=frame_no, misses=0, observations=state['observations'] + 1)
                        # Freeze appearance during uncertainty and recovery to avoid drift.
                        if score >= .8 and not recovered:
                            patch = _patch(cv2, gray, point - state['offset'], state['size'])
                            state['template'] = cv2.addWeighted(state['template'], .95, patch, .05, 0)
                        status, reason = 'tracked', 'reacquired' if recovered else ''
                if status != 'tracked' or reason == 'reacquired' or (frame_no - start_frame) % frame_step == 0 or frame_no == end_frame:
                    x, y = (map(float, point) if point is not None else (None, None))
                    t = frame_no / info['fps'] if info['fps'] else None
                    rows.append(dict(zip(FIELDS, (name, frame_no, t, x, y, status, None, None, reason))))
    return {
        **info, 'rows': rows, 'decode_failed_at_frame': decode_failed_at,
        'quality_reason_legend': {
            'manual_anchor': 'user supplied correction',
            'template_similarity_low': 'normalized appearance match too weak; searching continues',
            'ambiguous_match': 'similar candidates prevent a unique match; searching continues',
            'template_texture_low': 'anchor neighbourhood has insufficient intensity variation',
            'reacquisition_unverified': 'recovery appearance is insufficiently certain without a future anchor',
            'stationary_candidate': 'possible lock on stationary background; confirm with another anchor',
            'motion_conflict': 'appearance moves independently of the anchors; decrease anchor spacing',
            'motion_uncertain': 'extended loss makes the motion prediction unreliable; supply a correction anchor',
            'reacquired': 'appearance recovered after missing or ambiguous observations',
        },
        'time_basis': 'frame index / nominal FPS; variable-frame-rate videos need calibrated timestamps',
        'coordinates': 'original video pixels; x right, y down',
    }
