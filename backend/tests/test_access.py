import os
import tempfile
import unittest
from pathlib import Path
from tracker_mcp.access import input_file, output_file

class AccessTests(unittest.TestCase):
 def test_restricted_files_and_non_overwriting_outputs(self):
  with tempfile.TemporaryDirectory() as root,tempfile.TemporaryDirectory() as other:
   allowed=Path(root); outside=Path(other); f=allowed/'video.mp4'; f.write_bytes(b'x'); denied=outside/'secret.txt'; denied.write_text('x')
   previous=os.environ.get('TRACKER_MCP_ALLOWED_ROOTS'); os.environ['TRACKER_MCP_ALLOWED_ROOTS']=str(allowed)
   try:
    self.assertEqual(input_file(str(f),('.mp4',)),str(f))
    with self.assertRaises(PermissionError): input_file(str(denied))
    self.assertEqual(output_file(str(allowed/'out.csv'),'.csv'),str(allowed/'out.csv'))
    existing=allowed/'existing.csv'; existing.write_text('safe')
    with self.assertRaises(FileExistsError): output_file(str(existing),'.csv')
    self.assertEqual(existing.read_text(),'safe')
   finally:
    if previous is None: os.environ.pop('TRACKER_MCP_ALLOWED_ROOTS',None)
    else: os.environ['TRACKER_MCP_ALLOWED_ROOTS']=previous
if __name__=='__main__': unittest.main()
