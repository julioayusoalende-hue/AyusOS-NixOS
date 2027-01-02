"""CLI boundary regression: genuine synthetic OpenSSL verification during epoch guard."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import stable_update as S

class EpochCliStdout(unittest.TestCase):
    def test_check_apply_confirm_and_rejection_keep_stdout_clean(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d); etc=base/'etc'; etc.mkdir(); state=base/'state'; state.mkdir()
            (etc/'release-identity.json').write_text(json.dumps(dict(product='AyusOS-NixOS',id='1.0-STABLE',kind='stable',nixosRelease='26.11',updateChannel='STABLE')))
            cfg=etc/'stable-channel.json';cfg.write_text('{}')
            pem=etc/'stable-update-public.pem'; private=base/'private.pem';sig=base/'proof.sig';data=base/'proof'
            data.write_bytes(b'isolated stdout regression')
            subprocess.run(['openssl','genpkey','-algorithm','RSA','-out',private,'-pkeyopt','rsa_keygen_bits:2048'],check=True,capture_output=True)
            subprocess.run(['openssl','pkey','-in',private,'-pubout','-out',pem],check=True,capture_output=True)
            subprocess.run(['openssl','dgst','-sha256','-sign',private,'-out',sig,data],check=True)
            real_run=subprocess.run;real_fstat=os.fstat
            def path(v):
                return etc if v=='/etc/ayusos' else etc/'live' if v=='/etc/ayusos/live' else state if v=='/var/lib/ayusos' else Path(v)
            def root_fstat(fd):
                r=real_fstat(fd)
                return SimpleNamespace(st_mode=r.st_mode,st_uid=0)
            for args,status,rejected in [(['--check-only'],'available',False),(['--apply','a'*64],'prepared-for-boot',False),(['--confirm-booted'],'applied',False),(['--check-only'],'',True)]:
                with self.subTest(args=args,rejected=rejected):
                    tx=Mock()
                    def verify(*a):
                        subprocess.run(['openssl','dgst','-sha256','-verify',pem,'-signature',sig,data],check=True)
                        # Captured queries must remain captured.
                        self.assertEqual(subprocess.run(['printf','metadata'],capture_output=True,check=True).stdout,b'metadata')
                        if rejected:raise ValueError('synthetic refusal')
                    out=io.StringIO()
                    with tempfile.TemporaryFile(mode='w+') as err, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), patch.object(S,'Path',side_effect=path), patch.object(S.os,'geteuid',return_value=0), patch.object(S.os,'fstat',side_effect=root_fstat), patch.object(S,'StableTransaction',return_value=tx), patch.object(S.epoch_runtime,'require',side_effect=verify), patch.object(S,'check_once',return_value=status), patch.object(sys,'argv',['stable_update.py']+args):
                        if rejected:
                            with self.assertRaisesRegex(ValueError,'synthetic refusal'): S.main()
                            tx.publish_result.assert_not_called()
                        else:
                            S.main();tx.publish_result.assert_called_once_with(status)
                        self.assertIs(subprocess.run,real_run)
                        self.assertEqual(out.getvalue(),status+'\n' if status else '')
                        err.seek(0)
                        self.assertIn('Verified OK',err.read())

if __name__=='__main__':unittest.main()
