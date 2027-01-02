import os
from pathlib import Path
import tempfile
import unittest
import json
import subprocess
from unittest.mock import patch
import effective_proof as E

class Proof(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.values={name:"1"*64 for name in E.FIELDS}
    def test_strict_digest_output(self):
        def run(args,**kw):
            self.assertEqual(args[:4],["nix","eval","--json","--no-write-lock-file"])
            self.assertEqual(args[-1],E.PROJECTION);self.assertTrue(kw["capture_output"])
            return subprocess.CompletedProcess(args,0,json.dumps(self.values).encode(),b"")
        self.assertEqual(E.evaluate(self.root,run=run),self.values)
    def test_not_log_private_eval_error(self):
        def run(args,**kw):
            raise subprocess.CalledProcessError(1,args,stderr=b"private local detail")
        with self.assertRaisesRegex(ValueError,"native effective configuration evaluation refused") as ex:
            E.evaluate(self.root,run=run)
        self.assertIsNone(ex.exception.__cause__)
    def test_unknown_field_or_non_digest_refused(self):
        self.values["users"]="private data"
        with self.assertRaisesRegex(ValueError,"schema"):
            E.evaluate(self.root,run=lambda a,**kw:subprocess.CompletedProcess(a,0,json.dumps(self.values).encode(),b""))
    def test_real_effective_change_blocks(self):
        next=dict(self.values);next["firewall"]="2"*64
        with patch.object(E,"evaluate",side_effect=[self.values,next]),self.assertRaisesRegex(ValueError,"firewall"):
            E.compare(self.root,self.root)
    def test_same_proof(self):
        with patch.object(E,"evaluate",return_value=self.values):
            v=E.compare(self.root,self.root)
        self.assertEqual(v["effective"],self.values)
if __name__=="__main__":unittest.main()
