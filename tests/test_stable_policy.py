"""Synthetic trust only. No real network, profile, activation or reboot."""
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import stable_policy as P
from update_system import verify_release, CURRENT_CHANNEL, LEGACY_CHANNEL

def b(obj):
    return json.dumps(obj,separators=(',',':')).encode()

def pin(rev,mod):
    return dict(type='github',owner='NixOS',repo='nixpkgs',rev=rev*40,
                narHash='sha256-'+'A'*43+'=',lastModified=mod)

class StablePolicy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.base=Path(cls.tmp.name)
        cls.private=cls.base/'private.pem'
        cls.key=cls.base/'public.pem'
        cls.sig=cls.base/'manifest.sig'
        subprocess.run(['openssl','genpkey','-algorithm','RSA','-out',cls.private,
                        '-pkeyopt','rsa_keygen_bits:2048'],check=True,capture_output=True)
        subprocess.run(['openssl','pkey','-in',cls.private,'-pubout','-out',cls.key],
                       check=True,capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.local=P.identity(b(dict(product=P.PRODUCT,id='1.0-STABLE',kind='stable',
                        nixosRelease='26.11',updateChannel=P.CHANNEL)))
        self.cfg=P.channel_config(b(dict(schemaVersion=2,product=P.PRODUCT,
                     productRelease=self.local['id'],nixosRelease='26.11',channel=P.CHANNEL,
                     url='https://invalid.example/stable',keySha256=P.sha(self.key.read_bytes()),
                     minSequence=1,autoApply=True)),self.local,self.key.read_bytes())
        now=int(time.time())
        self.obj=dict(schemaVersion=2,product=P.PRODUCT,productRelease=self.local['id'],
             channel=P.CHANNEL,approved=True,commit='c'*40,sequence=2,issuedAt=now-10,
             expiresAt=now+3600,transition=dict(kind='maintenance',fromNixos='26.11',toNixos='26.11'),
             previous=pin('a',1),nixpkgs=pin('b',2),managed=dict(packages=['jq'],
             previousSha256=P.sha(b'[]\n'),sha256=P.sha(b'["jq"]\n')),images={})
        for d in ('kde','xfce'):
            tests=P.BASE_TESTS+P.RC2_TESTS+P.RC3_TESTS+P.STABLE_TESTS
            tests+=P.RC2_KDE_TESTS+('physical-magic-lamp',) if d=='kde' else P.RC3_XFCE_TESTS
            self.obj['images'][d]=dict(sha256='d'*64,tests={t:dict(sha256='d'*64,
                           evidence='e'*64,**{'pass':True}) for t in tests})

    def signed(self,obj):
        raw=b(obj)
        subprocess.run(['openssl','dgst','-sha256','-sign',self.private,'-out',self.sig],
                       input=raw,check=True)
        return raw

    def check(self,obj):
        return P.verify(self.signed(obj),self.sig,self.key,self.local)

    def dec(self,obj=None,**kw):
        obj=obj if obj is not None else self.obj
        raw=self.signed(obj)
        verified=P.verify(raw,self.sig,self.key,self.local)
        args=dict(local=self.local,config=self.cfg,raw=raw,seen=None,applied=1,
                  now=int(time.time()),old_lock=self.obj['previous'],old_catalog='[]\n',
                  booted='old',selected='old',previous_generation='old',on_ac=True)
        args.update(kw)
        return P.decision(verified,**args)

    def test_strict_signature(self):
        raw=self.signed(self.obj)
        self.assertEqual(P.verify(raw,self.sig,self.key,self.local),self.obj)
        with self.assertRaises(subprocess.CalledProcessError):
            P.verify(raw+b' ',self.sig,self.key,self.local)

    def test_rc_channels_not_compatible(self):
        for channel in (CURRENT_CHANNEL, LEGACY_CHANNEL,'RC4-DEVELOPMENT'):
            obj=copy.deepcopy(self.obj); obj['channel']=channel
            with self.subTest(channel=channel), self.assertRaises(ValueError): self.check(obj)
        raw=self.signed(self.obj)
        with self.assertRaises(ValueError):
            verify_release(raw,self.sig,self.key,expected_channel=CURRENT_CHANNEL)

    def test_first_stable_source_identity_and_independent_feed(self):
        repo=Path(__file__).resolve().parents[1]
        local=P.identity((repo/'config/release-identity.json').read_bytes())
        cfg=P.channel_config((repo/'config/stable-channel.json').read_bytes(),local,(repo/'config/stable-public.pem').read_bytes())
        self.assertEqual(cfg['schemaVersion'],P.INDEX_SCHEMA)
        self.assertEqual(cfg['channel'],P.CHANNEL)
        self.assertIsNone(json.loads((repo/'config/testing-channel.json').read_bytes()))

    def test_stable_rejects_bad_schema(self):
        for k,v in [('schemaVersion',True),('productRelease','2.0-STABLE'),('approved',1),
                    ('sequence',True),('commit','bad'),('expiresAt',0),('extra',4)]:
            obj=copy.deepcopy(self.obj); obj[k]=v
            with self.subTest(k=k),self.assertRaises(ValueError): self.check(obj)

    def test_missing_gate_and_evidence_mismatch(self):
        for changes in (lambda x: x['images']['kde']['tests'].pop('physical-magic-lamp'),
                        lambda x: x['images']['xfce']['tests']['rollback-generation'].update({'pass':False}),
                        lambda x: x['images']['kde']['tests']['physical-live'].update(sha256='0'*64)):
            obj=copy.deepcopy(self.obj); changes(obj)
            with self.assertRaises(ValueError): self.check(obj)

    def test_major_is_only_review_notice(self):
        obj={k:v for k,v in self.obj.items() if k in P.BASE_FIELDS}
        obj.update(approved=False,transition=dict(kind='major',fromNixos='26.11',toNixos='27.05'))
        self.assertEqual(self.dec(obj)[0],'major-review-required')
        obj['approved']=True
        with self.assertRaises(ValueError): self.check(obj)
        obj=copy.deepcopy(self.obj); obj['transition'].update(kind='major',toNixos='27.05')
        with self.assertRaises(ValueError): self.check(obj)
        obj['transition']['kind']='maintenance'
        with self.assertRaises(ValueError): self.check(obj)

    def test_preparation_fails_safe(self):
        self.assertEqual(self.dec()[0],'prepare')
        for change in (dict(on_ac=False),dict(selected='other'),dict(previous_generation='gone'),
                       dict(config=dict(self.cfg,autoApply=False)),dict(booted=None)):
            self.assertEqual(self.dec(**change)[0],'available')
        self.assertEqual(self.dec(fallback=True)[0],'rollback-held')
        for change in (dict(old_lock=pin('a',9)),dict(old_lock=pin('x',1)),dict(old_catalog='["tree"]\n')):
            with self.assertRaises(ValueError): self.dec(**change)

    def test_replay_and_applied_sequence(self):
        action, seen=self.dec()
        self.assertEqual(action,'prepare')
        self.assertEqual(self.dec(seen=seen)[0],'prepare')
        for change in (dict(seen=dict(seen,observedAt=seen['observedAt']+3600)),
                       dict(seen=dict(seen,productRelease='9.0-STABLE')),
                       dict(seen=dict(seen,sequence=3)),dict(applied=3)):
            with self.assertRaises(ValueError): self.dec(**change)
        with self.assertRaises(ValueError):
            self.dec(dict(self.obj,commit='1'*40),seen=seen)
        with self.assertRaises(ValueError): self.dec(applied=2)
        self.assertEqual(self.dec(applied=2,old_lock=self.obj['nixpkgs'],old_catalog='["jq"]\n')[0],'current')

    def test_actual_nixpkgs_version_not_declaration(self):
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/'source'; src.mkdir(); (src/'lib').mkdir()
            (src/'lib/.version').write_text('26.11\n')
            (src/'.version').symlink_to('lib/.version')
            result=dict(hash=self.obj['nixpkgs']['narHash'],storePath=str(src))
            P.verify_prefetched_release(result,src,'26.11',self.obj['nixpkgs'])
            (src/'lib/.version').write_text('27.05\n')
            with self.assertRaises(ValueError):
                P.verify_prefetched_release(result,src,'26.11',self.obj['nixpkgs'])
            (src/'.version').unlink(); (Path(tmp)/'.version').write_text('26.11')
            (src/'.version').symlink_to('../.version')
            with self.assertRaises(ValueError):
                P.verify_prefetched_release(result,src,'26.11',self.obj['nixpkgs'])

    def test_generation_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            closure=Path(tmp); (closure/'etc/ayusos').mkdir(parents=True)
            (closure/'etc/ayusos/release-identity.json').write_bytes(b(self.local))
            osrelease=closure/'etc/os-release'
            osrelease.write_text('VERSION_ID="26.11"\nAYUSOS_RELEASE=1.0-STABLE\n')
            P.verify_generation(closure,self.local)
            osrelease.write_text('VERSION_ID="27.05"\nAYUSOS_RELEASE=1.0-STABLE\n')
            with self.assertRaises(ValueError): P.verify_generation(closure,self.local)

    def test_prior_generation_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); old=root/'old'; (old/'etc/ayusos').mkdir(parents=True)
            (old/'etc/ayusos/release-identity.json').write_bytes(b(self.local))
            (old/'etc/os-release').write_text('VERSION_ID=26.11\nAYUSOS_RELEASE=1.0-STABLE\n')
            prior=root/'system-17-link'; prior.symlink_to(old)
            system=root/'system'; system.symlink_to(prior)
            P.verify_prior_generation(system,'17',old,self.local)
            with self.assertRaises((ValueError, FileNotFoundError)):
                P.verify_prior_generation(system,'16',old,self.local)
            new=root/'new'; new.mkdir(); system.unlink(); system.symlink_to(new)
            with self.assertRaises(ValueError):
                P.verify_prior_generation(system,'17',old,self.local)
            prior.unlink()
            with self.assertRaises(ValueError):
                P.verify_prior_generation(system,'17',old,self.local)

if __name__ == '__main__': unittest.main()
