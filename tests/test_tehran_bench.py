# SPDX-License-Identifier: MIT
"""Exercise the published CPU trials, training boundary, and immutable image splits."""
import copy
import json
import unittest

from scripts import tehran_bench as bench
from scripts import tehran_calibrate as cal
from scripts import tehran_cases as cases
from scripts import tehran_predict as predict
from PIL import Image
from io import BytesIO


class TehranBench(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(cases.CASES.read_bytes())
        cls.directory = cal.DATA / 'tehran-vlm'

    def test_blind_inputs(self):
        for task, sizes in [('pavement', [15, 7, 12]), ('crack', [40, 10, 20])]:
            rows = self.data[task]
            for attr in ('image', 'id', 'pixels'):
                self.assertEqual(len({r[attr] for r in rows}), sum(sizes))
            for part, size in zip(cal.SPLITS, sizes, strict=True):
                group = [r for r in rows if r['split'] == part]
                self.assertEqual(len(group), size)
                self.assertEqual({r['label'] for r in group}, {0, 1})
                if task == 'crack':
                    self.assertEqual(sum(r['label'] for r in group), size//2)
                    for r in group:
                        self.assertEqual(cases.masks.split_for(r['image']), part)
                        self.assertTrue(r['annotated'] >= 96 if r['label'] else r['annotated'] == 0)
        reports = json.loads((self.directory/'2b-pavement.json').read_bytes())['rows']
        for (row, png), raw in zip(cases.inputs('pavement', self.data), reports, strict=True):
            self.assertEqual(cases.digest(png), raw['sha256'])
            body = bench.request(png, 'pavement')
            self.assertNotIn(row['image'], json.dumps(body))
            self.assertEqual(body['messages'][0]['content'][1]['text'], cases.PROMPTS['pavement'])

    def test_public_heads_recompute_and_generalize_without_leakage(self):
        public = json.loads((cal.DATA/'tehran-models.json').read_bytes())
        refit = cal.build(self.directory)
        self.assertEqual([m['model'] for m in public['models']], ['2b','4b','8b','12b','20b'])
        for model, check in zip(public['models'], refit['models'], strict=True):
            for task in cases.PROMPTS:
                a, b = model[task], check[task]
                for x, y in zip(a['coef'], b['coef'], strict=True):
                    self.assertAlmostEqual(x, y, places=7)
                self.assertEqual({**a, 'coef': b['coef']}, b)
                for part in a['splits'].values():
                    low, high = part['omitOneF1']
                    self.assertLessEqual(low, part['head']['f1'])
                    self.assertLessEqual(part['head']['f1'], high)
                    for kind in ('raw', 'head'):
                        m = part[kind]
                        self.assertEqual(m['tp']+m['fn'], part['positive'])
                        self.assertEqual(sum(m[k] for k in ('tp','fp','tn','fn')), part['n'])
                # Perturb held-out labels. Neither the coefficients nor tuning should change.
                raw = json.loads((self.directory/f"{model['model']}-{task}.json").read_bytes())
                flipped = [dict(r, label=1-r['label']) if r['split']=='test' else r for r in self.data[task]]
                other = cal.calibrate(raw['rows'], flipped)
                self.assertEqual((b['l2'], b['coef']), (other['l2'], other['coef']))
                self.assertEqual(b['splits']['tune'], other['splits']['tune'])

    def test_protocol_rejects_tampering(self):
        original = json.loads((self.directory/'2b-crack.json').read_bytes())
        for mutation in ('order', 'weights', 'nan', 'missing', 'prompt', 'duplicate', 'additional'):
            report = copy.deepcopy(original)
            rows = report['rows']
            if mutation == 'order':
                rows.reverse()
            elif mutation == 'weights':
                report['digests'][0] = '0'*64
            elif mutation == 'nan':
                rows[0]['scores'][0] = float('nan')
            elif mutation == 'missing':
                rows.pop()
            elif mutation == 'prompt':
                report['prompt'] = '0'*64
            elif mutation == 'duplicate':
                rows[0]['sha256'] = rows[1]['sha256']
            elif mutation == 'additional':
                rows[0]['extra'] = 'do not accept additional generated content'
            with self.assertRaises(ValueError, msg=mutation):
                cal.verify(report, '2b', 'crack', self.data)

    def test_apply_heads_to_blind_trials(self):
        rows = json.loads((self.directory/'2b-crack.json').read_bytes())['rows']
        report = json.loads((cal.DATA/'tehran-models.json').read_bytes())['models'][0]['crack']
        results = [predict.classify('2b', 'crack', r['digit'], r['scores']) for r in rows]
        self.assertFalse(any(r['field_verified'] for r in results))
        self.assertTrue(all(r['requires_review'] for r in results))
        self.assertEqual(sum(r['positive'] for r in results),
                         sum(c['head']['tp']+c['head']['fp'] for c in report['splits'].values()))
        image = (cases.ROOT/'web/public/evidence/34822675.webp').read_bytes()
        with self.assertRaises(ValueError):
            predict.select_crop(image, 'pavement', [0, 0])
        for xy in [None, [-1, 0], [201, 0], [0, 321]]:
            with self.assertRaises(ValueError):
                predict.select_crop(image, 'crack', xy)
        with Image.open(BytesIO(predict.select_crop(image, 'crack', [160, 320]))) as patch:
            self.assertEqual(patch.size, (160,160))
            self.assertFalse(patch.info)

    def test_digit_only(self):
        for token in ('', '10', 'x'):
            with self.assertRaises(ValueError):
                bench.vector({'choices':[{'message':{'content': token}}]})
        top = [{'token': d, 'logprob': -1} for d in ('1','9','!')]
        response = {'choices':[{'message':{'content':'9'},'logprobs':{
            'content':[{'token':'9','top_logprobs':top}]}}]}
        self.assertEqual(bench.vector(response), (9, [0.,.5,0.,0.,0.,0.,0.,0.,0.,.5]))
