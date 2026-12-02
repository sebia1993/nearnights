"""Build-only Windows x64 QA candidate; no runtime, model, or release publishing."""
import hashlib
from pathlib import Path
import struct

EXE_NAME = 'NearNightsStudio-LocalAI.exe'
BUILD_VERSIONS = {'PyInstaller': '6.22.1', 'Pillow': '13.0.0', 'websockets': '16.0'}
RESOURCES = (
    ('blender/ai-chip/blender_blue_neon_ai_chip_v3.py', 'blender/ai-chip'),
    ('studio/blender_runner.py', 'studio'),
    ('studio/local_ai/workflows/sdxl-text-to-image.json', 'studio/local_ai/workflows'),
    ('studio/local_ai/runtime.lock.json', 'studio/local_ai'),
)


def _local_directory(value):
    path = Path(value).resolve(strict=True)
    if not path.is_dir() or str(path.anchor).startswith(('\\\\', '//')):
        raise ValueError('Select an existing local directory')
    return path


def build_command(root, run, python):
    root, run = _local_directory(root), _local_directory(run)
    python = Path(python).resolve(strict=True)
    if not python.is_file() or run.is_relative_to(root) or any(run.iterdir()):
        raise ValueError('Use a fresh build directory outside the source checkout')
    for source, _ in RESOURCES + (('studio/__main__.py', ''),):
        path = root / source
        if not path.is_file() or path.resolve(strict=True) != path:
            raise ValueError('Missing or redirected application resource: ' + source)
    argv = [str(python), '-m', 'PyInstaller', '--noconfirm', '--clean',
            '--onefile', '--windowed', '--name', EXE_NAME.removesuffix('.exe'),
            '--paths', str(root), '--distpath', str(run / 'dist'),
            '--workpath', str(run / 'work'), '--specpath', str(run / 'spec')]
    # PyInstaller resolves spec data relative to the generated spec directory.
    for source, dest in RESOURCES:
        argv.extend(('--add-data', f'{root / source}:{dest}'))
    argv.extend(('--hidden-import', 'websockets.sync.client', str(root / 'studio/__main__.py')))
    return argv


def inspect_exe(path):
    """Check PE32+ AMD64 header and hash bytes; not a signature or launch test."""
    path = Path(path)
    if path.name != EXE_NAME or path.is_symlink() or not path.is_file():
        raise ValueError('Expected the named QA EXE')
    before = path.stat()
    with path.open('rb') as stream:
        header = stream.read(64)
        if len(header) != 64 or header[:2] != b'MZ':
            raise ValueError('Not a Windows PE executable')
        offset = struct.unpack_from('<I', header, 60)[0]
        if not 64 <= offset <= before.st_size - 26:
            raise ValueError('Invalid PE header offset')
        stream.seek(offset)
        pe = stream.read(26)
        if (pe[:4] != b'PE\0\0' or struct.unpack_from('<H', pe, 4)[0] != 0x8664
                or struct.unpack_from('<H', pe, 20)[0] < 112
                or offset + 24 + struct.unpack_from('<H', pe, 20)[0] > before.st_size
                or struct.unpack_from('<H', pe, 24)[0] != 0x20b):
            raise ValueError('Expected an AMD64 PE32+ executable')
        stream.seek(0)
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    after = path.stat()
    fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns')
    if any(getattr(before, x) != getattr(after, x) for x in fields):
        raise ValueError('Executable changed during inspection')
    return {'filename': path.name, 'size_bytes': before.st_size, 'sha256': digest}


def build_qa(source_sha, output_parent):
    import importlib.metadata
    import json
    import platform
    import subprocess
    import sys
    from tempfile import mkdtemp
    from .source_evidence import source_evidence
    from .build_identity import write_build_identity, read_build_identity
    from .build_dependencies import inspect_build_dependencies
    from .frozen_notices import stage_notices, verify_notices
    from .cpython_notice import observe_cpython_notice, stage_cpython_notice
    from .native_notices import observe_native_notices, stage_native_notices
    from .native_inventory import native_inventory
    from .native_versions import read_pe_versions
    from .build_native_runtime import observe_build_native_runtime, review_frozen_native_report
    from .qa_toolchain import check_runtime
    from PyInstaller.archive.readers import CArchiveReader

    if (sys.platform != 'win32' or struct.calcsize('P') != 8 or
            platform.machine().upper() not in ('AMD64', 'X86_64') or sys.version_info[:2] != (3, 12)):
        raise ValueError('Build requires Windows AMD64 Python 3.12')
    check_runtime()
    versions = {name: importlib.metadata.version(name) for name in BUILD_VERSIONS}
    if versions != BUILD_VERSIONS:
        raise ValueError('Use the specified application/build dependency versions')
    dependency_evidence = inspect_build_dependencies()
    cpython_notice = observe_cpython_notice(sys.base_prefix)
    native_runtime_evidence = observe_build_native_runtime()
    root = Path(__file__).resolve().parents[2]
    native_notice_root = root / 'third_party' / 'native-python-20261201'
    native_notices = observe_native_notices(native_notice_root)
    before = source_evidence(root, source_sha)
    parent = _local_directory(output_parent)
    if parent.is_relative_to(root):
        raise ValueError('Choose a build output parent outside the source checkout')
    run = Path(mkdtemp(prefix='nearnights-local-ai-qa-', dir=parent))
    argv = build_command(root, run, sys.executable)
    identity = write_build_identity(run, source_sha)
    argv[-1:-1] = ['--add-data', f'{identity}:studio/local_ai']
    notice_args, expected_notices = stage_notices(run, dependency_evidence)
    cpython_args, expected_cpython = stage_cpython_notice(run, cpython_notice)
    native_args, expected_native = stage_native_notices(run, native_notices)
    argv[-1:-1] = notice_args + cpython_args + native_args
    subprocess.run(argv, cwd=root, check=True, timeout=1800)
    read_build_identity(run, source_sha)
    dist = run / 'dist'
    exe = dist / EXE_NAME
    if set(dist.iterdir()) != {exe}:
        raise ValueError('Unexpected build outputs')
    file = inspect_exe(exe)
    archive = CArchiveReader(str(exe))
    native_members = native_inventory(archive, version_inspector=read_pe_versions)
    groups = (expected_notices, expected_cpython, expected_native)
    expected_all = {name: digest for group in groups for name, digest in group.items()}
    if len(expected_all) != sum(map(len, groups)):
        raise ValueError('Overlapping notice destinations')
    frozen_notices = verify_notices(archive, expected_all)
    if inspect_exe(exe) != file:
        raise ValueError('Executable changed during native inventory')
    # Observe versions in the exact fresh frozen process, not just the builder.
    report_path = run / 'frozen-native-runtime.json'
    subprocess.run([str(exe), '--smoke-local-ai-resources', '--expected-source-sha',
                    source_sha, '--native-runtime-report', str(report_path)],
                   cwd=run, check=True, timeout=120)
    frozen_native_runtime = review_frozen_native_report(report_path, source_sha, native_runtime_evidence)
    if inspect_exe(exe) != file:
        raise ValueError('Executable changed during frozen native observation')
    after = source_evidence(root, source_sha)
    if before != after:
        raise ValueError('Source or host changed during build')
    if cpython_notice != observe_cpython_notice(sys.base_prefix):
        raise ValueError('Installed CPython notice changed during build')
    if native_notices != observe_native_notices(native_notice_root):
        raise ValueError('Pinned native notices changed during build')
    if dependency_evidence != inspect_build_dependencies():
        raise ValueError('Build dependency evidence changed during build')
    if native_runtime_evidence != observe_build_native_runtime():
        raise ValueError('Build native runtime evidence changed during build')
    (dist / 'CANDIDATE_SHA.txt').write_text(source_sha + '\n', encoding='ascii')
    (dist / 'SHA256SUMS.txt').write_text(f"{file['sha256']}  {EXE_NAME}\n", encoding='ascii')
    (dist / 'QA_BUILD.json').write_text(json.dumps({
        'schema': 1, 'status': 'qa_build_only', 'source': after, 'file': file,
        'direct_dependency_versions': versions, 'gui_smoke_verified': False,
        'build_dependency_metadata': dependency_evidence,
        'frozen_package_notices': {name: frozen_notices[name] for name in expected_notices},
        'frozen_cpython_notice': {name: frozen_notices[name] for name in expected_cpython},
        'frozen_native_python_notices': {name: frozen_notices[name] for name in expected_native},
        'frozen_notice_scope': 'installed_package_cpython_and_pinned_native_python_notices_only',
        'build_native_runtime': native_runtime_evidence,
        'frozen_native_runtime': frozen_native_runtime,
        'native_archive_members': native_members,
        'native_inventory_scope': 'outer_pyinstaller_archive_only',
        'native_version_scope': 'self_declared_fixed_pe_resource_only',
        'dependency_license_review_complete': False,
        'dependency_security_review_complete': False,
        'actual_cpu_verified': False, 'actual_rtx_verified': False,
        'offline_verified': False, 'release_verified': False,
    }, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    return dist


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Build an app-only Windows x64 QA EXE; not a release.')
    parser.add_argument('--source-sha', required=True)
    parser.add_argument('--output-parent', type=Path, required=True)
    args = parser.parse_args()
    print(build_qa(args.source_sha, args.output_parent))


if __name__ == '__main__':
    main()
