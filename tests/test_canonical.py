import unittest,tempfile,shutil,json
from pathlib import Path
from shadow.provenance import inspect_knowledge
from shadow.knowledge import inspect
ROOT=Path(__file__).resolve().parents[1]/'evidence/canonical'
class Canonical(unittest.TestCase):
    def setUp(self):
        fixture = (ROOT.parents[1]/'reports/pilot_canonical'
                   if self._testMethodName == 'test_pilot_provenance' else ROOT)
        if not fixture.exists():
            self.skipTest(f'external fixture absent: {fixture.name}')

    def test_real_bundle(self):
        r=inspect_knowledge(ROOT); self.assertTrue(r['verified'],r); self.assertEqual(r['computed_counts']['glyphs'],101)
    def test_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'bundle'; shutil.copytree(ROOT,p); (p/'briefing.md').write_text('tampered'); self.assertFalse(inspect_knowledge(p)['verified'])
    def test_aggregate_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'bundle'; shutil.copytree(ROOT,p); m=p/'MANIFEST.json'; obj=json.loads(m.read_text()); obj['content_hash']='0'*64; m.write_text(json.dumps(obj)); self.assertIn('aggregate hash mismatch',inspect_knowledge(p)['errors'])
    def test_seed_comparison(self):
        seed=ROOT.parent/'adapter_glyph_seed.json'; r=inspect(ROOT,seed); self.assertTrue(r['canonical_verified']); self.assertEqual(r['matching_masks'],91); self.assertEqual(r['conflicts'],[]); self.assertEqual(r['unverified_new_masks'],10)
    def test_pilot_provenance(self):
        p=ROOT.parents[1]/'reports/pilot_canonical'; m=json.loads((p/'extraction.json').read_text()); self.assertTrue(m['knowledge']['canonical_verified']); self.assertFalse(m['knowledge_enrichment_enabled']); self.assertEqual(m['errors'],[])
        for line in (p/'states.jsonl').read_text().splitlines(): self.assertIsNone(json.loads(line)['state']['content_hash'])
