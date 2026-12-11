"""Targeted intake gates and comparison provenance/full-resolution export checks."""
import base64
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
import numpy as np
from PIL import Image
from test_custom_and_adjustments import COLOR, ROOT, load

INTAKE = load('intake_artwork')


class Intake(unittest.TestCase):
    def test_missing_photo_has_brief_guidance(self):
        result = INTAKE.inspect({})
        self.assertEqual(result['state'], 'needs_photo')
        for word in ('卡套', '平放', '平行', '光线', '反光'):
            self.assertIn(word, result['message'])

    def test_known_spec_no_question_and_explicit_size_wins(self):
        geo, question = INTAKE.resolve({'specification': '三寸小卡'})
        self.assertIsNone(question)
        self.assertEqual(geo['dimensions'], {'width': 54, 'height': 85, 'unit': 'mm'})
        geo, _ = INTAKE.resolve({'specification': '三寸小卡', 'dimensions': {'width': 54, 'height': 86, 'unit': 'mm'}, 'target': 'whole_object'})
        self.assertEqual(geo['format_id'], 'custom')
        self.assertEqual(geo['dimensions']['height'], 86)
        self.assertIsNone(INTAKE.resolve({'object_type': '小卡'})[0])
        self.assertIsNone(INTAKE.resolve({'specification':'Instax Mini','target':'picture_only'})[0])
        mini, question = INTAKE.resolve({'specification':'Instax Mini'})
        self.assertIsNone(question)
        self.assertEqual(mini['target'], 'whole_object')
        self.assertEqual(mini['dimensions'], {'width': 54, 'height': 86, 'unit': 'mm'})

    def test_actual_review_required_and_blocking_or_unknown_never_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)/'photo.jpg'
            Image.new('RGB', (500, 600), 'tan').save(source)
            request = {'specification':'三寸小卡'}
            self.assertEqual(INTAKE.inspect(request, source)['state'], 'needs_visual_review')
            review = {'reviewed':True, 'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
                      'checks':dict.fromkeys(INTAKE.CHECKS,'clear')}
            self.assertEqual(INTAKE.inspect(request, source, review)['state'], 'ready')
            for check in INTAKE.CHECKS:
                for severity, state in [('blocking','retake'), ('unknown','needs_visual_review'), ('minor','ready')]:
                    case = {**review, 'checks':{**review['checks'],check:severity}}
                    self.assertEqual(INTAKE.inspect(request, source, case)['state'], state)
            with self.assertRaisesRegex(ValueError,'another source'):
                INTAKE.inspect(request, source, {**review,'source_sha256':'wrong'})
            with self.assertRaises(ValueError):
                INTAKE.inspect(request, source, {**review,'checks':{}})


class Comparison(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.source = self.folder/'source.png'
        self.ref = self.folder/'reference.png'
        self.master = self.folder/'master.png'
        # Larger than the UI preview; alpha and RGB exercise the full export path.
        self.pixels = np.random.default_rng(42).integers(0,256,(1300,700,4),dtype=np.uint8)
        self.pixels[:,:,3] = 255; self.pixels[:10,:,3] = 0; self.pixels[10,:,3] = 128
        Image.fromarray(self.pixels).save(self.master)
        Image.fromarray(self.pixels).save(self.source)
        Image.fromarray(self.pixels).save(self.ref)
        self.report = {'operation':'prepare','source_sha256':hashlib.sha256(self.source.read_bytes()).hexdigest()}
        (self.folder/'report.json').write_text(json.dumps(self.report))
        self.hashes = {p:hashlib.sha256(p.read_bytes()).hexdigest() for p in (self.source,self.ref,self.master)}

    def tearDown(self):
        for p, digest in self.hashes.items():
            # Rejection tests may deliberately replace reference/source; check the master everywhere.
            if p == self.master:
                self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),digest)
        self.tmp.cleanup()

    def test_reference_provenance_dimensions_and_alpha_gates(self):
        with self.assertRaises(ValueError):
            COLOR.preview(self.master, self.folder/'bad', self.source)
        with self.assertRaises(FileNotFoundError):
            COLOR.preview(self.master,self.folder/'bad',self.source,self.folder/'missing.png')
        (self.folder/'report.json').write_text(json.dumps({**self.report,'source_sha256':'wrong'}))
        with self.assertRaisesRegex(ValueError,'exact original'):
            COLOR.preview(self.master,self.folder/'bad',self.source,self.ref)
        (self.folder/'report.json').write_text(json.dumps(self.report))
        for image in (Image.new('RGBA',(100,100)), Image.new('RGBA',(700,1300),'white')):
            image.save(self.ref)
            with self.assertRaisesRegex(ValueError,'matching size and alpha'):
                COLOR.preview(self.master,self.folder/'bad',self.source,self.ref)
        self.assertFalse((self.folder/'bad').exists())

    @unittest.skipUnless(shutil.which('node'),'Node required for shipped UI handler test')
    def test_full_source_comparison_downsampled_preview_full_export(self):
        result = COLOR.preview(self.master,self.folder/'page',self.source,self.ref)
        self.assertLess(max(result['preview_size']),max(result['export_size']))
        page = Path(result['preview']).read_text()
        payload = json.loads(re.search(r'<script id="artwork-data" type="application/json">(.*?)</script>',page).group(1))
        with Image.open(io.BytesIO(base64.b64decode(payload['source']['copy']['data']))) as copy:
            self.assertEqual(copy.format, 'JPEG')
            self.assertLessEqual(max(copy.size), 1600)
        self.assertEqual(payload['source']['sha256'], hashlib.sha256(self.source.read_bytes()).hexdigest())
        run = subprocess.run(['node',str(ROOT/'tests/preview-interaction.cjs'),result['preview'],
                              str(self.folder/'out.png'),str(self.folder/'small.bin')],capture_output=True,text=True)
        self.assertEqual(run.returncode,0,run.stderr)
        with Image.open(self.folder/'out.png') as image:
            np.testing.assert_array_equal(np.array(image),COLOR.adjust(self.pixels,{'brightness':35}))
        for p,digest in self.hashes.items():
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),digest)

    def test_filename_cannot_close_payload_script(self):
        # '<' is allowed in a Unix filename; JSON must be escaped in HTML.
        unsafe = self.folder/'<img onerror=alert(1)>.png'
        unsafe.write_bytes(self.source.read_bytes())
        result = COLOR.preview(self.master,self.folder/'page',unsafe,self.ref)
        self.assertNotIn('<img onerror',Path(result['preview']).read_text())
