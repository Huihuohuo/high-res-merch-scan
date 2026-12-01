"""Build a portable skill ZIP containing only runtime skill resources."""
import argparse
import json
from pathlib import Path
import zipfile

root = Path(__file__).resolve().parents[1]
skill = root / 'skills/restore-collectible-artwork'
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output', type=Path, default=root / 'dist/restore-collectible-artwork-skill-local.zip')
parser.add_argument('--target', choices=['generic', 'workbuddy'], default='generic')
args = parser.parse_args()
destination = args.output.resolve()
if destination.exists():
    raise SystemExit('Output exists; choose a new --output path to preserve previous packages')
destination.parent.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(destination, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
    for path in sorted(skill.rglob('*')):
        if path.is_file() and '__pycache__' not in path.parts and (path.name == 'LICENSE' or path.suffix in {'.md', '.py', '.txt', '.json', '.yaml', '.js', '.html'}):
            if args.target == 'workbuddy' and path == skill/'SKILL.md':
                version = json.loads((root/'release.json').read_text())['tag'].removeprefix('v')
                metadata = {'version': version, 'display_name': '周边高清扫图',
                            'display_name_en': 'Collectible Artwork Restoration',
                            'description_zh': '从小卡、明信片、拍立得及平面周边实拍还原 PNG，附可选对比调色页。依赖宿主源图编辑与文件处理能力，需实际内容复核。',
                            'description_en': 'Restore flat collectible photographs to PNG with optional offline comparison and color controls. Requires host image editing, file tools and visual review.'}
                frontmatter = '\n'.join(key + ': ' + json.dumps(value, ensure_ascii=False) for key, value in metadata.items())
                content = path.read_text(encoding='utf-8').replace('---\n', '---\n' + frontmatter + '\n', 1)
                archive.writestr(str(path.relative_to(skill.parent)), content)
            else:
                archive.write(path, path.relative_to(skill.parent))
print(destination)
