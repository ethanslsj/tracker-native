import tempfile
import unittest
from pathlib import Path
from tracker_mcp.core import analyze_motion, fit_motion, read_table
from tracker_mcp.video import FIELDS, write_tracks

class AnalysisTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory(); self.path=Path(self.temp.name)/'motion.csv'
  self.path.write_text('t;x;y\n0;2;0\n0.5;3.5;-0.5\n1;6;-2\n1.5;9.5;-4.5\n')
 def tearDown(self): self.temp.cleanup()
 def test_quadratic_fit(self):
  r=fit_motion(self.path,'t','x','y',degree=2)
  self.assertAlmostEqual(r['x']['initial_velocity'],2,places=9); self.assertAlmostEqual(r['x']['initial_acceleration'],4,places=9)
  self.assertAlmostEqual(r['y']['initial_acceleration'],-4,places=9); self.assertAlmostEqual(r['x']['r_squared'],1)
 def test_unequal_step_derivatives(self):
  r=analyze_motion(self.path,'t','x'); self.assertEqual(len(r['x']['velocity']),4); self.assertAlmostEqual(r['x']['mean_velocity'],5)
 def test_utf16_decimal_comma(self):
  p=Path(self.temp.name)/'locale.txt'; p.write_text('t;x\n0,0;1,5\n0,5;2,0\n',encoding='utf-16')
  self.assertEqual(read_table(p,decimal_comma=True)['delimiter'],';')
  self.assertAlmostEqual(fit_motion(p,'t','x',degree=1,decimal_comma=True)['x']['initial_velocity'],1)
 def test_bad_row_skips_without_shifting_columns(self):
  p=Path(self.temp.name)/'bad.csv'; p.write_text('t,x,y\n0,0,0\n0.5,bad,1\n1,2,0\n')
  r=fit_motion(p,'t','x','y',degree=1); self.assertEqual(r['sample_count'],2); self.assertEqual(r['skipped_rows'],1)
 def test_exported_tracks_skip_review_and_lost_and_select_one_track(self):
  p=Path(self.temp.name)/'tracks.csv'
  rows=[
   dict(zip(FIELDS,('A',1,1,10,0,'tracked',None,None,''))),
   dict(zip(FIELDS,('B',2,2,100,0,'tracked',None,None,''))),
   dict(zip(FIELDS,('B',0,0,80,0,'tracked',None,None,''))),
   dict(zip(FIELDS,('A',0,0,0,0,'tracked',None,None,''))),
   dict(zip(FIELDS,('A',2,2,20,0,' REVIEW ',None,None,''))),
   dict(zip(FIELDS,('A',3,3,30,0,'lost',None,None,''))),
  ]
  write_tracks(p,rows)
  result=fit_motion(p,'t_s','x_px',degree=1,track_name='A')
  self.assertEqual(result['sample_count'],2)
  self.assertEqual(result['skipped_rows'],2)
  self.assertAlmostEqual(result['x']['initial_velocity'],10)
  other=fit_motion(p,'t_s','x_px',degree=1,track_name='B')
  self.assertEqual(other['sample_count'],2)
  self.assertAlmostEqual(other['x']['initial_velocity'],10)
 def test_unequal_step_quadratic_derivatives(self):
  p=Path(self.temp.name)/'unequal.csv'
  times=[0,0.1,0.8,2.5,4.0]
  p.write_text('t,x\n'+''.join(f'{t},{3*t*t-2*t+7}\n' for t in times))
  result=analyze_motion(p,'t','x')
  for acceleration in result['x']['acceleration']:
   self.assertAlmostEqual(acceleration,6,places=10)
 def test_fit_stays_stable_for_short_span_after_large_time_origin(self):
  p=Path(self.temp.name)/'precision.csv'
  times=[100000000.0+i*0.0001 for i in range(6)]
  p.write_text('t,x\n'+''.join(f'{t:.10f},{2+3*(t-times[0])+4*(t-times[0])**2:.12f}\n' for t in times))
  result=fit_motion(p,'t','x',degree=2)
  self.assertAlmostEqual(result['x']['initial_velocity'],3,places=3)
  self.assertAlmostEqual(result['x']['initial_acceleration'],8,places=1)
if __name__=='__main__': unittest.main()
