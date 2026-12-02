"""Stage pinned native-library notices for the Astral 20261201 QA toolchain."""
import hashlib
from pathlib import Path

# Publisher tree f629dd15aab2fc16cfaf0ac089b620702e08d379.
# Each pin is the byte length and Git blob identity of the publisher notice.
PINS = {
    'LICENSE.bzip2.txt': (1743, 'a5c4cdbc3f5e894f765d903f3c5939d7aa009615'),
    'LICENSE.expat.txt': (1144, 'ce9e5939291e45f9633f540efc6ae58a26c041ef'),
    'LICENSE.libffi.txt': (1132, 'acb2f7a07d7c5093f258ce7f6e8711fa63e68747'),
    'LICENSE.liblzma.txt': (660, '2d7885199716b722b52832f73fa75285459b08ae'),
    'LICENSE.mpdecimal.txt': (1284, 'c7688a928cd5292e5c2a729431fab7b30fd44a05'),
    'LICENSE.openssl-3.txt': (10175, '49cc83d2ee29d13453188217f0e4edd70c7f842f'),
    'LICENSE.sqlite.txt': (1481, '68b36ebd1990e92998ca64a30af0a726357ebdea'),
    'LICENSE.tcl.txt': (2255, 'd8049cd9e7ca055f7e584a76f88861a294b30c9c'),
    'LICENSE.zlib.txt': (1002, 'b7a69d058e616651eae27b3f90c0b7fd36c099b2'),
}
DEST = 'third_party_notices/native-python'


def _canonical(name, data):
    size, blob = PINS[name]
    if not isinstance(data, bytes):
        raise ValueError('Invalid native notice bytes')
    # Windows Git checkout may use CRLF. Only accept bytes matching the
    # exact publisher blob, with LF normalization as the sole alternative.
    for candidate in (data, data.replace(b'\r\n', b'\n')):
        if len(candidate) == size and hashlib.sha1(
                b'blob %d\0' % size + candidate, usedforsecurity=False).hexdigest() == blob:
            return candidate
    raise ValueError('Native notice differs from pinned publisher blob: ' + name)


def observe_native_notices(root):
    root = Path(root).resolve(strict=True)
    result = {}
    for name, (size, _) in PINS.items():
        path = root / name
        if path.is_symlink() or path.resolve(strict=True) != path or not path.is_file():
            raise ValueError('Missing or redirected native notice: ' + name)
        with path.open('rb') as stream:
            data = stream.read(size * 2 + 1)
        result[name] = _canonical(name, data)
    return result


def stage_native_notices(run, observed):
    if set(observed) != set(PINS):
        raise ValueError('Incomplete pinned native notice snapshot')
    verified = {name: _canonical(name, data) for name, data in observed.items()}
    parent = Path(run) / 'notice-stage' / 'native-python'
    parent.mkdir()
    args, expected = [], {}
    for name, data in sorted(verified.items()):
        target = parent / name
        with target.open('xb') as stream:
            stream.write(data)
        args.extend(('--add-data', f'{target}:{DEST}'))
        expected[f'{DEST}/{name}'] = hashlib.sha256(data).hexdigest()
    return args, expected
