"""Create the public source bootstrap and staging folder for a local portable build."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import urllib.request
import zipfile

HERE = Path(__file__).resolve().parent
NATIVE = HERE.parent


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def wheel_record(path):
    name, version = path.name.split('-')[:2]
    with urllib.request.urlopen('https://pypi.org/pypi/' + name + '/' + version + '/json', timeout=60) as response:
        metadata = json.load(response)
    item = next(item for item in metadata['urls'] if item['filename'] == path.name)
    if item['digests']['sha256'] != sha(path):
        raise ValueError('PyPI hash mismatch for ' + path.name)
    return {'filename': path.name, 'url': item['url'], 'sha256': item['digests']['sha256'],
            'project': metadata['info']['name'], 'version': version,
            'license_expression': metadata['info'].get('license_expression'),
            'license': metadata['info'].get('license')}


def manifest():
    wheels = sorted((HERE / 'cache' / 'wheels').glob('*.whl'))
    if not wheels:
        raise ValueError('The pinned wheel cache is empty.')
    with ThreadPoolExecutor(max_workers=6) as pool:
        dependencies = list(pool.map(wheel_record, wheels))
    def record(filename, url, checksum=None):
        return {'filename': filename, 'url': url, 'sha256': checksum or sha(HERE / 'cache' / filename)}
    return {
        'format': 1,
        'tracker': record('Tracker-6.3.5-windows-x64-installer.exe', 'https://physlets.org/tracker/installers/download.php?file=Tracker-6.3.5-windows-x64-installer.exe'),
        'python': record('python-3.13.11-embed-amd64.zip', 'https://www.python.org/ftp/python/3.13.11/python-3.13.11-embed-amd64.zip'),
        'ffmpeg': record('ffmpeg-9.1-essentials_build.zip', 'https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.zip', 'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd'),
        'flatlaf': record('flatlaf-3.6.2.jar', 'https://repo.maven.apache.org/maven2/com/formdev/flatlaf/3.6.2/flatlaf-3.6.2.jar', '32c79dee6d51341a3f8603598415841b4461fe535de2c34bcc8ee40e91e72267'),
        'jdk': record('OpenJDK21U-jdk_x64_windows_hotspot_21.0.13.1_2.zip', 'https://github.com/adoptium/temurin21-binaries/releases/download/jdk-21.0.13.1%2B2/OpenJDK21U-jdk_x64_windows_hotspot_21.0.13.1_2.zip', 'bbebea1469996b276683c9299c227b294f85c847039c82633218186a4ad4fbf2'),
        'wheels': dependencies,
    }


def zip_folder(folder, archive):
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as output:
        for path in sorted(folder.rglob('*')):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc':
                output.write(path, Path(folder.name) / path.relative_to(folder))


def prepare(destination):
    destination.mkdir(parents=True, exist_ok=False)
    app = destination / 'app'
    app.mkdir()
    for name in ['src', 'bridge']:
        shutil.copytree(NATIVE / name, app / name, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for name in ['Build.ps1', 'LICENSE']:
        shutil.copy2(NATIVE / name, app / name)
    backend = app / 'backend'
    backend.mkdir()
    shutil.copytree(NATIVE / 'backend' / 'src', backend / 'src',
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.egg-info'))
    for name in ['LICENSE', 'pyproject.toml', 'README.md']:
        shutil.copy2(NATIVE / 'backend' / name, backend / name)
    for name in ['Bootstrap.cmd', 'Bootstrap.ps1', 'Start-Tracker.cmd', 'Start-Tracker.ps1', 'assemble.py',
                 'DISTRIBUTION.md', 'THIRD-PARTY-NOTICES.md', 'Make-Demo.py']:
        shutil.copy2(HERE / name, destination / name)
    shutil.copy2(NATIVE / 'LICENSE', destination / 'LICENSE')
    shutil.copy2(NATIVE / 'README.md', destination / 'README.md')
    shutil.copytree(NATIVE / 'docs', destination / 'docs')
    shutil.copy2(HERE / 'downloads.json', destination / 'downloads.json')
    files = {path.relative_to(destination).as_posix(): sha(path)
             for path in destination.rglob('*') if path.is_file()}
    (destination / 'SOURCE-SHA256.json').write_text(json.dumps(files, indent=2), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination', type=Path, required=True)
    parser.add_argument('--refresh-manifest', action='store_true')
    parser.add_argument('--zip', type=Path)
    parser.add_argument('--archive-existing', action='store_true')
    options = parser.parse_args()
    if options.archive_existing:
        if not options.zip:
            parser.error('--archive-existing requires --zip')
        zip_folder(options.destination, options.zip)
        return
    if options.refresh_manifest or not (HERE / 'downloads.json').exists():
        (HERE / 'downloads.json').write_text(json.dumps(manifest(), indent=2), encoding='utf-8')
    prepare(options.destination.resolve())
    if options.zip:
        zip_folder(options.destination, options.zip)
    print(str(options.destination.resolve()))


if __name__ == '__main__':
    main()
