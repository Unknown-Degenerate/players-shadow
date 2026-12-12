import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from shadow import adapter
from shadow.dataset import adapter_mapping
from shadow.probe import probe_adapter


class ProbeTests(unittest.TestCase):
    def test_matrix(self):
        report = probe_adapter()
        self.assertEqual((report['cases'], report['simulated_keys']), (340, 12))
        self.assertFalse(report['promotion_ready'])
        self.assertFalse(report['live_verified'])

    def test_wrong_key(self):
        with patch.object(adapter, 'KEYS', {**adapter.KEYS, 0:'Down'}):
            with self.assertRaisesRegex(ValueError, 'dispatch mismatch'):
                probe_adapter()

    def test_invalid_static_maps(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'adapter.py'
            for expr in ["{False:'UP'}", "{0:'UP',0:'DOWN'}", "{}",
                         "MappingProxyType(make_map())", "{0:'UP'}\nACTION_MAP={0:'UP'}"]:
                path.write_text('ACTION_MAP='+expr)
                with self.assertRaises(ValueError):
                    adapter_mapping(path)

    def test_unverified_profiles(self):
        for flag in (None, 1, 'true', False):
            self.assertEqual(sum(adapter.movement_mask('GAMEPLAY', diagonal_profile_verified=flag)), 4)
