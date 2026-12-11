"""Optional color adjustment after delivering a checked initial PNG. No model calls."""
import argparse
import base64
import hashlib
import html
import io
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

LIMITS = {'brightness': 100, 'contrast': 100, 'saturation': 100, 'temperature': 100, 'hue': 180}


def settings(values=None):
    values = {} if values is None else values
    if not isinstance(values, dict) or set(values) - LIMITS.keys():
        raise ValueError('Settings must be an object containing only brightness/contrast/saturation/temperature/hue')
    result = {}
    for key, limit in LIMITS.items():
        value = values.get(key, 0)
        if type(value) not in (float, int) or not math.isfinite(value) or abs(value) > limit:
            raise ValueError(f'{key} must be a finite number between {-limit} and {limit}')
        result[key] = value
    return result


def hue_matrix(degrees):
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return [[.213+c*.787-s*.213, .715-c*.715-s*.715, .072-c*.072+s*.928],
            [.213-c*.213+s*.143, .715+c*.285+s*.140, .072-c*.072-s*.283],
            [.213-c*.213-s*.787, .715-c*.715+s*.715, .072+c*.928+s*.072]]


def adjust(source, values=None):
    p = settings(values)
    if source.dtype != np.uint8 or source.ndim != 3 or source.shape[2] != 4:
        raise ValueError('Expected uint8 RGBA image')
    result = source.copy()
    if not any(p.values()):
        return result
    brightness, contrast = p['brightness']/100*46, 2**(p['contrast']/100)
    saturation, warmth = 1+p['saturation']/100, p['temperature']/100*.22
    matrix = hue_matrix(p['hue'])
    # Work in row tiles to avoid large floating-point allocations on big masters.
    for y in range(0, source.shape[0], 128):
        raw = source[y:y+128]
        r, g, b = (raw[:, :, i].astype(float) for i in range(3))
        r *= 1+warmth
        b *= 1-warmth
        light = .2126*r+.7152*g+.0722*b
        channels = [light+(channel-light)*saturation for channel in (r, g, b)]
        if p['hue']:
            channels = [row[0]*channels[0]+row[1]*channels[1]+row[2]*channels[2] for row in matrix]
        for i, channel in enumerate(channels):
            values = np.rint(np.clip((channel-128)*contrast+128+brightness, 0, 255)).astype(np.uint8)
            result[y:y+128, :, i] = np.where(raw[:, :, 3] == 0, raw[:, :, i], values)
    return result


def load_master(path):
    path = Path(path).resolve()
    data = path.read_bytes()
    with Image.open(path) as image:
        if image.format != 'PNG':
            raise ValueError('Use the restored initial PNG, not a new source photograph')
        if image.width > 4096 or image.height > 4096:
            raise ValueError('Master exceeds the current 4096px-per-edge limit')
        pixels = np.array(image.convert('RGBA'))
    return path, data, pixels, hashlib.sha256(data).hexdigest()


def export(master, output, values=None, expected_sha=None):
    path, data, pixels, digest = load_master(master)
    output = Path(output).resolve()
    record = output.with_suffix('.adjustments.json')
    p = settings(values)
    if expected_sha and expected_sha != digest:
        raise ValueError('Settings belong to a different master; choose the original matching PNG')
    if output.suffix.lower() != '.png':
        raise ValueError('Output must have a .png extension')
    if output == path or output.exists() or record.exists():
        raise FileExistsError('Use new output paths; never overwrite the master or an existing adjustment')
    output.parent.mkdir(parents=True, exist_ok=True)
    adjusted = adjust(pixels, p)
    with output.open('xb') as stream:
        if not any(p.values()):
            stream.write(data)
        else:
            Image.fromarray(adjusted).save(stream, format='PNG')
    report = {'stage': 'optional_color_adjustment', 'master_sha256': digest, 'settings': p,
              'size': [pixels.shape[1], pixels.shape[0]], 'alpha_preserved': bool(np.array_equal(pixels[:, :, 3], adjusted[:, :, 3])),
              'generation_calls': 0, 'output': output.name}
    with record.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
    return report


def webp_preview(image):
    buffer = io.BytesIO()
    image.save(buffer, format='WEBP', quality=92, alpha_quality=100, method=6)
    return {'width': image.width, 'height': image.height, 'mime': 'image/webp',
            'data': base64.b64encode(buffer.getvalue()).decode('ascii')}


def source_copy(path, max_edge=1600, quality=86):
    with Image.open(path) as image:
        oriented = ImageOps.exif_transpose(image)
        original_size = list(oriented.size)
        if 'A' in oriented.getbands() or 'transparency' in oriented.info:
            rgba = oriented.convert('RGBA')
            copy = Image.new('RGB', rgba.size, 'white')
            copy.paste(rgba, mask=rgba.getchannel('A'))
        else:
            copy = oriented.convert('RGB')
    copy.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    copy.save(buffer, format='JPEG', quality=quality, optimize=True, progressive=True)
    return original_size, {'mime': 'image/jpeg', 'name': path.stem + '_原图副本.jpg',
                           'size': list(copy.size), 'data': base64.b64encode(buffer.getvalue()).decode('ascii')}


def preview(master, out_dir, source=None, reference=None):
    path, data, pixels, digest = load_master(master)
    out = Path(out_dir).resolve()
    if out.exists() or out.is_symlink():
        raise FileExistsError('Preview output folder must be new')
    assets = Path(__file__).resolve().parents[1]/'assets'
    if bool(source) != bool(reference):
        raise ValueError('Provide both original --source and prepared --reference for comparison')
    small = Image.fromarray(pixels)
    small.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
    payload = {'width': pixels.shape[1], 'height': pixels.shape[0], 'sha256': digest,
               'png': base64.b64encode(data).decode('ascii'),
               'preview': webp_preview(small),
               'source': None}
    if source:
        source, reference = Path(source).resolve(), Path(reference).resolve()
        original = source.read_bytes()
        source_sha = hashlib.sha256(original).hexdigest()
        report = json.loads(reference.with_name('report.json').read_text(encoding='utf-8'))
        if report.get('operation') != 'prepare' or report.get('source_sha256') != source_sha:
            raise ValueError('Reference must come from prepare for this exact original source')
        with Image.open(reference) as image:
            ref = image.convert('RGBA')
            if ref.size != (pixels.shape[1], pixels.shape[0]) or not np.array_equal(np.array(ref)[:, :, 3], pixels[:, :, 3]):
                raise ValueError('Reference and master must have matching size and alpha; align before preview')
            ref = ref.resize(small.size, Image.Resampling.LANCZOS)
        source_size, copy = source_copy(source)
        payload['source'] = {'sha256': source_sha, 'original_size': source_size, 'copy': copy,
                             'reference_sha256': hashlib.sha256(reference.read_bytes()).hexdigest(),
                             'preview': webp_preview(ref)}
    page = (assets/'adjustment.html').read_text(encoding='utf-8')
    page = page.replace('__ARTWORK_PAYLOAD__', json.dumps(payload).replace('<', '\\u003c'))
    page = page.replace('__ARTWORK_CORE__', (assets/'adjustment-core.js').read_text(encoding='utf-8'))
    page = page.replace('__ARTWORK_UI__', (assets/'adjustment-ui.js').read_text(encoding='utf-8'))
    out.mkdir(parents=True, exist_ok=False)
    (out/'index.html').write_text(page, encoding='utf-8')
    (out/'initial.png').write_bytes(data)
    result = {'preview': str(out/'index.html'), 'initial': str(out/'initial.png'), 'master_sha256': digest,
              'preview_size': list(small.size), 'export_size': [pixels.shape[1], pixels.shape[0]],
              'html_bytes': (out/'index.html').stat().st_size,
              'source_sha256': payload['source']['sha256'] if source else None,
              'reference_sha256': payload['source']['reference_sha256'] if source else None}
    (out/'preview-report.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('apply')
    p.add_argument('--master', required=True)
    p.add_argument('--output', required=True)
    p.add_argument('--settings', help='JSON parameters or settings exported from the preview')
    for key in LIMITS:
        p.add_argument('--'+key, type=float)
    p = sub.add_parser('preview')
    p.add_argument('--master', required=True)
    p.add_argument('--out-dir', required=True)
    p.add_argument('--source', help='Original untouched photo A')
    p.add_argument('--reference', help='Prepared A reference.png with adjacent report.json')
    args = parser.parse_args()
    try:
        if args.command == 'preview':
            result = preview(args.master, args.out_dir, args.source, args.reference)
        else:
            document = json.loads(Path(args.settings).read_text(encoding='utf-8')) if args.settings else {}
            if not isinstance(document, dict):
                raise ValueError('Settings JSON must be an object')
            values = dict(document.get('settings', document))
            values.update({key: getattr(args, key) for key in LIMITS if getattr(args, key) is not None})
            result = export(args.master, args.output, values, document.get('master_sha256'))
        print(json.dumps(result, ensure_ascii=False))
    except (ValueError, OSError, TypeError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
