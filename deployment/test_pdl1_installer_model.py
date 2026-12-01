"""The native and Docker installers accept the current flat-5 PD-L1 model."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
CURRENT = '682d05676e1791ad10cf030ed69ba66d3fbad3456dd9558c9e6cb32b09cbb106'
LEGACY = 'd3798d11b434814362f75baab62c1d0ae2633f79dbaaac7b28618be0af751cb3'


class PDL1InstallerTests(unittest.TestCase):
    def test_both_modes_use_identical_flat5_manifest(self):
        manifests = [json.loads((ROOT / mode / 'model-checksums.json').read_text()) for mode in ('native', 'host')]
        self.assertEqual(*manifests)
        model = next(m for m in manifests[0] if m['filename'] == 'PDL1_ST_CPS_detection.pt')
        self.assertEqual(model['sha256'], CURRENT)
        self.assertEqual(model['architecture'], 'pdl1_flat_5class')
        self.assertEqual(model['num_classes'], 5)

    def test_current_accepted_old_or_missing_model_rejected_without_modification(self):
        for mode in ('native', 'host'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                spec = importlib.util.spec_from_file_location('installer_' + mode, ROOT / mode / 'install.py')
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                manifest = json.loads((ROOT / mode / 'model-checksums.json').read_text())
                target = Path(directory)
                for model in manifest:
                    (target / model['filename']).write_bytes(b'unchanged test file')
                checksums = {m['filename']: m['sha256'] for m in manifest}
                with patch.object(module, 'sha', side_effect=lambda p: checksums[p.name]):
                    module.models({'paths': {'models': str(target)}})
                    checksums['PDL1_ST_CPS_detection.pt'] = LEGACY
                    with self.assertRaisesRegex(ValueError, 'current 5-class model'):
                        module.models({'paths': {'models': str(target)}})
                    self.assertEqual((target / 'PDL1_ST_CPS_detection.pt').read_bytes(), b'unchanged test file')
                    (target / 'PDL1_ST_CPS_detection.pt').unlink()
                    with self.assertRaisesRegex(ValueError, 'current 5-class model'):
                        module.models({'paths': {'models': str(target)}})


if __name__ == '__main__':
    unittest.main()
