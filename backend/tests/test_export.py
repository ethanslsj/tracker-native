import tempfile
import unittest
from pathlib import Path
import cv2
import numpy as np
from tracker_mcp.video import FIELDS, read_tracks, review_frames, write_tracks

class ReviewTests(unittest.TestCase):
 def test_csv_roundtrip_keeps_lost_samples(self):
  with tempfile.TemporaryDirectory() as root:
   p=Path(root)/'tracks.csv'
   rows=[dict(zip(FIELDS,('ball',i,i/10,None,None,'lost',None,None))) for i in range(2)]
   write_tracks(p,rows); read=read_tracks(p)
   self.assertEqual(len(read),2); self.assertEqual(read[1]['status'],'lost'); self.assertEqual(read[1]['x_px'],'')
   with self.assertRaises(FileExistsError): write_tracks(p,rows)
 def test_review_renders_marks_at_requested_frames(self):
  with tempfile.TemporaryDirectory() as root:
   video=Path(root)/'move.avi'; writer=cv2.VideoWriter(str(video),cv2.VideoWriter_fourcc(*'MJPG'),10,(96,72))
   for i in range(3): writer.write(np.full((72,96,3),40+i*20,dtype=np.uint8))
   writer.release()
   rows=[dict(zip(FIELDS,('ball',i,i/10,20+i,30,'tracked',.1,1.0))) for i in range(3)]
   frames=review_frames(video,rows,'ball',[0,2])
   self.assertEqual([item[0] for item in frames],[0,2])
   self.assertEqual(frames[0][1]['status'],'tracked')
   self.assertEqual(frames[0][2]['source_size'],[96,72])
   self.assertTrue(frames[0][3].startswith(bytes((255,216))))
 def test_review_rejects_duplicate_track_samples_per_frame(self):
  with tempfile.TemporaryDirectory() as root:
   video=Path(root)/'move.avi'; writer=cv2.VideoWriter(str(video),cv2.VideoWriter_fourcc(*'MJPG'),10,(96,72)); writer.write(np.zeros((72,96,3),dtype=np.uint8)); writer.release()
   rows=[dict(zip(FIELDS,('ball',0,0.0,20,30,'tracked',.1,1.0)))]*2
   with self.assertRaisesRegex(ValueError,'more than one'):
    review_frames(video,rows,'ball',[0])
if __name__=='__main__': unittest.main()
