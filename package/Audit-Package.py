"""Check that a downloadable archive contains only intended release files."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('archive', type=Path)
parser.add_argument('--bootstrap', action='store_true')
options = parser.parse_args()

with zipfile.ZipFile(options.archive) as archive:
    entries = archive.namelist()
    root = entries[0].split('/')[0] + '/'
    paths = [path[len(root):] for path in entries]
    forbidden = ['/.venv/', '/.git/', '/work/', '/outputs/', '/cache/', '/__pycache__/', 'tracker.prefs',
                 'tracker_install.log', 'tracker_start.log', 'uninstall_Tracker']
    unexpected = [path for path in paths if any(item.lower() in path.lower() for item in forbidden)]
    if unexpected:
        raise RuntimeError('Unexpected release files: ' + repr(unexpected))
    if options.bootstrap:
        if any(path.startswith('runtime/') or path.endswith(('.jar', '.exe', '.whl', '.mp4', '.avi', '.pyc')) for path in paths):
            raise RuntimeError('The public bootstrap unexpectedly contains a binary runtime.')
        checksums = json.loads(archive.read(root + 'SOURCE-SHA256.json'))
        for path, checksum in checksums.items():
            if hashlib.sha256(archive.read(root + path)).hexdigest() != checksum:
                raise RuntimeError('Source snapshot hash mismatch: ' + path)
        if set(paths) != set(checksums) | {'SOURCE-SHA256.json'}:
            raise RuntimeError('The source snapshot has unlisted files.')
    else:
        media = [path for path in paths if path.lower().endswith(('.mp4', '.avi', '.mov', '.trk', '.trz'))]
        if set(media) != {'demo/synthetic-motion.avi', 'demo/synthetic-motion.trk'}:
            raise RuntimeError('Unexpected media in release: ' + repr(media))
        for path in ['Start-Tracker.cmd', 'READY.txt', 'runtime/python/python.exe',
                     'runtime/ffmpeg/ffmpeg.exe', 'runtime/ffmpeg/ffprobe.exe',
                     'app/build/tracker-enhancements.jar']:
            if path not in paths:
                raise RuntimeError('Missing portable runtime component: ' + path)
    print('PASS release archive contents, files=' + str(len(paths)) + ', bytes=' + str(options.archive.stat().st_size))
