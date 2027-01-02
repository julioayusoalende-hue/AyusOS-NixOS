"""Actual frozen installed closure, rooted in genuine Nix store. No boot or install."""
import os
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch
import target as installer
import trusted_tools as T
import hashlib

ROOT=Path.cwd()
old=ROOT/'stable'
assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=old,text=True).strip()=='6f2a192fd2db6d0c068ed436a4efcc6824efbfb9'
with tempfile.TemporaryDirectory(prefix='ayusos-native-bootstrap-lab-') as tmp:
    work=Path(tmp);source=work/'machine';source.mkdir()
    payload=work/'old-source';payload.mkdir()
    subprocess.run(['tar','-xf','-','-C',str(payload)],input=subprocess.check_output(['git','archive','HEAD'],cwd=old),check=True)
    with patch.object(installer,'graphics_config',return_value=''):
        installer.prepare_target(source,'plasma6',payload)
    config=source/'etc/nixos'
    (config/'configuration.nix').write_text('''{ config, pkgs, ... }: {
      imports = [ ./hardware-configuration.nix ./ayusos-profile.nix ];
      boot.loader.grub.enable = true; boot.loader.grub.devices = [ "/dev/vda" ];
      networking.hostName = "ayusos-fixture";
      users.users.lab = { isNormalUser = true; extraGroups = [ "wheel" ]; };
      system.stateVersion = "26.11";
    }''')
    (config/'hardware-configuration.nix').write_text('''{ ... }: { fileSystems."/" = { device = "/dev/vda2"; fsType = "ext4"; }; }''')
    result=work/'result'
    subprocess.run(['nix','build','--print-build-logs','--no-write-lock-file','path:'+str(config)+'#nixosConfigurations.ayusos.config.system.build.toplevel','--out-link',str(result)],check=True,timeout=4200)
    closure=result.resolve(strict=True)
    pem=(closure/'etc/ayusos/stable-update-public.pem').read_bytes()
    assert hashlib.sha256(pem).hexdigest()==T.PIN
    # Print only original immutable wrapper code, not host/user private data.
    print('ACTUAL_ORIGINAL_WRAPPER', (closure/'sw/bin/ayusos-stable-update').read_text(),flush=True)
    py,paths,tools=T.runtime(closure)
    env={'PATH':paths,'LANG':'C','HOME':tmp}
    subprocess.run([str(py),'-I','-B','-c','import hashlib,ctypes,zipfile,ssl; print("ACTUAL_IMMUTABLE_PYTHON_PASS")'],check=True,env=env)
    key=work/'lab.pem';openssl=str(tools['openssl'])
    subprocess.run([openssl,'genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:3072','-out',str(key)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    labpem=subprocess.check_output([openssl,'pkey','-in',str(key),'-pubout']);labpin=hashlib.sha256(labpem).hexdigest()
    assert labpin!=T.PIN
    code=work/'test.py';code.write_bytes(b'print("INERT LAB ONLY")\n');signature=work/'test.sig'
    signature.write_bytes(subprocess.check_output([openssl,'dgst','-sha256','-sign',str(key),str(code)]))
    protected=work/'protected';protected.mkdir(mode=0o700)
    got=T.authenticate_copy(code,signature,labpem,openssl,protected,expected_pin=labpin)
    assert got.read_bytes()==code.read_bytes()
    protected2=work/'protected2';protected2.mkdir(mode=0o700)
    try:T.authenticate_copy(code,signature,pem,openssl,protected2)
    except subprocess.CalledProcessError:pass
    else:raise ValueError('original production PEM verified foreign signature')
    # Never execute even the inert code from an external path; verify only.
    print('NATIVE_FROZEN_BOOTSTRAP_TOOLCHAIN_AND_SIGNATURE_PASS',flush=True)
