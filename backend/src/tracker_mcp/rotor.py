"""Track a point on a dark two-ended rotor with a translating circular hub."""
from __future__ import annotations

import math
import numpy as np
import cv2

from .video import _anchors, open_video, metadata, read_frame, FIELDS


def _hub(image, seed, radius=None):
    # A distance transform is insensitive to thin connecting rods and reflections.
    x, y = np.rint(seed).astype(int)
    span = round(radius * 2.2) if radius else 135
    left, top = max(0, x - span), max(0, y - span)
    area = image[top:y + span, left:x + span]
    low, high = np.percentile(area[::2, ::2], [6, 64])
    if high - low < 22:
        low = np.percentile(area, 1)
        if high - low < 22:
            return None
    threshold = low + (high - low) * .38
    mask = (area < threshold).astype('uint8')
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), 'uint8'))
    distance = cv2.distanceTransform(mask, cv2.DIST_L2, 5)
    _, size, _, peak = cv2.minMaxLoc(distance)
    if size < 6 or (radius and not .65 * radius < size < 1.4 * radius):
        return None
    return np.array(peak, dtype=float) + (left, top), size


def _axis(image, hub, size, last=None):
    span = round(size * 5.8)
    x, y = np.rint(hub).astype(int)
    left, top = max(0, x - span), max(0, y - span)
    area = image[top:y + span, left:x + span]
    low, high = np.percentile(area[::3, ::3], [4, 62])
    if high - low < 20:
        low = np.percentile(area, 1)
        if high - low < 20:
            return None
    v, u = np.nonzero(area < low + .46 * (high - low))
    coords = np.column_stack((u, v)) + (left, top) - hub
    radii = np.hypot(*coords.T)
    points = coords[(radii > size * 1.55) & (radii < size * 5.5)]
    if len(points) < size * 6:
        return None
    # Both arms must support the axis. One dark edge in the background is insufficient.
    angles = np.rint(np.degrees(np.arctan2(points[:, 1], points[:, 0]))).astype(int) % 360
    density = np.bincount(angles, minlength=360)
    votes = np.convolve(np.pad(density, 12, mode='wrap'), np.ones(25), mode='valid')
    theta = math.radians(np.sqrt(votes[:180] * votes[180:]).argmax())
    direction = np.array([math.cos(theta), math.sin(theta)])
    offset = 0
    for tolerance in (.8, .45, .31):
        normal = np.array([-direction[1], direction[0]])
        group = points[np.abs(points @ normal - offset) < size * tolerance]
        if len(group) < size * 5:
            return None
        vx, vy, x0, y0 = cv2.fitLine(group.astype('float32'), cv2.DIST_L2, 0, .01, .01).ravel()
        direction = np.array([vx, vy], dtype=float)
        normal = np.array([-vy, vx])
        offset = np.dot([x0, y0], normal)
    along = group @ direction
    if min(np.sum(along < 0), np.sum(along > 0)) < max(size * 2, len(group) * .22):
        return None
    lo, hi = np.percentile(along, [1, 99])
    length = (hi - lo) / 2
    center = hub + direction * ((hi + lo) / 2) + normal * offset
    if length < 2.2 * size or np.linalg.norm(center - hub) > size * .85:
        return None
    if last is not None:
        if abs(direction @ last) < .76:
            return None
        if direction @ last < 0:
            direction *= -1
    return center, direction, length


def _basis(direction):
    x, y = direction
    return np.array([[x, -y], [y, x]])


def track_rotor(path, anchors, start_frame, end_frame, frame_step=1, hub=None):
    """Follow one or more points rigidly attached to a two-ended rod.

    The image must show a dark, approximately circular hub with two darker
    arms of similar length against a lighter background. The two ends are
    indistinguishable after a gap, so wait for an explicit reinitialization.
    """
    if (any(type(v) is not int for v in (start_frame, end_frame, frame_step))
            or not 0 <= start_frame <= end_frame <= start_frame + 19999 or not 1 <= frame_step <= 100):
        raise ValueError('Use 1–20000 frames and a step from 1 to 100.')
    marks, names = _anchors(anchors, start_frame, end_frame)
    first = marks[start_frame]
    seed = np.asarray(hub if hub is not None else list(first.values())[0], dtype=float)
    radius = previous = None
    offsets = {}
    rows = []
    failed_at = None
    with open_video(path) as (decoder, video):
        info = metadata(decoder, video)
        bounds = np.array([info['width_px'], info['height_px']])
        if info['frame_count'] and end_frame >= info['frame_count']:
            raise ValueError('The requested range exceeds the video frame count.')
        if seed.shape != (2,) or not np.all((seed >= 0) & (seed < bounds)):
            raise ValueError('Provide a hub [x, y] inside the image.')
        for corrections in marks.values():
            if any(not np.all((np.asarray(point) >= 0) & (point < bounds)) for point in corrections.values()):
                raise ValueError('Every anchor must be inside the image.')
        for frame in range(start_frame, end_frame + 1):
            try:
                image = read_frame(decoder, video, frame)
            except ValueError:
                if frame == start_frame:
                    raise
                failed_at = frame
                break
            corrections = marks.get(frame, {})
            if previous is None and frame > start_frame and corrections:
                seed = next(iter(corrections.values()))
                radius = None
            axis = None
            if previous is not None or corrections:
                gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
                detected = _hub(gray, seed, radius)
                if detected is not None:
                    center, size = detected
                    radius = radius or size
                    axis = _axis(gray, center, radius, previous[1] if previous else None)
                    if previous and axis and (np.linalg.norm(previous[0] - axis[0]) > radius * .8
                                              or abs(axis[2] / previous[2] - 1) > .12):
                        axis = None
                    if axis is not None:
                        seed = center
            if axis is None:
                offsets.clear()
            else:
                origin, direction, length = axis
                transform = _basis(direction) * length
                for name, position in corrections.items():
                    offsets[name] = np.linalg.solve(transform, position - origin)
            previous = axis
            for name in sorted(names):
                x = y = None
                if name in corrections:
                    x, y = corrections[name]
                    status, reason = 'anchor', 'manual_anchor'
                elif name not in offsets:
                    status, reason = 'lost', 'rotor_unresolved'
                else:
                    position = origin + transform @ offsets[name]
                    if np.all((position >= 0) & (position < bounds)):
                        x, y = map(float, position)
                        status, reason = 'tracked', ''
                    else:
                        status, reason = 'lost', 'outside_image'
                if status != 'tracked' or (frame - start_frame) % frame_step == 0 or frame == end_frame:
                    time = frame / info['fps'] if info['fps'] else None
                    rows.append(dict(zip(FIELDS, (name, frame, time, x, y, status, None, None, reason))))
    return {**info, 'rows': rows, 'decode_failed_at_frame': failed_at,
            'quality_reason_legend': {'manual_anchor': 'source point supplied by the user',
                                      'rotor_unresolved': 'check both arms and hub, then supply a correction',
                                      'outside_image': 'projected point is outside the image'},
            'time_basis': 'frame index / nominal FPS',
            'coordinates': 'original video pixels; x right, y down',
            'method': 'two-arm similarity transform'}
