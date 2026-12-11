"""Record photo review and resolve familiar sizes. No image recognition or network calls."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
FORMATS = json.loads((ROOT/'references/formats.json').read_text(encoding='utf-8'))
ALIASES = {
    '三寸小卡': 'photocard-standard', '标准三寸': 'photocard-standard', '标准三寸小卡': 'photocard-standard',
    '大三寸': 'photocard-large', '大三寸小卡': 'photocard-large',
    'instaxmini': 'instax-mini', '富士mini': 'instax-mini',
    'instaxsquare': 'instax-sq', 'instaxsq': 'instax-sq', '富士square': 'instax-sq',
    'instaxwide': 'instax-wide', '富士wide': 'instax-wide',
}
CHECKS = ('glare', 'sleeve', 'distortion', 'blur', 'cutoff', 'curvature')


def resolve(request):
    """AI supplies already-known facts, including exact specifications it has looked up."""
    label = str(request.get('specification', '')).strip().lower().replace(' ', '')
    preset = ALIASES.get(label, label if label in FORMATS else None)
    obj = request.get('object_type') or (FORMATS[preset]['label'] if preset else None)
    dimensions = request.get('dimensions')
    if not obj:
        return None, '这是什么周边？知道规格的话一起告诉我就好。'
    if dimensions:
        target = request.get('target')
        if not target:
            return None, '这个尺寸是整件周边，还是只取里面的照片画面？'
        geometry = {'format_id': 'custom', 'object_type': obj, 'dimensions': dimensions, 'target': target}
        basis = request.get('dimension_source', '用户提供的尺寸')
    elif preset:
        p = FORMATS[preset]
        target = 'picture_only' if p['target'] == 'picture_only' else 'whole_object'
        if request.get('target', target) != target:
            return None, '这个预设用于整件周边；只取内部画面时，请提供该区域的宽高和单位。'
        width, height = p['size_mm']
        geometry = {'format_id': preset, 'object_type': obj, 'target': target,
                    'dimensions': {'width': width, 'height': height, 'unit': 'mm'}}
        basis = '项目常见规格' if preset.startswith('photocard') else p['source']
    else:
        return None, '还不能确定这个规格。先查对应型号；查不到时再请用户提供宽高和单位。'
    spec = importlib.util.spec_from_file_location('intake_prepare', ROOT/'scripts/prepare_artwork.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.output_size(geometry)  # Keep existing unit/range/aspect safeguards.
    return {**geometry, 'dimension_source': basis}, None


def inspect(request, source=None, review=None):
    if not source:
        return {'state': 'needs_photo', 'message': '请发一张周边照片，告诉我它是什么、属于什么规格（如三寸小卡）。取下卡套或卡膜，平放拍摄，镜头与周边平行，光线均匀，避开反光。'}
    source = Path(source).resolve()
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    with Image.open(source) as image:
        size = list(ImageOps.exif_transpose(image).size)
        image.load()
    result = {'source_sha256': digest, 'source_size': size}
    if not isinstance(review, dict) or review.get('reviewed') is not True:
        return {**result, 'state': 'needs_visual_review', 'message': '先查看这张照片，检查反光、卡套、变形、模糊、裁边和书页弯曲。'}
    if review.get('source_sha256') != digest:
        raise ValueError('Photo review belongs to another source; inspect this exact photo')
    checks = review.get('checks', {})
    if set(checks) != set(CHECKS) or any(value not in {'clear', 'minor', 'blocking', 'unknown'} for value in checks.values()):
        raise ValueError('Review must explicitly cover all six checks with clear/minor/blocking/unknown')
    if 'blocking' in checks.values():
        return {**result, 'state': 'retake', 'issues': [key for key in CHECKS if checks[key] == 'blocking'],
                'message': review.get('message') or '这张有影响还原的遮挡、反光或变形，请调整拍摄后再发一张。'}
    if 'unknown' in checks.values():
        return {**result, 'state': 'needs_visual_review', 'message': '还有看不清的地方，先放大检查，必要时请用户补拍。'}
    geometry, message = resolve(request)
    return {**result, 'state': 'ready' if geometry else 'needs_information',
            'geometry': geometry, 'message': message, 'minor_issues': [key for key in CHECKS if checks[key] == 'minor']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--request', type=Path, required=True, help='Known object/specification/dimensions JSON')
    parser.add_argument('--source', type=Path)
    parser.add_argument('--review', type=Path, help='AI visual review of this exact source')
    args = parser.parse_args()
    try:
        result = inspect(json.loads(args.request.read_text(encoding='utf-8')), args.source,
                         json.loads(args.review.read_text(encoding='utf-8')) if args.review else None)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, TypeError) as error:
        parser.exit(2, str(error) + '\n')


if __name__ == '__main__':
    main()
