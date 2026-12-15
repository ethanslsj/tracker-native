import tempfile
import unittest
from pathlib import Path
import cv2
import numpy as np
from tracker_mcp.video import read_frame, track_points, track_templates

class VideoTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory(); self.video=Path(self.temp.name)/'move.avi'
  writer=cv2.VideoWriter(str(self.video),cv2.VideoWriter_fourcc(*'MJPG'),10,(96,72))
  rng=np.random.default_rng(20); self.patch=rng.integers(0,256,(20,20),dtype=np.uint8)
  for i in range(6):
   frame=np.zeros((72,96,3),dtype=np.uint8); x=20+2*i
   frame[24:44,x:x+20,:]=self.patch[:,:,None]; writer.write(frame)
  writer.release()
 def tearDown(self): self.temp.cleanup()
 def test_lucas_kanade_tracks_source_pixels(self):
  anchors=[{'track':'block','frame':0,'x_px':28,'y_px':32}]
  result=track_points(self.video,anchors,0,5)
  row=next(r for r in result['rows'] if r['frame']==5)
  self.assertEqual(row['status'],'tracked'); self.assertAlmostEqual(row['x_px'],38,delta=2)
 def test_template_tracker_tracks_moving_region(self):
  anchors=[{'track':'block','frame':0,'x_px':20,'y_px':24,'width_px':20,'height_px':20}]
  result=track_templates(self.video,anchors,0,5,min_score=.5)
  row=next(r for r in result['rows'] if r['frame']==5)
  self.assertEqual(row['status'],'tracked'); self.assertAlmostEqual(row['x_px'],40,delta=1.5)
 def test_reacquire_anchor_marks_quality(self):
  anchors=[{'track':'block','frame':0,'x_px':28,'y_px':32},{'track':'block','frame':3,'x_px':34,'y_px':32}]
  result=track_points(self.video,anchors,0,5)
  row=next(r for r in result['rows'] if r['frame']==3)
  self.assertEqual(row['status'],'anchor'); self.assertEqual(row['x_px'],34)
 def test_frame_read_and_out_of_range_validation(self):
  cap=cv2.VideoCapture(str(self.video))
  try: self.assertEqual(read_frame(cv2,cap,4).shape[:2],(72,96))
  finally: cap.release()
  with self.assertRaises(ValueError): track_points(self.video,[{'track':'x','frame':2,'x_px':10,'y_px':10}],0,5)
if __name__=='__main__': unittest.main()
