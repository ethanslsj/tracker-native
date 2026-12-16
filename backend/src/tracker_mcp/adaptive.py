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
    speed = float(np.linalg.norm(state['velocity']))
    # Curved or reversing motion must not send a lost track far along a tangent.
    horizon = max(2.0, 6 / (1 + 8 * state['acceleration'] / max(1, speed)))
    predicted_point = state['point'] + state['velocity'] * min(elapsed, horizon)
    if motion is not None:
        predicted_point = motion[0]
    predicted = predicted_point - state['offset']
    predicted = np.clip(predicted, (0, 0), (width - 1, height - 1))
    misses = state['misses']
    reach = min(radius, max(18.0, speed * .8 + 10) * (1 + .3 * min(misses, 6))) if state['observations'] > 1 else radius
    if motion is not None:
        reach = min(radius, motion[2] * 3)
    left, top = max(0, math.floor(predicted[0] - reach)), max(0, math.floor(predicted[1] - reach))
    right, bottom = min(width, math.ceil(predicted[0] + reach + 1)), min(height, math.ceil(predicted[1] + reach + 1))
    half = size // 2
    # Pad only the local search window, including at image boundaries.
    window = gray[max(0, top-half):bottom+half, max(0, left-half):right+half]
    search = cv2.copyMakeBorder(window, max(0, half-top), max(0, bottom+half-height),
                                max(0, half-left), max(0, right+half-width), cv2.BORDER_REPLICATE).astype(np.float32)
    templates = [state['original'], *references]
    if motion is None and np.linalg.norm(state['offset']) < .01:
        # Preserve the clicked material point while its neighbourhood rotates.
        # The original reference remains available after appearance adaptation.
        if 'rotations' not in state:
            rotations = []
            for angle in range(10, 360, 10):
                rotate = cv2.getRotationMatrix2D((half, half), angle, 1)
                rotations.append(cv2.warpAffine(state['original'], rotate, (size, size), borderMode=cv2.BORDER_REFLECT))
            state['rotations'] = rotations
        templates.extend(state['rotations'])
    fixed_count = len(templates)
    templates.append(state['template'])
    if motion is None and np.linalg.norm(state['offset']) < .01:
        for angle in (-30, -20, -10, -5, 5, 10, 20, 30):
            rotate = cv2.getRotationMatrix2D((half, half), angle, 1)
            templates.append(cv2.warpAffine(state['template'], rotate, (size, size), borderMode=cv2.BORDER_REFLECT))
    if motion is not None and motion[1] is not None:
        rotate = cv2.getRotationMatrix2D((half, half), -math.degrees(motion[1]), 1)
        templates.append(cv2.warpAffine(state['original'], rotate, (size, size), borderMode=cv2.BORDER_REFLECT))
    # A mildly blurred reference tolerates defocus and moderate motion blur.
    templates.append(cv2.GaussianBlur(state['original'], (5, 5), 1.1))
    templates.append(cv2.GaussianBlur(state['original'], (9, 1), 1.8))
    templates.append(cv2.GaussianBlur(state['original'], (1, 9), 1.8))
    scores = fixed_scores = None
    margin = max(0, (size - max(7, (size // 2) | 1)) // 2)
    for index, patch in enumerate(templates):
        full = cv2.matchTemplate(search, patch, cv2.TM_CCOEFF_NORMED)
        if margin and patch[margin:-margin, margin:-margin].std() >= 2:
            inner = patch[margin:-margin, margin:-margin]
            central = cv2.matchTemplate(search[margin:-margin, margin:-margin], inner, cv2.TM_CCOEFF_NORMED)
            full = .4 * full + .6 * central
        if scores is None:
            scores = full
        else:
            np.maximum(scores, full, out=scores)
        if index == fixed_count - 1:
            fixed_scores = scores.copy()
    scores = np.nan_to_num(scores, nan=-1.0, posinf=-1.0, neginf=-1.0)
    yy, xx = np.indices(scores.shape, dtype=np.float32)
    distances = (xx + left - predicted[0]) ** 2 + (yy + top - predicted[1]) ** 2
    objective = scores.copy()
    if motion is not None:
        objective -= .12 * distances / (motion[2] ** 2)
    elif state['observations'] > 1:
        objective -= .04 * distances / max(8.0, speed * .35 + 4) ** 2
    objective[distances > reach ** 2] = -2
    _, _, _, location = cv2.minMaxLoc(objective)
    x, y = location
    fixed_objective = fixed_scores - (scores - objective)
    _, _, _, fixed_location = cv2.minMaxLoc(fixed_objective)
    fixed_x, fixed_y = fixed_location
    separation = math.hypot(fixed_x - x, fixed_y - y)
    if motion is None and fixed_scores[fixed_y, fixed_x] >= .72 and separation <= max(3, size * .2):
        x, y = fixed_location
    elif motion is None and fixed_scores[fixed_y, fixed_x] >= .72 and separation > size * .35:
        return None, float(scores[y, x]), 'appearance_drift'
    score = float(scores[y, x])
    competitors = objective.copy()
    exclusion = max(4, size // 3)
    competitors[max(0, y - exclusion):y + exclusion + 1, max(0, x - exclusion):x + exclusion + 1] = -1
    runner_up = float(competitors.max())

    if score < (.48 if motion is not None else .58):
        return None, float(score), 'template_similarity_low'
    if motion is None and frame_no - state['anchor_frame'] > 12 and fixed_scores[y, x] < .68:
        return None, score, 'appearance_drift'
    if motion is None and misses and score < .85:
        return None, float(score), 'reacquisition_unverified'
    if motion is None and misses >= 6 and fixed_scores[y, x] < .9:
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


def _color_regions(cv2, np, frame, center, reach, color=None):
    """Segment a compact marker in Lab chroma, independent of luminance."""
    x, y = np.rint(center).astype(int)
    left, top = max(0, x - reach), max(0, y - reach)
    region = frame[top:y + reach + 1, left:x + reach + 1]
    chroma = cv2.cvtColor(region, cv2.COLOR_BGR2LAB)[:, :, 1:].astype(np.float32)
    if color is None:
        u, v = x - left, y - top
        sample = chroma[max(0, v-2):v+3, max(0, u-2):u+3]
        tone = np.median(sample, axis=(0, 1))
        contrast = np.linalg.norm(tone - np.median(chroma, axis=(0, 1)))
        if contrast < 18:
            return None, []
        color = tone, contrast * .57
    tone, tolerance = color
    mask = (np.linalg.norm(chroma - tone, axis=2) < tolerance).astype(np.uint8)
    closed = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    _, labels, stats, centers = cv2.connectedComponentsWithStats(closed)
    regions = []
    for label, (u, v, w, h, area) in enumerate(stats[1:], 1):
        if area < 30 or min(w, h) < 4 or u == 0 or v == 0 or u+w == mask.shape[1] or v+h == mask.shape[0]:
            continue
        coords = np.column_stack(np.nonzero(labels[v:v+h, u:u+w] == label))[:, ::-1]
        axes, vectors = np.linalg.eigh(np.cov(coords.T))
        regions.append((centers[label] + (left, top), area, vectors[:, 1], axes[1] / max(1, axes[0])))
    return color, regions


def _marker_reference(cv2, np, frame, point, size):
    color, regions = _color_regions(cv2, np, frame, point, max(36, size))
    for center, area, axis, ratio in regions:
        delta = point - center
        if area < .8 * size * size and np.linalg.norm(delta) < .66 * math.sqrt(area):
            return color, area, axis, ratio, delta
    return None


def _follow_marker(cv2, np, frame, state, radius):
    color, area, axis, ratio, delta = state['marker']
    elapsed = state['misses'] + 1
    predicted = state['point'] + state['velocity'] * elapsed
    predicted = np.clip(predicted, (0, 0), (frame.shape[1] - 1, frame.shape[0] - 1))
    speed = np.linalg.norm(state['velocity'])
    reach = min(radius, 250 if state['observations'] == 1 else elapsed * max(14, speed * 1.2))
    _, regions = _color_regions(cv2, np, frame, predicted, int(reach + 2 * math.sqrt(area)), color)
    candidates = []
    for center, pixels, direction, aspect in regions:
        if not .38 < pixels / area < 1.8 or not .18 < aspect / ratio < 6:
            continue
        offset = delta
        if ratio > 2 and aspect > 1.6:
            if direction @ state.get('last_axis', axis) < 0:
                direction = -direction
            cosine = direction @ axis
            sine = axis[0] * direction[1] - axis[1] * direction[0]
            offset = np.array([[cosine, -sine], [sine, cosine]]) @ delta
        point = center + offset
        distance = np.linalg.norm(point - predicted)
        if distance <= reach and np.all(point >= 0) and np.all(point < frame.shape[1::-1]):
            candidates.append((point, direction))
    if not candidates:
        return None
    if len(candidates) > 1:
        if state['observations'] == 1:
            return None
        candidates.sort(key=lambda item: np.linalg.norm(item[0] - predicted))
        if np.linalg.norm(candidates[1][0] - predicted) - np.linalg.norm(candidates[0][0] - predicted) < 5:
            return None
    point, state['last_axis'] = candidates[0]
    return point


def _verify_local_motion(cv2, np, previous, gray, old_point, point, size):
    """Check nearby feature correspondences in both directions."""
    x, y = np.rint(old_point).astype(int)
    reach = max(10, size // 2)
    left, top = max(0, x - reach), max(0, y - reach)
    region = previous[top:y + reach + 1, left:x + reach + 1]
    mask = np.zeros(region.shape, dtype=np.uint8)
    cv2.circle(mask, (x - left, y - top), reach, 255, -1)
    features = cv2.goodFeaturesToTrack(region, 40, .01, 3, mask=mask)
    if features is None or len(features) < 5:
        return None, None
    features += np.array([left, top], dtype=np.float32)
    initial = features + np.asarray(point - old_point, np.float32).reshape(1, 1, 2)
    settings = dict(winSize=(15, 15), maxLevel=2, criteria=(3, 25, .01))
    forward, status, _ = cv2.calcOpticalFlowPyrLK(previous, gray, features, initial, flags=cv2.OPTFLOW_USE_INITIAL_FLOW, **settings)
    if forward is None:
        return None, None
    back, backward_status, _ = cv2.calcOpticalFlowPyrLK(gray, previous, forward, None, **settings)
    if back is None:
        return None, None
    errors = np.linalg.norm(back[:, 0] - features[:, 0], axis=1)
    good = status[:, 0].astype(bool) & backward_status[:, 0].astype(bool) & (errors < 1)
    if good.sum() < 5:
        return None, None
    transform, inliers = cv2.estimateAffinePartial2D(features[good, 0], forward[good, 0], method=cv2.RANSAC, ransacReprojThreshold=1.2)
    if transform is None or inliers.sum() < 5:
        return None, None
    predicted = transform @ np.r_[old_point, 1]
    scale = math.hypot(transform[0, 0], transform[0, 1])
    if not .85 <= scale <= 1.18:
        return None, float(np.median(errors[good]))
    if np.linalg.norm(predicted - point) > max(3, size * .15):
        return None, -1.0
    return predicted, float(np.median(errors[good]))


def _reverse_error(cv2, np, previous, gray, old_point, point, size):
    """A match must locate the last accepted neighbourhood backwards too."""
    half = size // 2
    patch = _patch(cv2, gray, point, size)
    reach = max(6, min(12, size // 3))
    area = _patch(cv2, previous, old_point, size + 2 * reach)
    scores = []
    for angle in (-30, -20, -10, -5, 0, 5, 10, 20, 30):
        rotate = cv2.getRotationMatrix2D((half, half), angle, 1)
        rotated = cv2.warpAffine(patch, rotate, (size, size), borderMode=cv2.BORDER_REFLECT)
        scores.append(cv2.matchTemplate(area, rotated, cv2.TM_CCOEFF_NORMED))
    combined = np.maximum.reduce(scores)
    _, score, _, location = cv2.minMaxLoc(combined)
    return math.hypot(location[0] - reach, location[1] - reach)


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
    previous_gray = None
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
                fb_error = None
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
                        size=size, velocity=np.zeros(2), acceleration=0.0, frame=frame_no, original=patch, reference=gray,
                        template=patch.copy(), misses=0, observations=1,
                        marker=_marker_reference(cv2, np, frame, point, size) if len(series[name]) == 1 else None,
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
                    marker_point = None
                    if state['marker'] is not None and state['misses'] <= 2:
                        marker_point = _follow_marker(cv2, np, frame, state, search_radius)
                    if marker_point is not None:
                        point, score, reason = marker_point, 0.0, ''
                    elif motion is not None and name in unreliable:
                        point, score, reason = None, None, 'motion_conflict'
                    elif float(state['original'].std()) < 2.0:
                        point, score, reason = None, None, 'template_texture_low'
                    else:
                        point, score, reason = _locate(cv2, np, gray, state, frame_no, state['size'], search_radius, motion, references)
                        if point is not None and state['marker'] is not None:
                            # Don't switch to an equally bright background after losing the colored marker.
                            tone, tolerance = state['marker'][0]
                            patch = cv2.getRectSubPix(frame, (7, 7), tuple(map(float, point)))
                            chroma = cv2.cvtColor(patch, cv2.COLOR_BGR2LAB)[:, :, 1:]
                            if np.count_nonzero(np.linalg.norm(chroma - tone, axis=2) < tolerance) < 5:
                                point, reason = None, 'appearance_drift'
                        if motion is None and point is not None and previous_gray is not None and state['frame'] == frame_no - 1:
                            geometric, fb_error = _verify_local_motion(cv2, np, previous_gray, gray, state['point'], point, state['size'])
                            if geometric is not None:
                                point = geometric
                            elif fb_error == -1.0:
                                fb_error = None
                                point, reason = None, 'forward_backward_error_high'
                        if point is not None and motion is None:
                            fb_error = _reverse_error(cv2, np, state['reference'], gray, state['point'], point, state['size'])
                            if fb_error > max(3, state['size'] * .12):
                                point, reason = None, 'forward_backward_error_high'
                    if point is None:
                        state['misses'] += 1
                        status = 'review' if reason in ('ambiguous_match', 'stationary_candidate', 'motion_conflict', 'forward_backward_error_high', 'appearance_drift') else 'lost'
                    else:
                        elapsed = frame_no - state['frame']
                        measured = (point - state['point']) / elapsed
                        if state['observations'] > 1:
                            acceleration = float(np.linalg.norm(measured - state['velocity']))
                            state['acceleration'] = .5 * acceleration + .5 * state['acceleration']
                        state['velocity'] = measured if state['observations'] == 1 else .75 * measured + .25 * state['velocity']
                        recovered = state['misses'] > 0
                        state.update(point=point, frame=frame_no, misses=0, observations=state['observations'] + 1, reference=gray)
                        # Averaging patches at different angles smears a rotating target.
                        # Retain the last verified appearance alongside the fixed reference.
                        if score >= .65 and not recovered:
                            patch = _patch(cv2, gray, point - state['offset'], state['size'])
                            state['template'] = patch
                        status, reason = 'tracked', 'reacquired' if recovered else ''
                if status != 'tracked' or reason == 'reacquired' or (frame_no - start_frame) % frame_step == 0 or frame_no == end_frame:
                    x, y = (map(float, point) if point is not None else (None, None))
                    t = frame_no / info['fps'] if info['fps'] else None
                    rows.append(dict(zip(FIELDS, (name, frame_no, t, x, y, status, fb_error, None, reason))))
            previous_gray = gray
    return {
        **info, 'rows': rows, 'decode_failed_at_frame': decode_failed_at,
        'quality_reason_legend': {
            'manual_anchor': 'user supplied correction',
            'appearance_drift': 'adaptive appearance disagrees with the fixed anchor reference',
            'forward_backward_error_high': 'candidate does not return to the previous accepted point in reverse matching',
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
