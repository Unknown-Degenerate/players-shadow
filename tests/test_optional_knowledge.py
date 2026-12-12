import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from shadow.cli import main
from shadow.export_knowledge import run
from shadow.perception import bridge

class OptionalKnowledge(unittest.TestCase):
    def test_cli_omission(self):
        with patch('shadow.extract.run',return_value={'errors':[]}) as call:
            self.assertEqual(main(['extract','--sessions','s','--adapter','a','--out','o']),0)
            call.assert_called_once_with('s',None,'a','o',None)
    def test_unknown_fields(self):
        state=bridge({'screen_type':'UNKNOWN'},1)
        for key in ('content_hash','tick','grid','player','examine_cache','ts'):
            self.assertIsNone(state[key])
    def test_legacy_only_export_refused(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'source'; root.mkdir(); legacy=root/'knowledge.json'; legacy.write_text('{"tileset_map":[],"entities":{},"item_effects":{}}')
            before=legacy.read_bytes(); out=Path(d)/'out'
            with self.assertRaisesRegex(ValueError,'legacy JSON alone'): run(root,out)
            self.assertFalse(out.exists()); self.assertEqual(legacy.read_bytes(),before)
    def test_real_pilot_manifest(self):
        root=Path(__file__).resolve().parents[1]/'reports/pilot_no_knowledge'
        if not root.exists(): self.skipTest('external pilot_no_knowledge fixture absent')
        m=json.loads((root/'extraction.json').read_text())
        self.assertIs(m['knowledge_available'],False); self.assertIs(m['knowledge_enrichment_enabled'],False); self.assertIsNone(m['knowledge']); self.assertEqual(m['errors'],[])
        rows=[json.loads(x) for x in (root/'states.jsonl').read_text().splitlines()]
        self.assertEqual(len(rows),m['rows']); self.assertTrue(any(r['state']['grid'] is not None for r in rows))
        for r in rows: self.assertIsNone(r['state']['content_hash'])
