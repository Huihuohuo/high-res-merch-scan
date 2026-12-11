import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('prepare', ROOT/'skills/restore-collectible-artwork/scripts/prepare_artwork.py')
PREPARE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PREPARE)


class Formats(unittest.TestCase):
    def test_five_formats_rectify_the_whole_object_and_keep_the_border(self):
        formats = json.loads((ROOT/'skills/restore-collectible-artwork/references/formats.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            # Contrasting color makes loss of the original frame visible in the test.
            picture = Image.new('RGB', (300, 400), 'pink')
            picture.paste('white', (30, 30, 270, 330))
            picture.save(folder/'source.png')
            for name, info in formats.items():
                with self.subTest(format=name):
                    config = {'format_id': name, 'object_type': info['category'],
                              'dimensions': {'width': info['size_mm'][0], 'height': info['size_mm'][1], 'unit': 'mm'}, 'source_size': [300, 400],
                              'quad': [[0, 0], [299, 0], [299, 399], [0, 399]],
                              'target': 'whole_object', 'pixels_per_mm': 4, 'corner_radius_px': 12}
                    geometry = folder/f'{name}.json'
                    geometry.write_text(json.dumps(config), encoding='utf-8')
                    PREPARE.prepare(SimpleNamespace(input=folder/'source.png', geometry=geometry,
                                                    out_dir=folder/name, allow_legacy_geometry=False))
                    with Image.open(folder/name/'reference.png') as output:
                        self.assertEqual(output.size, tuple(v*4 for v in info['size_mm']))
                        self.assertEqual(output.getpixel((output.width//2, output.height//2)), (255, 255, 255, 255))
                        self.assertEqual(output.getpixel((output.width//2, 2)), (255, 192, 203, 255))
                        self.assertEqual(output.getpixel((0, 0))[3], 0)

    def test_preset_sizes_and_custom_picture_mask_rule(self):
        for format_id, dimensions, pixels in [
            ('instax-mini', (54, 86), (1080, 1720)),
            ('instax-sq', (72, 86), (1440, 1720)),
            ('instax-wide', (108, 86), (2160, 1720)),
        ]:
            with self.subTest(format=format_id):
                size, metadata = PREPARE.output_size({
                    'format_id': format_id, 'object_type': 'Instax',
                    'dimensions': {'width': dimensions[0], 'height': dimensions[1], 'unit': 'mm'},
                })
                self.assertEqual(size, pixels)
                self.assertEqual(metadata['target'], 'whole_object')
        with self.assertRaisesRegex(ValueError, 'does not match'):
            PREPARE.output_size({'format_id': 'photocard-standard', 'object_type': 'card', 'dimensions': {'width': 54, 'height': 85, 'unit': 'mm'}, 'output_size': [540, 860]})
        with self.assertRaisesRegex(ValueError, 'dimensions differ'):
            PREPARE.output_size({'format_id': 'instax-mini', 'object_type': 'Instax Mini', 'dimensions': {'width': 46, 'height': 62, 'unit': 'mm'}})
        with self.assertRaisesRegex(ValueError, 'picture only'):
            PREPARE.output_size({'format_id': 'custom', 'object_type': '照片窗口', 'dimensions': {'width': 46, 'height': 62, 'unit': 'mm'}, 'target': 'picture_only', 'corner_radius_px': 5})
