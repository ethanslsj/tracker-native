"""Create a calibrated projectile example in the portable demo folder."""
from pathlib import Path
import cv2
import numpy as np
from tracker_mcp.native import build_trk

root = Path(__file__).resolve().parent / 'demo'
root.mkdir(exist_ok=True)
video = root / 'synthetic-motion.avi'
project = root / 'synthetic-motion.trk'
if project.exists() or video.exists():
    raise SystemExit('Demo already exists. Move both synthetic-motion files before regenerating it.')
width, height = 800, 500
fps = 40
scale = 250
writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*'MJPG'), fps, (width, height))
if not writer.isOpened():
    raise RuntimeError('Synthetic video writer could not start.')
rows = []
background = np.full((height, width, 3), (52, 41, 27), dtype=np.uint8)
for x in range(0, width, 25):
    cv2.line(background, (x, 0), (x, height), (70, 54, 36), 1)
for y in range(0, height, 25):
    cv2.line(background, (0, y), (width, y), (70, 54, 36), 1)
for x in range(75, 726, 25):
    tick = 17 if (x - 75) % 125 == 0 else 7
    cv2.line(background, (x, 448), (x, 448 + tick), (199, 184, 157), 2)
    if tick == 17:
        cv2.putText(background, f'{(x-75)/scale:g}', (x - 7, 486), cv2.FONT_HERSHEY_SIMPLEX,
                    .48, (210, 200, 180), 1, cv2.LINE_AA)
cv2.line(background, (75, 448), (725, 448), (199, 184, 157), 2)
cv2.putText(background, 'm', (746, 465), 0, .6, (210, 200, 180), 1, cv2.LINE_AA)
try:
    for frame in range(40):
        t = frame / fps
        x, y = 75 + scale * 2.55 * t, 395 - scale * (4.8 * t - 4.905 * t*t)
        image = background.copy()
        center = (round(x), round(y))
        cv2.circle(image, center, 18, (15, 105, 222), -1, cv2.LINE_AA)
        cv2.circle(image, (center[0]-2, center[1]-2), 15, (40, 151, 255), -1, cv2.LINE_AA)
        cv2.circle(image, (center[0]-6, center[1]-8), 5, (128, 221, 255), -1, cv2.LINE_AA)
        writer.write(image)
        rows.append({'track': '小球', 'frame': frame, 't_s': t,
                     'x_px': x, 'y_px': y, 'status': 'tracked'})
finally:
    writer.release()
calibration = {'unit': 'm', 'keyframes': [{'frame': 0, 'xorigin_px': 75, 'yorigin_px': 395,
                                          'pixels_per_unit': scale, 'angle_deg': 0}]}
project.write_bytes(build_trk(video.name, {'fps': fps, 'frame_count': 40, 'width_px': width,
                                         'height_px': height}, rows, calibration))
print(project)
