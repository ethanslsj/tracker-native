"""Lens correction and fixed-plane rectification in source video pixels."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from .calibration import validate_calibration


def _numbers(value, label):
    try:
        items = np.asarray(value, dtype=object)
        if any(isinstance(item, (bool, np.bool_)) for item in items.flat):
            raise ValueError
        result = items.astype(float)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{label} requires finite numbers.") from exc
    if not np.isfinite(result).all():
        raise ValueError(f"{label} requires finite numbers.")
    return result


def _size(data):
    if not isinstance(data, dict):
        raise ValueError("Expected an object with optional width_px and height_px.")
    if 'width_px' not in data and 'height_px' not in data:
        return None
    size = data.get('width_px'), data.get('height_px')
    if any(type(n) is not int or n <= 0 for n in size):
        raise ValueError("Image width_px and height_px must be positive integers.")
    return size


def _undistort(points, camera):
    import cv2

    matrix = _numbers(camera.get('matrix'), 'Camera matrix')
    distortion = _numbers(camera.get('distortion'), 'Camera distortion')
    if (matrix.shape != (3, 3) or matrix[0, 0] <= 0 or matrix[1, 1] <= 0
            or matrix[0, 1] != 0 or matrix[1, 0] != 0 or not np.array_equal(matrix[2], [0, 0, 1])):
        raise ValueError("Camera matrix must be [[fx,0,cx],[0,fy,cy],[0,0,1]] with positive focal lengths.")
    if distortion.ndim != 1 or distortion.size not in (4, 5, 8, 12, 14):
        raise ValueError("Provide 4, 5, 8, 12 or 14 OpenCV distortion coefficients.")

    # OpenCV 4 and 5 expose the explicit iteration criteria under different names.
    criteria = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_MAX_ITER, 60, 1e-9)
    if hasattr(cv2, 'undistortPointsIter'):
        rays = cv2.undistortPointsIter(points, matrix, distortion, None, None, criteria)
    else:
        rays = cv2.undistortPoints(points, matrix, distortion, criteria=criteria)
    rays = rays.reshape(-1, 2)
    # OpenCV can silently return the initial estimate for a non-invertible model.
    xyz = np.column_stack((rays, np.ones(len(rays))))
    reprojection, _ = cv2.projectPoints(xyz, np.zeros(3), np.zeros(3), matrix, distortion)
    residual = np.linalg.norm(reprojection.reshape(-1, 2) - points, axis=1)
    if not np.isfinite(residual).all() or residual.max() > 0.01:
        raise ValueError("Lens correction failed to converge. Check the camera model and image size.")
    return rays * [matrix[0, 0], matrix[1, 1]] + matrix[:2, 2]


def _area(corners):
    edges = np.roll(corners, -1, axis=0) - corners
    following = np.roll(edges, -1, axis=0)
    turns = edges[:, 0] * following[:, 1] - edges[:, 1] * following[:, 0]
    lengths = np.linalg.norm(edges, axis=1)
    if (not np.isfinite(turns).all() or lengths.min() < 1
            or np.any(turns <= 1e-7 * lengths.max() ** 2)):
        raise ValueError("Use four distinct corners of a convex rectangle in top-left, top-right, "
                         "bottom-right, bottom-left order. Avoid nearly collinear points.")
    return float((turns[0] + turns[2]) / 2)


def _unit_square(points):
    # Solve in centered coordinates to retain subpixel precision far from the image origin.
    center = points[:4].mean(axis=0)
    local = (points - center) / np.ptp(points[:4], axis=0).max()
    target = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=float)
    equations = np.zeros((8, 8))
    equations[::2, :3] = equations[1::2, 3:6] = np.column_stack((local[:4], np.ones(4)))
    equations[:, 6:] = -np.repeat(local[:4], 2, axis=0) * target.reshape(-1, 1)
    try:
        coefficients = np.linalg.solve(equations, target.ravel())
    except np.linalg.LinAlgError as exc:
        raise ValueError("The four corners do not determine a stable perspective transform.") from exc
    denominator = local @ coefficients[6:] + 1
    if np.any(denominator <= 1e-9):
        raise ValueError("A point lies on or beyond the plane's vanishing line.")
    affine = coefficients[:6].reshape(2, 3)
    return (local @ affine[:, :2].T + affine[:, 2]) / denominator[:, None]


def rectify_rows(rows: list[dict], geometry: dict, info: dict) -> tuple[list[dict], dict]:
    """Map a stationary rectangle to metric axes, with +y up and origin at bottom left.

    Rectified pixels preserve the reference quadrilateral's total source pixel area.
    An uncertainty in these pixels approximates a spatially varying source scale.
    """
    if not isinstance(geometry, dict) or not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ValueError("Provide a geometry object and an array of trajectory rows.")
    dimensions = _numbers([geometry.get('width'), geometry.get('height')], 'Rectangle width and height')
    if dimensions.shape != (2,) or np.any(dimensions <= 0):
        raise ValueError("Rectangle width and height must be positive.")
    corners = _numbers(geometry.get('corners'), 'Rectangle corners')
    if corners.shape != (4, 2):
        raise ValueError("Provide four [x, y] corners in source pixels.")
    camera = geometry.get('camera')
    size = _size(info)
    if camera is not None:
        camera_size = _size(camera)
        if size and camera_size and size != camera_size:
            raise ValueError("Camera calibration resolution must match the video resolution.")
        size = size or camera_size
    copied = [row.copy() for row in rows]
    indices, samples = [], []
    for index, row in enumerate(copied):
        x, y = row.get('x_px'), row.get('y_px')
        if x in (None, '', 'null') or y in (None, '', 'null'):
            continue
        indices.append(index)
        samples.append((x, y))
    pixels = _numbers(samples, 'Trajectory pixels')
    if pixels.shape != (len(indices), 2) and indices:
        raise ValueError("Each trajectory point must contain two numeric coordinates.")
    points = np.vstack((corners, pixels.reshape(-1, 2)))
    if np.any(points < 0) or (size and np.any(points >= size)):
        raise ValueError("Corners and trajectory points must be within the source image.")
    area = _area(corners)
    if camera is not None:
        points = _undistort(points, camera)
        _area(points[:4])
    width, height = map(float, dimensions)
    scale = math.sqrt(area) / math.sqrt(width) / math.sqrt(height)
    rectified_size = dimensions * scale
    rectified = _unit_square(points)[4:] * rectified_size
    if not np.isfinite(rectified).all() or not np.isfinite(rectified_size).all() or np.any(rectified_size <= 0):
        raise ValueError("The rectified dimensions or coordinates exceed the supported numeric range.")
    calibration = validate_calibration({'unit': geometry.get('unit'), 'keyframes': [{
        'frame': 0, 'xorigin_px': 0, 'yorigin_px': float(rectified_size[1]),
        'angle_deg': 0, 'pixels_per_unit': scale,
    }]})
    for index, (x, y) in zip(indices, rectified):
        copied[index].update(x_px=float(x), y_px=float(y))
    return copied, calibration


def _check_view_angles(grid, detections, size):
    """Check Zhang's orthogonality and equal-axis-length constraints before fitting."""
    import cv2

    # With zero skew, the symmetric image of the absolute conic has five
    # coefficients up to scale. At least four independent constraints are needed.
    def products(a, b):
        x, y, z = a
        u, v, w = b
        return np.array([x * u, y * v, x * w + z * u, y * w + z * v, z * w])

    constraints = []
    for corners in detections:
        normalized = (corners.reshape(-1, 2) - np.array(size) / 2) / max(size)
        homography, _ = cv2.findHomography(grid[:, :2], normalized)
        if homography is None:
            raise ValueError("Unable to recover chessboard perspective.")
        a, b = homography[:, :2].T
        constraints.extend([products(a, b), products(a, a) - products(b, b)])
    singular = np.linalg.svd(constraints, compute_uv=False)
    # Small localization errors give even repeated parallel poses a nominal full rank.
    if singular[3] < 1e-3 * singular[0]:
        raise ValueError("Use different board inclinations for a reliable camera calibration.")


def calibrate_camera(paths: list[str], columns: int, rows: int) -> dict:
    """Estimate intrinsics from different tilted views of a square-cell chessboard."""
    import cv2

    if not isinstance(paths, list) or len(paths) < 3:
        raise ValueError("Provide at least three chessboard images taken from different angles.")
    if any(type(n) is not int or n < 3 for n in (columns, rows)):
        raise ValueError("Columns and rows count internal chessboard corners and must each be at least 3.")
    detections, used = [], []
    size = None
    for index, path in enumerate(paths):
        encoded = np.fromfile(Path(path), dtype=np.uint8)
        gray = cv2.imdecode(encoded, cv2.IMREAD_GRAYSCALE) if encoded.size else None
        if gray is None:
            raise ValueError(f"Could not decode chessboard image {index + 1}.")
        if size and size != gray.shape[::-1]:
            raise ValueError("All chessboard images must have the same resolution.")
        size = gray.shape[::-1]
        if columns * rows > gray.size // 4:
            raise ValueError("Too many inner corners for the image resolution.")
        found, corners = cv2.findChessboardCornersSB(gray, (columns, rows))
        if found and not any(np.allclose(corners, previous, atol=0.1) for previous in detections):
            detections.append(corners)
            used.append(index)
    if len(detections) < 3:
        raise ValueError(f"Found {len(detections)} distinct complete boards. At least 3 are required. "
                         "Check inner corner counts and use different viewing angles.")
    grid = np.zeros((columns * rows, 3), np.float32)
    grid[:, :2] = np.mgrid[:columns, :rows].T.reshape(-1, 2)
    _check_view_angles(grid, detections, size)
    try:
        rms, matrix, distortion, _, _, _, _, errors = cv2.calibrateCameraExtended(
            [grid] * len(detections), detections, size, None, None)
    except cv2.error as exc:
        raise ValueError("Camera calibration failed. Use clear boards at varied inclinations.") from exc
    if (not math.isfinite(rms) or not np.isfinite(matrix).all() or not np.isfinite(distortion).all()
            or not np.isfinite(errors).all() or min(matrix[0, 0], matrix[1, 1]) <= 0):
        raise ValueError("Camera calibration did not converge.")
    resolution = {'width_px': size[0], 'height_px': size[1]}
    camera = {'matrix': matrix.tolist(), 'distortion': distortion.ravel().tolist(), **resolution}
    return {'camera': camera, **resolution, 'rms_px': float(rms), 'views_used': len(used),
            'views_total': len(paths), 'used_indices': used, 'per_view_rms_px': errors.ravel().tolist()}
