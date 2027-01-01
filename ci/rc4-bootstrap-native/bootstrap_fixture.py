"""Synthetic outer signature only; exact reviewed inner archive, native explicit bootstrap CLI."""
import hashlib,json,os,stat,subprocess,sys,tarfile
from pathlib import Path
from guest_fixture import guard
TOOLS=Path('/mnt/guest');SRC=Path('/etc/nixos');LAB=Path('/root/ayusos-rc4-bootstrap-native-lab')
ARCHIVE=TOOLS/'rc4-testing-bootstrap.tar.gz'
PIN='f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c'
LOADER_SHA='4a75aafa969a68984937ed0d0530232af208fe52e96aa02f64321539bd84ce6e'
OLD='d3ebd25d3288a03da5664d2b2456e9d2fead889a1f4013c6bceeea33ebc51340'
PROFILE='ayusos-profile.nix';MODULE='ayusos/rc4-testing-channel'
JOURNAL=Path('/var/lib/ayusos/rc4-testing-bootstrap/transaction.json')
ROOTS=(Path('/nix/var/nix/gcroots/ayusos-rc4-bootstrap-previous'),Path('/nix/var/nix/gcroots/ayusos-rc4-bootstrap-candidate'))
HOLD=Path('/run/systemd/system/ayusos-cleanup.service.d/99-ayusos-rc4-bootstrap-hold.conf')
HOLD_BYTES=b'[Unit]\nConditionPathExists=!/var/lib/ayusos/rc4-testing-bootstrap/transaction.json\n'
def sha(b):return hashlib.sha256(b).hexdigest()
def fsha(p):return sha(p.read_bytes())
def run(*args,**kw):return subprocess.run(list(args),check=True,**kw)
def verify_outer():
    guard();os.umask(0o077);assert not LAB.exists();LAB.mkdir(mode=0o700)
    assert fsha(TOOLS/'verify_extract.py')==LOADER_SHA
    import verify_extract as V
    assert V.KEY_SHA==PIN and fsha(ARCHIVE)==V.ARCHIVE_SHA
    key=LAB/'synthetic.key';pub=LAB/'synthetic.pem';sig=LAB/'outer.sig'
    run('openssl','genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:3072','-out',str(key),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    run('openssl','pkey','-in',str(key),'-pubout','-out',str(pub));run('openssl','dgst','-sha256','-sign',str(key),'-out',str(sig),str(ARCHIVE))
    assert sig.stat().st_size==384 and fsha(pub)!=PIN
    try:V.verify_extract(ARCHIVE,sig,pub,LAB/'default-rejected')
    except ValueError:pass
    else:raise RuntimeError('Synthetic key accepted under original pin')
    assert not (LAB/'default-rejected').exists()
    bad=bytearray(sig.read_bytes());bad[0]^=1;corrupt=LAB/'corrupt.sig';corrupt.write_bytes(bad)
    try:V.verify_extract(ARCHIVE,corrupt,pub,LAB/'corrupt-rejected',expected_key=fsha(pub))
    except subprocess.CalledProcessError:pass
    else:raise RuntimeError('Corrupt outer signature accepted')
    assert not (LAB/'corrupt-rejected').exists()
    V.verify_extract(ARCHIVE,sig,pub,LAB/'verified',expected_key=fsha(pub));key.unlink()
    verified_bundle();print('NATIVE_BOOTSTRAP_LOADER_PIN_SIGNATURE_EXACT_INNER_PASS',V.ARCHIVE_SHA,flush=True)
def verified_bundle():
    guard();assert fsha(TOOLS/'verify_extract.py')==LOADER_SHA
    import verify_extract as V
    r=LAB/'verified';assert r.is_dir() and r.stat().st_uid==0 and stat.S_IMODE(r.stat().st_mode)==0o700
    assert fsha(ARCHIVE)==V.ARCHIVE_SHA
    with tarfile.open(ARCHIVE,'r:gz') as arc:
        assert {p.name for p in r.iterdir()}==V.NAMES
        for i in arc:
            p=r/i.name;st=p.lstat();assert i.isfile() and stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode&0o077
            assert fsha(p)==sha(arc.extractfile(i).read())
    assert fsha(r/'original-public.pem')==PIN
    return r
def invoke(action,answer):
    assert action in ('prepare','recover') and answer in ('SI','NO');r=verified_bundle()
    code='import sys,runpy; sys.path.insert(0,'+repr(str(r))+'); runpy.run_module("bootstrap",run_name="__main__")'
    print('LAB_BOOTSTRAP_EXPLICIT_INPUT',action,answer,flush=True)
    subprocess.run([sys.executable,'-I','-B','-c',code,action],input=answer+'\n',text=True,check=True)
def snapshot():
    rows={}
    for p in sorted(SRC.rglob('*')):
        rel=p.relative_to(SRC).as_posix();mode=stat.S_IMODE(p.lstat().st_mode)
        if p.is_symlink():rows[rel]=['link',os.readlink(p)]
        elif p.is_dir():rows[rel]=['dir',mode]
        elif p.is_file():rows[rel]=['file',mode,fsha(p)]
        else:raise RuntimeError('Non-regular fixture path')
    return rows
def jsha(x):return sha(json.dumps(x,sort_keys=True,separators=(',',':')).encode())
def hold_state():
    if not HOLD.exists() and not HOLD.is_symlink():return None
    info=HOLD.lstat();assert stat.S_ISREG(info.st_mode) and info.st_uid==0 and stat.S_IMODE(info.st_mode)==0o644
    assert HOLD.read_bytes()==HOLD_BYTES
    return {'path':str(HOLD),'sha256':fsha(HOLD)}
def state():
    guard();rows=snapshot();unaffected={k:v for k,v in rows.items() if k!=PROFILE and k!=MODULE and not k.startswith(MODULE+'/')}
    data=dict(selected=str(Path('/nix/var/nix/profiles/system').resolve(strict=True)),booted=str(Path('/run/booted-system').resolve(strict=True)),bootId=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),sourceTreeSha256=jsha(rows),unaffectedSha256=jsha(unaffected),profileSha256=fsha(SRC/PROFILE),peripherals=fsha(SRC/'ayusos/modules/peripherals.nix'),lock=fsha(SRC/'flake.lock'),hardware=fsha(SRC/'hardware-configuration.nix'),catalog=fsha(SRC/'ayusos/config/managed-packages.json'),modulePresent=(SRC/MODULE).is_dir(),journal=JOURNAL.exists(),bootstrapRoots=[str(p.resolve(strict=True)) if p.is_symlink() else None for p in ROOTS],runtimeHold=hold_state())
    if JOURNAL.exists():
        st=JOURNAL.lstat();assert stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode&0o077;data['record']=json.loads(JOURNAL.read_bytes())
    print('LAB_BOOTSTRAP_STATE='+json.dumps(data,sort_keys=True,separators=(',',':')),flush=True)
def compare():
    r=verified_bundle();m=json.loads((r/'bootstrap-manifest.json').read_bytes());dest=SRC/MODULE
    assert {p.name for p in dest.iterdir()}==set(m['files'])
    for n,d in m['files'].items():assert fsha(dest/n)==d
    original=JOURNAL.parent/'profile.original';target=JOURNAL.parent/'profile.target'
    for p in (original,target):
        st=p.lstat();assert stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode&0o077
    old=original.read_bytes();new=target.read_bytes();needle=b'    ./ayusos/modules/maintenance.nix\n';added=b'    ./ayusos/rc4-testing-channel/rc4-testing-profile.nix\n'
    assert old.count(needle)==1 and old.replace(needle,needle+added)==new and (SRC/PROFILE).read_bytes()==new
    assert b'environment.etc."rc4-lab-custom-marker".text' in old and fsha(SRC/'ayusos/modules/peripherals.nix')==OLD
    print('NATIVE_BOOTSTRAP_EXACT_MODULE_BYTES_AND_ONE_IMPORT_PASS',flush=True)
def native_source():
    paths=subprocess.check_output(['nix-store','-qR','/run/current-system'],text=True).splitlines()
    native=[Path(p) for p in paths if p.endswith('-ayusos-rc4-testing-update-source')]
    assert len(native)==1 and native[0].parent==Path('/nix/store') and native[0].resolve(strict=True)==native[0]
    st=native[0].stat();assert st.st_uid==0 and not st.st_mode&0o022
    sys.path.insert(0,str(native[0]))
    return native[0]
def preconfirm_feed_guard():
    guard();native_source();import channel_entry as E
    assert E.ENABLED is True and E.common().startswith(b'-----BEGIN PUBLIC KEY-----')
    tx=E.ChannelRepair(E.SOURCE,E.STATE,E.PROFILE,E.BOOTED,E.BOOTID,E.ROOTS,runner=E.transaction_runner)
    hit=[]
    def fetch():hit.append(True);raise RuntimeError('FETCH TRIPWIRE MUST NOT RUN')
    for action in ('check','apply'):
        try:
            if action=='check':tx.check_channel(fetch,E.common())
            else:tx.prepare_channel(fetch,E.common(),'a'*64,explicit_consent=True)
        except ValueError as exc:
            assert 'Confirmación del arranque inicial pendiente' in str(exc),exc
        else:raise RuntimeError('Unconfirmed bootstrap accepted feed')
        assert not hit, 'External fetch attempted before confirmation'
        print('NATIVE_UNCONFIRMED_FEED_FETCH_TRIPWIRE_NOT_CALLED',action,flush=True)
    assert not tx.seen.exists() and not tx.record.exists()
def typed_old_hold():
    guard();assert hold_state() is not None
    status=run('systemctl','show','ayusos-cleanup.service','--property=LoadState','--property=DropInPaths',capture_output=True,text=True).stdout
    fields=dict(line.split('=',1) for line in status.splitlines())
    assert fields['LoadState']=='loaded' and fields['DropInPaths'].split().count(str(HOLD))==1
    raw=run('busctl','--json=short','get-property','org.freedesktop.systemd1','/org/freedesktop/systemd1/unit/ayusos_2dcleanup_2eservice','org.freedesktop.systemd1.Unit','Conditions',capture_output=True,text=True).stdout
    assert 0<len(raw)<=8192
    typed=json.loads(raw)
    assert set(typed)=={'type','data'} and typed['type']=='a(sbbsi)' and isinstance(typed['data'],list) and len(typed['data'])==1
    row=typed['data'][0]
    assert isinstance(row,list) and len(row)==5 and row[0]=='ConditionPathExists' and row[1] is False and row[2] is True and row[3]==str(JOURNAL) and type(row[4]) is int and row[4] in (-1,0,1)
    assert hold_state() is not None
    print('NATIVE_OLD_HOLD_TYPED_ACTUAL_PASS',json.dumps(typed,sort_keys=True),flush=True)
def cleanup_script_guard():
    guard();native_source();import channel_entry as E
    from channel_transaction import read_bootstrap_journal
    record=read_bootstrap_journal(JOURNAL);assert record['phase'] in ('committed','confirmed')
    raw=subprocess.check_output(['systemctl','show','ayusos-cleanup.service','-p','ExecStart','--value'],text=True)
    import re
    matches=re.findall(r'path=([^ ;}]+)',raw);assert len(matches)==1,raw
    p=Path(matches[0]);assert str(p).startswith('/nix/store/') and p.resolve(strict=True)==p
    st=p.stat();assert st.st_uid==0 and not st.st_mode&0o022
    text=p.read_text()
    tokens=['exec 9>/var/lib/ayusos/maintenance.lock','flock -n 9 || exit 0','test ! -e /var/lib/ayusos/update.json || exit 1','printer=/var/lib/ayusos/rc4-testing-profile-transaction/transaction.json','test ! -e "$printer" && test ! -L "$printer" || exit 0','bootstrap=/var/lib/ayusos/rc4-testing-bootstrap/transaction.json','test -f "$bootstrap" && test ! -L "$bootstrap" || exit 1','read_bootstrap_journal','("confirmed","restored") else 1','"$bootstrap" || exit 0','nix-env --profile /nix/var/nix/profiles/system --delete-generations +8','nix-store --gc']
    positions=[text.index(x) for x in tokens];assert positions==sorted(positions)
    assert text.count('nix-store --gc')==1 and text.count('--delete-generations')==1
    print('NATIVE_BOOTSTRAP_ACTUAL_DUAL_CLEANUP_SCRIPT_GUARD_PASS',record['phase'],flush=True)
if __name__=='__main__':
    phase=sys.argv[1]
    if phase=='verify-outer':verify_outer()
    elif phase=='state':state()
    elif phase=='invoke':invoke(*sys.argv[2:])
    elif phase=='compare':compare()
    elif phase=='preconfirm-feed-guard':preconfirm_feed_guard()
    elif phase=='typed-old-hold':typed_old_hold()
    elif phase=='cleanup-script-guard':cleanup_script_guard()
    else:raise SystemExit('Unknown synthetic fixture phase')
