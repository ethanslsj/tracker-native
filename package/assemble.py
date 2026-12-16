"""Assemble an isolated Windows distribution from pinned upstream downloads."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request
import zipfile


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def download(item, cache):
    path = cache / item['filename']
    if path.is_file() and digest(path) == item['sha256']:
        return path
    wheel = cache / 'wheels' / item['filename']
    if wheel.is_file() and digest(wheel) == item['sha256']:
        return wheel
    print('Downloading ' + item['filename'], flush=True)
    temporary = path.with_suffix(path.suffix + '.download')
    request = urllib.request.Request(item['url'], headers={'User-Agent': 'Tracker-Enhanced-Bootstrap/1.0'})
    with urllib.request.urlopen(request, timeout=120) as response, temporary.open('wb') as output:
        shutil.copyfileobj(response, output)
    if digest(temporary) != item['sha256']:
        raise ValueError('SHA-256 mismatch for ' + item['filename'])
    temporary.replace(path)
    return path


def extract(archive, destination):
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as source:
        for info in source.infolist():
            target = (destination / info.filename).resolve()
            if not target.is_relative_to(destination.resolve()):
                raise ValueError('Unsafe archive member ' + info.filename)
        source.extractall(destination)


def copy_tracker(source, destination):
    expected = '3b655f4370613afa5c4224c8e2e435d21a1f1fdcc28274937890feb90e1460d0'
    if digest(source / 'tracker.jar') != expected:
        raise ValueError('The official Windows Tracker 6.3.5 installation is required.')
    destination.mkdir(parents=True, exist_ok=True)
    for name in ['tracker.jar', 'slf4j-api.jar', 'xuggle-xuggler-server-all.jar',
                 'fontconfig.properties', 'Tracker_README.txt', 'tracker_icon.png', 'tracker.ico', 'trk.ico']:
        shutil.copy2(source / name, destination / name)
    runtimes = list(source.glob('*.jre'))
    if len(runtimes) != 1:
        raise ValueError('Expected one bundled Java runtime in the official Tracker installation.')
    shutil.copytree(runtimes[0], destination / runtimes[0].name, dirs_exist_ok=True)
    xuggle = destination / 'Xuggle'
    xuggle.mkdir(exist_ok=True)
    for name in ['slf4j-api.jar', 'xuggle-xuggler-server-all.jar']:
        shutil.copy2(destination / name, xuggle / name)


def install_python(root, manifest, cache):
    runtime = root / 'runtime' / 'python'
    archive = download(manifest['python'], cache)
    # Bootstrap already verified and extracted this runtime before starting us.
    # Windows keeps the running interpreter DLLs locked until this process exits.
    if Path(sys.executable).resolve() != (runtime / 'python.exe').resolve():
        extract(archive, runtime)
    packages = runtime / 'Lib' / 'site-packages'
    packages.mkdir(parents=True, exist_ok=True)
    for wheel in manifest['wheels']:
        archive = download(wheel, cache)
        extract(archive, packages)
        for data in packages.glob('*.data'):
            for kind in ['purelib', 'platlib']:
                content = data / kind
                if content.is_dir():
                    shutil.copytree(content, packages, dirs_exist_ok=True)
    (runtime / 'python313._pth').write_text(
        'python313.zip\n.\nLib/site-packages\n../../app/backend/src\nimport site\n', encoding='ascii')
    subprocess.run([str(runtime / 'python.exe'), '-I', '-c',
                    'import cv2,numpy,tracker_mcp.server; print("Portable Python imports OK")'], check=True)


def install_ffmpeg(root, manifest, cache, source=None):
    destination = root / 'runtime' / 'ffmpeg'
    destination.mkdir(parents=True, exist_ok=True)
    if source:
        source = Path(source).resolve()
        for name in ['ffmpeg.exe', 'ffprobe.exe']:
            shutil.copy2(source / 'bin' / name, destination / name)
        for name in ['LICENSE', 'README.txt']:
            shutil.copy2(source / name, destination / name)
        (destination / 'LOCAL-BUILD.txt').write_text('Copied from a local FFmpeg installation. Redistribution source closure has not been audited.\n')
        return
    archive = download(manifest['ffmpeg'], cache)
    temporary = root / 'runtime' / 'ffmpeg-unpack'
    extract(archive, temporary)
    content = next(temporary.iterdir())
    for name in ['ffmpeg.exe', 'ffprobe.exe']:
        shutil.copy2(content / 'bin' / name, destination / name)
    for path in content.iterdir():
        if path.is_file():
            shutil.copy2(path, destination / path.name)
    shutil.rmtree(temporary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--tracker-home', type=Path, required=True)
    parser.add_argument('--cache', type=Path)
    parser.add_argument('--jdk-home', type=Path)
    parser.add_argument('--patch-jar', type=Path)
    parser.add_argument('--ffmpeg-home', type=Path)
    options = parser.parse_args()
    root = options.root.resolve()
    (root / 'READY.txt').unlink(missing_ok=True)
    cache = (options.cache or root / 'downloads').resolve()
    cache.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((root / 'downloads.json').read_text(encoding='utf-8'))
    copy_tracker(options.tracker_home.resolve(), root / 'runtime' / 'tracker')
    install_python(root, manifest, cache)
    install_ffmpeg(root, manifest, cache, options.ffmpeg_home)
    library = root / 'app' / 'lib'
    library.mkdir(parents=True, exist_ok=True)
    shutil.copy2(download(manifest['flatlaf'], cache), library / 'flatlaf.jar')
    build = root / 'app' / 'build'
    build.mkdir(parents=True, exist_ok=True)
    if options.patch_jar:
        shutil.copy2(options.patch_jar, build / 'tracker-enhancements.jar')
    else:
        jdk = options.jdk_home
        if jdk is None:
            temporary = root / 'runtime' / 'build-jdk'
            extract(download(manifest['jdk'], cache), temporary)
            jdk = next(path for path in temporary.iterdir() if path.is_dir())
        subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                        str(root / 'app' / 'Build.ps1'), '-TrackerHome', str(root / 'runtime' / 'tracker'),
                        '-JdkHome', str(jdk)], check=True)
    (root / 'READY.txt').write_text('Run Start-Tracker.cmd to open Tracker Enhanced.\n', encoding='utf-8')
    print('Ready: ' + str(root / 'Start-Tracker.cmd'), flush=True)


if __name__ == '__main__':
    main()
