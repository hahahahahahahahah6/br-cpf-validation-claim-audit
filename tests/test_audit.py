import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from br_cpf_validation_claim_audit.audit import audit, claims, evidence, prose

class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Brazilian CPF', 'Brazil CPF', 'BR CPF', 'CPF validation'):
            self.assertEqual(claims('We validate ' + subject), (True, False))
            self.assertEqual(claims('We do not check ' + subject), (False, True))
        self.assertEqual(claims(prose('```\nvalidate BR CPF\n```\n~~~\ncheck CPF\n~~~')), (False, False))
        self.assertEqual(claims('We validate tax identifier'), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.br.cpf\nstdnum.br.cpf.validate(x)', 'import stdnum.br.cpf as c\nc.is_valid(x)', 'from stdnum.br import cpf as c\nc.validate(x)', 'from stdnum.br.cpf import validate as v\nv(x)', 'validate_br_cpf(x)', 'is_valid_br_cpf(x)', 'check_br_cpf(x)', 'verify_br_cpf(x)', 'validate_brazilian_cpf(x)', 'validate_cpf(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.br.cpf import validate\nvalidate = other\nvalidate(x)', 'from stdnum.br import cpf as c\nc = other\nc.validate(x)', 'import stdnum.br.cnpj\nstdnum.br.cnpj.validate(x)', 'import stdnum.bg.vat as v\nv.validate(x)', 'from stdnum.br.cnpj import validate as validate_cpf\nvalidate_cpf(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Brazilian CPF.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.br.cpf import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'br_cpf_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-br-cpf-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Brazilian CPF.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.br.cpf import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-br-cpf-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run([sys.executable, '-m', 'br_cpf_validation_claim_audit', 'audit', str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'br_cpf_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))

@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.br import cpf as m
        for name in ('validate', 'is_valid', 'compact', 'format'):
            self.assertTrue(callable(getattr(m, name)))
        for name in ('calc_check_digits', 'calc_check_digit', 'checksum', 'info', 'split', 'mask'):
            self.assertFalse(hasattr(m, name))

    def test_valid_compact_and_format(self):
        from stdnum.br import cpf as m
        for value in ('529.982.247-25', '52998224725', ' 529 982 247 25 ',
                      '529-982-247-25', '529–982–247–25', '５２９９８２２４７２５'):
            self.assertEqual(m.validate(value), '52998224725')
            self.assertTrue(m.is_valid(value))
        for value, expected in (('111.444.777-35', '11144477735'),
                                ('123.456.789-09', '12345678909'),
                                ('390.533.447-05', '39053344705'),
                                ('00000000191', '00000000191'),
                                ('11111111111', '11111111111')):
            self.assertEqual(m.validate(value), expected)
            self.assertTrue(m.is_valid(value))
        for value, expected in (('abcdefghijk', 'abcdefghijk'), ('', ''),
                                ('529/982/247-25', '529/982/24725'),
                                (' =_\\ ', '=_\\')):
            self.assertEqual(m.compact(value), expected)
        for value, expected in (('52998224725', '529.982.247-25'), ('', '..-'),
                                ('abc', 'abc..-bc'), ('529982247', '529.982.2-47')):
            self.assertEqual(m.format(value), expected)

    def test_errors(self):
        from stdnum.br import cpf as m
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum
        for exc, values in ((InvalidChecksum, ('52998224726', '231.002.999-00', '12345678901')),
                            (InvalidFormat, ('00000000000', '', '=', 'abc', '390.533.447=05',
                                             '529_982_247_25', '529/982/247-25',
                                             'abcdefghijk', '5299822472A')),
                            (InvalidLength, ('5299822472', '529982247255', '123'))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(exc):
                        m.validate(value)
                    self.assertFalse(m.is_valid(value))
