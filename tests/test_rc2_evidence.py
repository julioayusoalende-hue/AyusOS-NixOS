"""RC2 evidence must attest newly tested images, never recycle an RC1 approval."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from verify_testing import verify
from update_system import RC3_TESTS, RC3_XFCE_TESTS

BASE_TESTS = ('uefi', 'luks2', 'rollback', 'two-disks', 'recovery-keep',
              'recovery-erase', 'resume', 'offline', 'bazaar', 'office')
COMMON_RC2 = ('chromium-theme', 'auto-update', 'notification', 'external-backup')
KDE_RC2 = ('plasma-panel', 'plasma-animations', 'dolphin-defaults')


class RC2EvidenceTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.private = self.root / 'lab-key.pem'
        self.public = self.root / 'lab-public.pem'
        subprocess.run(['openssl', 'genpkey', '-algorithm', 'RSA', '-out', self.private],
                       stderr=subprocess.PIPE, check=True)
        subprocess.run(['openssl', 'pkey', '-in', self.private, '-pubout', '-out', self.public],
                       check=True)
        lock = (ROOT / 'flake.lock').read_bytes()
        managed = (ROOT / 'config/managed-packages.json').read_bytes()
        h = hashlib.sha256(managed).hexdigest()
        self.release = dict(issuedAt=int(time.time()) - 10, expiresAt=int(time.time()) + 600,
                            managed=dict(packages=json.loads(managed), previousSha256=h, sha256=h),
                            channel='RC2-TESTING', approved=True, commit='a'*40, sequence=2,
                            previous='d'*40, nixpkgs=json.loads(lock)['nodes']['nixpkgs']['locked'],
                            images={})
        (self.root / 'evidence').mkdir()
        self.proof = hashlib.sha256(b'lab report').hexdigest()
        (self.root / 'evidence' / self.proof).write_bytes(b'lab report')
        for de in ('kde', 'xfce'):
            folder = self.root / ('ayusos-RC2-TESTING-' + de)
            folder.mkdir()
            (folder / ('AyusOS-NixOS-RC2-TESTING-' + de + '.iso')).write_text(de)
            (folder / 'COMMIT').write_text(self.release['commit'])
            (folder / 'flake.lock').write_bytes(lock)
            (folder / 'managed-packages.json').write_bytes(managed)
            digest = hashlib.sha256(de.encode()).hexdigest()
            keys = BASE_TESTS + COMMON_RC2 + (KDE_RC2 if de == 'kde' else ())
            self.release['images'][de] = dict(sha256=digest, tests={
                k: {'pass': True, 'sha256': digest, 'evidence': self.proof} for k in keys})

    def sign_and_verify(self, channel='RC2-TESTING'):
        manifest = self.root / 'release.json'
        manifest.write_text(json.dumps(self.release))
        subprocess.run(['openssl', 'dgst', '-sha256', '-sign', self.private,
                        '-out', self.root / 'release.sig', manifest], check=True)
        verify(self.root, self.root, self.public, self.release['commit'], channel)

    def test_rc3_requires_new_gates_and_exact_names(self):
        self.release['channel'] = 'RC3-TESTING'
        for de in ('kde', 'xfce'):
            old = self.root / ('ayusos-RC2-TESTING-' + de)
            new = self.root / ('ayusos-RC3-TESTING-' + de)
            old.rename(new)
            (new / ('AyusOS-NixOS-RC2-TESTING-' + de + '.iso')).rename(new / ('AyusOS-NixOS-RC3-TESTING-' + de + '.iso'))
        with self.assertRaises((ValueError, KeyError)):
            self.sign_and_verify('RC3-TESTING')
        for de in ('kde', 'xfce'):
            rec = self.release['images'][de]
            for k in RC3_TESTS + (RC3_XFCE_TESTS if de == 'xfce' else ()):
                rec['tests'][k] = {'pass': True, 'sha256': rec['sha256'], 'evidence': self.proof}
        self.sign_and_verify('RC3-TESTING')
        self.release['images']['xfce']['tests'].pop('flatpak-default-apps')
        with self.assertRaises((ValueError, KeyError)):
            self.sign_and_verify('RC3-TESTING')

    def test_exact_rc2_gate(self):
        self.sign_and_verify()

    def test_signed_rc1_rejected(self):
        self.release['channel'] = 'RC1-TESTING'
        with self.assertRaises((ValueError, KeyError)):
            self.sign_and_verify()

    def test_missing_additional_gate_rejected(self):
        for de, key in [('kde', 'plasma-panel'), ('xfce', 'notification'), ('xfce', 'external-backup')]:
            rec = self.release['images'][de]['tests']
            prev = rec.pop(key)
            with self.subTest(de=de, gate=key), self.assertRaises((ValueError, KeyError)):
                self.sign_and_verify()
            rec[key] = prev
        self.sign_and_verify()

    def test_mismatched_rc1_filename_rejected(self):
        folder = self.root / 'ayusos-RC2-TESTING-kde'
        (folder / 'AyusOS-NixOS-RC2-TESTING-kde.iso').rename(folder / 'AyusOS-NixOS-RC1-TESTING-kde.iso')
        with self.assertRaises(ValueError):
            self.sign_and_verify()

    def test_wrong_bytes_rejected(self):
        folder = self.root / 'ayusos-RC2-TESTING-xfce'
        (folder / 'AyusOS-NixOS-RC2-TESTING-xfce.iso').write_text('altered')
        with self.assertRaises(ValueError):
            self.sign_and_verify()


if __name__ == '__main__':
    unittest.main()
