import hashlib
import json
from pathlib import Path
from PIL import Image

MAX_BYTES = 32 * 1024 * 1024
MAX_PIXELS = 20_000_000


def safe(root, relative):
    p = Path(relative)
    if p.is_absolute() or '..' in p.parts:
        raise ValueError('unsafe_path')
    target = root / p
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError('unsafe_path')
    if any((root / Path(*p.parts[:i])).is_symlink() for i in range(1, len(p.parts)+1)):
        raise ValueError('unsafe_path')
    return target


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


def discover(root):
    return sorted(p for p in root.iterdir() if p.is_dir() and not p.is_symlink() and ((p/'actions.jsonl').exists() or (p/'frames').exists()))


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result: raise ValueError('duplicate JSON key')
        result[key] = value
    return result


def records(path):
    with path.open('rb') as f:
        n = 0
        while True:
            line = f.readline(1024*1024+1)
            if not line: break
            n += 1
            if len(line)>1024*1024:
                while line and not line.endswith(b'\n'):
                    line=f.readline(1024*1024+1)
                yield n,None,'malformed_record'
                continue
            try:
                if len(line) > 1024*1024:
                    raise ValueError("oversize record")
                obj = json.loads(line, object_pairs_hook=unique_object, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
                if not isinstance(obj, dict):
                    raise ValueError('not object')
                yield n, obj, None
            except (ValueError, UnicodeError, RecursionError):
                yield n, None, 'malformed_record'


def frame_info(path):
    result = {'sha256': None, 'dhash': None, 'size': None, 'error': None}
    try:
        if not path.is_file():
            raise ValueError('missing_frame')
        if path.stat().st_size > MAX_BYTES:
            raise ValueError('oversize_frame')
        result['sha256'] = digest(path)
        with Image.open(path) as im:
            if im.format != 'PNG' or im.width * im.height > MAX_PIXELS or max(im.size)>8192:
                raise ValueError('invalid_frame_format_or_size')
            result['size'] = list(im.size)
            im.verify()
        with Image.open(path) as im:
            im.load()
            pixels = list(im.convert('L').resize((9,8)).getdata())
            result['dhash'] = f'{sum((pixels[y*9+x]>pixels[y*9+x+1]) << (y*8+x) for y in range(8) for x in range(8)):016x}'
    except (OSError, ValueError, Image.DecompressionBombError, SyntaxError) as e:
        result['error'] = str(e) if isinstance(e, ValueError) else 'corrupt_frame'
    return result
