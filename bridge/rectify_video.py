"""Generate FFmpeg remap planes from Tracker camera calibration and plane corners."""
from pathlib import Path
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend' / 'src'))
from tracker_mcp.geometry import _area, _undistort, calibrate_camera


def maps(width, height, corners, ratio, camera):
    if camera and (camera['width_px'], camera['height_px']) != (width, height):
        raise ValueError('标定照片与视频分辨率必须相同。')
    target = (width, height)
    transform = np.eye(3)
    if corners:
        points = np.asarray(corners, dtype=np.float64).reshape(4, 2)
        if not np.all((points >= 0) & (points < target)):
            raise ValueError('四个角必须在视频范围内。')
        if camera:
            points = _undistort(points, camera)
        area = _area(points)
        if not .01 <= ratio <= 100:
            raise ValueError('请检查矩形的宽高比。')
        w = np.sqrt(area * ratio)
        h = w / ratio
        scale = min(1, max(width, height) / max(w, h))
        target = tuple(2 * round(side * scale / 2) for side in (w, h))
        if min(target) < 16:
            raise ValueError('矩形区域过小，请重新取点。')
        w, h = target
        destination = np.float32([[0, 0], [w-1, 0], [w-1, h-1], [0, h-1]])
        transform = cv2.getPerspectiveTransform(points.astype('float32'), destination)
    elif not camera:
        raise ValueError('请标出四个角或提供棋盘格照片。')
    matrix = np.array(camera['matrix']) if camera else np.eye(3)
    distortion = np.array(camera['distortion']) if camera else np.zeros(5)
    # The inverse mapping composes lens undistortion and the homography in one pass.
    return cv2.initUndistortRectifyMap(matrix, distortion, np.eye(3), transform @ matrix,
                                       target, cv2.CV_32FC1)


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    folder = Path(sys.argv[1])
    width, height, columns, rows = map(int, sys.argv[2:6])
    ratio = float(sys.argv[6])
    corners = [float(value) for value in sys.argv[7].split(',') if value]
    paths = sys.argv[8:]
    camera = None
    if paths:
        result = calibrate_camera(paths, columns, rows)
        camera = result['camera']
        print(f"有效标定照片 {result['views_used']} 张，重投影 RMS {result['rms_px']:.3f} px")
    x, y = maps(width, height, corners, ratio, camera)
    for name, values, limit in [('x', x, width), ('y', y, height)]:
        indices = np.rint(values)
        valid = (indices >= 0) & (indices < limit)
        plane = np.where(valid, indices, 65535).astype('uint16')
        cv2.imencode('.png', plane)[1].tofile(folder / (name + '.png'))
    print(f'输出 {x.shape[1]} × {x.shape[0]} px')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(str(exc))
        raise SystemExit(1)
