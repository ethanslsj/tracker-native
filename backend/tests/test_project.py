import tempfile
import unittest
import zipfile
from pathlib import Path
from tracker_mcp.project import inspect_project, list_project_tabs, read_project_points

XML=b'''<?xml version="1.0"?><object class="org.opensourcephysics.cabrillo.tracker.TrackerPanel">
<property name="semantic_version" type="string">6.0.0</property><property name="length_unit" type="string">m</property>
<property name="coords" type="object"><object class="org.opensourcephysics.media.core.ImageCoordSystem"><property name="fixedorigin" type="boolean">true</property><property name="fixedangle" type="boolean">true</property><property name="fixedscale" type="boolean">true</property><property name="framedata" type="array"><property name="[0]" type="object"><object class="Frame"><property name="xorigin" type="double">10</property><property name="yorigin" type="double">20</property><property name="angle" type="double">0</property><property name="xscale" type="double">2</property><property name="yscale" type="double">2</property></object></property></property></object></property>
<property name="videoclip" type="object"><object class="org.opensourcephysics.media.core.VideoClip"><property name="video_framecount" type="int">30</property><property name="startframe" type="int">10</property><property name="stepsize" type="int">2</property><property name="stepcount" type="int">10</property></object></property>
<property name="tracks" type="collection"><property name="item" type="object"><object class="org.opensourcephysics.cabrillo.tracker.PointMass"><property name="name" type="string">ball</property><property name="framedata" type="array">
<property name="[10]" type="object"><object class="org.opensourcephysics.cabrillo.tracker.PointMass$FrameData"><property name="x" type="double">14</property><property name="y" type="double">12</property></object></property>
<property name="[11]" type="object"><object class="org.opensourcephysics.cabrillo.tracker.PointMass$FrameData"><property name="x" type="double">16</property><property name="y" type="double">10</property></object></property>
<property name="[12]" type="object"><object class="org.opensourcephysics.cabrillo.tracker.PointMass$FrameData"><property name="x" type="double">18</property><property name="y" type="double">8</property></object></property>
</property></object></property></property></object>'''

class ProjectReadTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name); self.path=self.root/'sample.trk'; self.path.write_bytes(XML)
 def tearDown(self): self.temp.cleanup()
 def test_reads_source_frame_slots_and_clip_step_mapping(self):
  result=read_project_points(self.path,0)
  self.assertEqual([r['video_frame'] for r in result['rows']],[10,11,12])
  self.assertEqual([r['clip_step_index'] for r in result['rows']],[0,None,1])
  self.assertEqual(inspect_project(self.path)['tracks'][0]['video_frame_range'],[10,12])
  self.assertEqual(inspect_project(self.path)['tracker_version'],'6.0.0')
 def test_paginates_and_filters_by_absolute_video_frame(self):
  result=read_project_points(self.path,0,start_frame=11,limit=1)
  self.assertEqual(result['rows'][0]['video_frame'],11); self.assertEqual(result['next_start_frame'],12)
 def test_accepts_legacy_projects_and_rejects_invalid_archive(self):
  old=self.root/'old.trk'; old.write_bytes(XML.replace(b'6.0.0',b'5.1.5'))
  self.assertEqual(inspect_project(old)['tracker_version'],'5.1.5')
  archive=self.root/'packed.trz'; archive.write_bytes(b'PK fake')
  with self.assertRaisesRegex(ValueError,'Could not read this .trz'): inspect_project(archive)
 def test_multitab_archive_listing_and_explicit_selection(self):
  archive=self.root/'multi.trz'
  with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as packed:
   packed.writestr('first.trk',XML)
   packed.writestr('nested/second.trk',XML.replace(b'ball',b'coin'))
  self.assertEqual([tab['member'] for tab in list_project_tabs(archive)['tabs']],['first.trk','nested/second.trk'])
  with self.assertRaisesRegex(ValueError,'Select one project'):
   inspect_project(archive)
  self.assertEqual(inspect_project(archive,'nested/second.trk')['tracks'][0]['name'],'coin')
  self.assertEqual(read_project_points(archive,0,tab_member='first.trk')['archive_member'],'first.trk')
 def test_optional_world_coordinate_conversion_uses_tracker_axes(self):
  result=read_project_points(self.path,0,world_coordinates=True)
  self.assertAlmostEqual(result['rows'][0]['x_world'],2)
  self.assertAlmostEqual(result['rows'][0]['y_world'],4)
  self.assertEqual(result['world_coordinate_calibration']['unit'],'m')
 def test_rotated_unequal_axis_scales_match_tracker_affine_transform(self):
  rotated=self.root/'rotated.trk'
  source=XML.replace(b'<property name="angle" type="double">0</property>',b'<property name="angle" type="double">90</property>').replace(b'<property name="yscale" type="double">2</property>',b'<property name="yscale" type="double">4</property>')
  rotated.write_bytes(source)
  row=read_project_points(rotated,0,world_coordinates=True)['rows'][0]
  self.assertAlmostEqual(row['x_world'],2)
  self.assertAlmostEqual(row['y_world'],-2)
 def test_world_coordinates_are_null_when_calibration_changes(self):
  dynamic=self.root/'dynamic.trk'
  dynamic.write_bytes(XML.replace(b'<property name="fixedscale" type="boolean">true',b'<property name="fixedscale" type="boolean">false'))
  result=read_project_points(dynamic,0,world_coordinates=True)
  self.assertIsNone(result['rows'][0]['x_world'])
  self.assertFalse(result['world_coordinate_calibration']['available'])
 def test_rejects_external_entities(self):
  evil=self.root/'evil.trk'; evil.write_text('<!DOCTYPE a [<!ENTITY x "oops">]><object class="org.opensourcephysics.cabrillo.tracker.TrackerPanel">&x;</object>')
  with self.assertRaisesRegex(ValueError,'DTD'): inspect_project(evil)
if __name__=='__main__': unittest.main()
