"""Actual signed-feed synthetic guest fixture. Only disposable VM, never host.
Separate release ID, localhost HTTPS, temporary RSA3072 trust. No production key.
"""
import base64, hashlib, json, os, re, ssl, stat, subprocess, sys, time
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
R=Path('/var/lib/ayusos/stable-native-lab')
S=Path('/etc/nixos/ayusos')
ROOT=Path('/etc/nixos')
STATE=Path('/var/lib/ayusos')
PROFILE=Path('/nix/var/nix/profiles/system')
BOOT=Path('/run/booted-system')
PROD='1.0-STABLE';LAB='987.0-STABLE'
PROD_URL='https://raw.githubusercontent.com/julioayusoalende-hue/AyusOS-NixOS/stable-channel'
URL='https://localhost:18443/stable'
PROD_KEY='f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c'
LAB_NEXT_PIN='32495c760d5d963a175b0048d9447612acc3574f'
def sha(raw):return hashlib.sha256(raw).hexdigest()
def canon(obj):return json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()
def read(p):return json.loads(Path(p).read_bytes())
def write(p,raw,mode=0o600):
    p=Path(p);tmp=p.with_name(p.name+'.lab-tmp')
    if tmp.exists():raise ValueError('stale fixture temp')
    with tmp.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
    tmp.chmod(mode);tmp.replace(p)
def run(*a,**kw):return subprocess.run(list(map(str,a)),check=True,**kw)
def sign(raw):return run('openssl','dgst','-sha256','-sign',R/'sign.pem',input=raw,capture_output=True).stdout
def installed_id():return read('/etc/ayusos/release-identity.json')['id']
def bootid():return Path('/proc/sys/kernel/random/boot_id').read_text().strip()
def unique_pairs(items):
    result={}
    for k,v in items:
        if k in result:raise ValueError('duplicate evidence key')
        result[k]=v
    return result
def managed_facts(source,booted,selected):
    # Independent byte observations, including mismatches during preparation
    # (working source is new while the actual boot remains old).
    source=Path(source).resolve(strict=True)
    namesfile=source/'config/stable-source-paths.json'
    def read_regular(p):
        if p.resolve(strict=True)!=p or not p.is_file():raise ValueError('unsafe managed evidence path')
        return p.read_bytes()
    namesraw=read_regular(namesfile)
    names=json.loads(namesraw)
    if type(names) is not list or not 1<=len(names)<=512 or any(type(n) is not str for n in names) or names!=sorted(set(names)):
        raise ValueError('invalid managed evidence names')
    cat={}
    for n in names:
        if not re.fullmatch(r'(?:assets|config|modules|packages|scripts)/[A-Za-z0-9_./+ -]+',n) or any(t in ('','.','..') for t in n.split('/')):
            raise ValueError('invalid managed evidence path')
        cat[n]=sha(read_regular(source/n))
    def closure_hash(path):
        c=Path(path)/'etc/ayusos/stable-managed-source.json'
        raw=c.read_bytes()
        obj=json.loads(raw,object_pairs_hook=unique_pairs)
        if type(obj) is not dict or set(obj)!=set(names) or any(type(h) is not str or not re.fullmatch(r'[0-9a-f]{64}',h) for h in obj.values()):
            raise ValueError('invalid closure catalogue evidence')
        return sha(canon(obj)),sha(raw)
    bootcat,bootraw=closure_hash(booted)
    selectedcat,selectedraw=closure_hash(selected)
    return dict(managedSha256=sha(read_regular(source/'config/managed-packages.json')),
        sourceSha256=sha(canon(cat)),sourcePathsSha256=sha(namesraw),
        bootedCatalogueSha256=bootcat,bootedCatalogueBytesSha256=bootraw,
        selectedCatalogueSha256=selectedcat,selectedCatalogueBytesSha256=selectedraw)
def facts():
    booted=BOOT.resolve(strict=True);selected=PROFILE.resolve(strict=True)
    lock=(ROOT/'flake.lock').read_bytes();pin=json.loads(lock)['nodes']['nixpkgs']['locked']
    return dict(booted=str(booted),profile=str(selected),generation=Path(os.readlink(PROFILE)).name,bootId=bootid(),
        pinRev=pin['rev'],nixpkgsSha256=sha(canon(pin)),lock=sha(lock),
        hardware=sha((ROOT/'hardware-configuration.nix').read_bytes()),config=sha((ROOT/'configuration.nix').read_bytes()),
        profileConfig=sha((ROOT/'ayusos-profile.nix').read_bytes()),**managed_facts(S,booted,selected))
def guard():
    def serial(d):
        for p in (Path('/sys/class/block')/d/'serial',Path('/sys/class/block')/d/'device/serial'):
            if p.exists():return p.read_text().strip()
        raise ValueError('missing serial')
    assert os.geteuid()==0 and not Path('/etc/ayusos/live').exists()
    assert run('systemd-detect-virt',capture_output=True,text=True).stdout.strip() in ('kvm','qemu')
    assert (serial('vda'),serial('vdb')) in [('ayusos-rc3-'+d+'-main','ayusos-rc3-'+d+'-bak') for d in ('kde','xfce')]
    assert 'ro' in run('findmnt','-no','OPTIONS','/mnt/guest',capture_output=True,text=True).stdout.strip().split(',')
def patch(path,changes):
    old=path.read_bytes();new=old
    for before,after,count in changes:
        before,after=before.encode(),after.encode()
        if new.count(before)!=count:raise ValueError('exact fixture substitution differs '+str(path))
        new=new.replace(before,after)
    write(path,new,0o644)
    return dict(before=sha(old),after=sha(new))
def prepare():
    assert installed_id()==PROD and not R.exists()
    assert sha(Path('/etc/ayusos/stable-update-public.pem').read_bytes())==PROD_KEY
    assert facts()['booted']==facts()['profile']
    R.mkdir(mode=0o700)
    run('openssl','genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:3072','-out',R/'sign.pem',stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    (R/'sign.pem').chmod(0o600)
    run('openssl','pkey','-in',R/'sign.pem','-pubout','-out',R/'public.pem')
    run('openssl','req','-x509','-newkey','rsa:3072','-nodes','-days','3','-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost','-addext','basicConstraints=critical,CA:TRUE','-keyout',R/'tls-private.pem','-out',R/'tls-public.pem',stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    (R/'tls-private.pem').chmod(0o600)
    run('openssl','req','-x509','-newkey','rsa:3072','-nodes','-days','3','-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost','-keyout',R/'untrusted-private.pem','-out',R/'untrusted-public.pem',stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    (R/'untrusted-private.pem').chmod(0o600)
    # Authentic production key cannot verify fixture bytes; original installed
    # trusted source checked before this isolated identity change.
    probe=b'AYUSOS SYNTHETIC ONLY'
    write(R/'test.sig',sign(probe))
    assert subprocess.run(['openssl','dgst','-sha256','-verify','/etc/ayusos/stable-update-public.pem','-signature',str(R/'test.sig')],input=probe,capture_output=True).returncode!=0
    key=sha((R/'public.pem').read_bytes())
    # No secret under /etc/nixos. Only public test cert and key.
    diffs={}
    for rel,subs in {
       'config/release-identity.json':[(PROD,LAB,1)],
       'config/stable-channel.json':[(PROD,LAB,1),(PROD_URL,URL,1),(PROD_KEY,key,1),('"autoApply":true','"autoApply":false',1)],
       'scripts/stable_update.py':[(PROD_URL,URL,1),(PROD_KEY,key,1)],
       'modules/maintenance.nix':[(PROD,LAB,5),(PROD_URL,URL,1),(PROD_KEY,key,1)],
       # Installed common.nix has literal identity assertion; adapt only
       # that literal for this separate synthetic identity, never product.
       'modules/common.nix':[(PROD,LAB,1)],
       }.items():diffs[rel]=patch(S/rel,subs)
    old=(S/'config/stable-public.pem').read_bytes()
    write(S/'config/stable-public.pem',(R/'public.pem').read_bytes(),0o644)
    diffs['config/stable-public.pem']=dict(before=sha(old),after=key)
    # Profile adds only fixture CA; local original hardware/config and lock
    # unchanged. Certificate is public and deliberately guest-specific.
    profile=ROOT/'ayusos-profile.nix'
    old=profile.read_bytes();assert old.rstrip().endswith(b'}')
    cert=(R/'tls-public.pem').read_text()
    assert "''" not in cert
    new=old.rstrip()[:-1]+("\n  security.pki.certificates = [ ''\n"+cert+"'' ];\n}\n").encode()
    write(profile,new,0o644)
    diffs['local-profile-public-CA']=dict(before=sha(old),after=sha(new))
    write(R/'trust-diff.json',canon(diffs))
    # Actual Nix module assertions must evaluate before expensive test
    # fixture rebuild, including distinct identity and exact synthetic key.
    evaluated=run('nix','eval','--raw','--no-write-lock-file','path:/etc/nixos#nixosConfigurations.ayusos.config.system.build.toplevel.drvPath',capture_output=True,text=True,timeout=600).stdout.strip()
    assert re.fullmatch(r'/nix/store/[0-9a-df-np-sv-z]{32}-[^/]+\.drv',evaluated)
    print('NATIVE_SYNTHETIC_IDENTITY_EXACT_NIX_EVAL_PASS',evaluated,flush=True)
    # No trust weakening: actual TLS validation and actual pinned RSA only.
    run('nixos-rebuild','boot','--flake','path:/etc/nixos#ayusos','--no-write-lock-file')
    print('SYNTHETIC_DISTINCT_TRUST_GENERATION_PREPARED_NO_REBOOT')
def product():
    assert installed_id()==LAB
    sys.path.insert(0,str(S/'scripts'))
    import stable_policy as P,stable_index as I,stable_files as F,update_system as U
    return P,I,F,U
def state(P,I,F):
    pin=read(ROOT/'flake.lock')['nodes']['nixpkgs']['locked']
    cat=F.catalogue(ROOT,BOOT.resolve(),0)
    managed=(S/'config/managed-packages.json').read_bytes()
    return pin,cat,managed,I.state(pin,sha(managed),sha(F.canonical(cat)))
def feed(obj,name=None):
    raw=canon(obj);sig=sign(raw);assert len(sig)==384
    if name:
        write(R/(name+'.json'),raw);write(R/(name+'.sig'),sig)
    write(R/'index.json',raw);write(R/'index.sig',sig)
def publish_saved(name):
    for suffix in ('json','sig'):write(R/('index.'+suffix),(R/(name+'.'+suffix)).read_bytes())
def locked_metadata(P, value):
    # Nix 2.35.6 metadata exposes internal fetcher "__final"; its
    # lock-file serializer drops it for backwards compatibility, as does
    # flake prefetch. Accept only the documented exact true internal flag
    # here, NEVER extend the product signed lock schema.
    if type(value) is not dict:
        raise ValueError('NATIVE_NIX_METADATA_LOCKED_NOT_OBJECT')
    candidate=dict(value)
    if '__final' in candidate:
        if candidate['__final'] is not True:
            raise ValueError('NATIVE_NIX_METADATA_FINAL_FLAG_NOT_TRUE')
        del candidate['__final']
    # Preserve strict exact six-field product admission; print names only
    # so future unexpected metadata fails closed with useful diagnostics.
    print('NATIVE_NIX_METADATA_LOCKED_FIELDS',','.join(sorted(value)),flush=True)
    P.locked(candidate)
    return candidate

def create_feed(allow_next=True,consent=False):
    P,I,F,U=product();assert facts()['booted']==facts()['profile']
    assert sha(Path('/etc/ayusos/stable-update-public.pem').read_bytes())==sha((R/'public.pem').read_bytes())
    pin,cat,managed,base=state(P,I,F);now=int(time.time())
    assert managed==b'[]\n'
    assert not Path('/run/current-system/sw/bin/tree').exists()
    write(R/'base-facts.json',canon(facts()))
    # A user-owned sentinel is not a managed source. It must survive all
    # preparations, boots and restored rollback. No actual user files used.
    user=Path('/home/rc3test');custom=user/'.config/ayusos-synthetic-retain.txt'
    assert custom.parent.is_dir() and not custom.exists()
    write(custom,b'Native synthetic user override\n',0o644)
    u=custom.parent.stat();os.chown(custom,u.st_uid,u.st_gid)
    base_pin=pin
    write(R/'base-lock.json',(ROOT/'flake.lock').read_bytes())
    # Exact official same-series revision specified by root for DISPOSABLE
    # native proof only. No guessed NAR or lastModified, no production pin.
    next_pin=None
    if allow_next:
        try:
            meta=run('nix','flake','metadata','--no-write-lock-file','--json',
                     'github:NixOS/nixpkgs/'+LAB_NEXT_PIN,capture_output=True,timeout=600)
            candidate=locked_metadata(P,P.load(meta.stdout)['locked'])
            assert candidate['rev']==LAB_NEXT_PIN and candidate['rev']!=pin['rev'] and candidate['lastModified']>pin['lastModified']
            from urllib.parse import quote
            ref='github:NixOS/nixpkgs/'+LAB_NEXT_PIN+'?narHash='+quote(candidate['narHash'],safe='')
            pref=P.load(run('nix','--option','flake-registry','','flake','prefetch','--json',ref,capture_output=True,timeout=600).stdout)
            actual=Path(pref['storePath'])
            assert actual.parent==Path('/nix/store') and actual.resolve(strict=True)==actual
            P.verify_prefetched_release(pref,actual,'26.11',candidate)
            next_pin=candidate
            write(R/'exact-upstream-pin.json',canon(dict(pin=next_pin,storePath=str(actual))))
            print('NATIVE_EXACT_OFFICIAL_TEST_PIN_VERIFIED',json.dumps(next_pin,sort_keys=True),flush=True)
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
            print('NATIVE_PIN_ONLY_PENDING_OFFICIAL_METADATA_OR_PREFETCH_UNAVAILABLE',flush=True)
    else:
        print('NATIVE_PIN_ONLY_NOT_IN_GUI_CONSENT_SCOPE' if consent else 'NATIVE_PIN_ONLY_NOT_IN_LAN_SCOPE',flush=True)
    changes=[('config/kwinrc',b'AnimationDuration=100',b'AnimationDuration=120',[],pin)]
    if next_pin is not None:changes.append((None,None,None,[],next_pin))
    changes.append(('config/dolphinrc',b'FilterBar=false',b'FilterBar=true',['tree'],next_pin or pin))
    # Timestamp AFTER actual bounded metadata prefetch; all edges historically
    # valid but expired, fresh index deliberately authorizes exact sequence.
    now=int(time.time())
    rows=[];states=[base]
    for seq,(path,before,after,packages,target_pin) in enumerate(changes,1):
        oldcat=cat.copy();files=[]
        if path is not None:
            orig=(S/path).read_bytes();assert orig.count(before)==1
            updated=orig.replace(before,after);F.validate_file(path,updated);cat[path]=sha(updated)
            files=[dict(path=path,beforeSha256=sha(orig),afterSha256=sha(updated),data=base64.b64encode(updated).decode())]
        target_managed=(json.dumps(packages,separators=(',',':'))+'\n').encode()
        edge=dict(schemaVersion=P.SCHEMA,product=P.PRODUCT,productRelease=LAB,channel=P.CHANNEL,
            approved=True,commit=sha(b'LAB ONLY')[:40],sequence=seq,issuedAt=now-300,expiresAt=now-200,
            transition=dict(kind='maintenance',fromNixos='26.11',toNixos='26.11'),previous=pin,nixpkgs=target_pin,
            managed=dict(packages=packages,previousSha256=sha(managed),sha256=sha(target_managed)),
            source=dict(previousSha256=sha(F.canonical(oldcat)),sha256=sha(F.canonical(cat)),files=files))
        digest=sha(F.canonical({k:edge[k] for k in ('productRelease','commit','previous','nixpkgs','managed','source')}))
        # SYNTHETIC-only proof fields, not actual release validation or evidence.
        edge['validation']={d:dict(candidateSha256=digest,tests={t:dict(candidateSha256=digest,**{'pass':True},evidence=sha(('SYNTHETIC NOT RELEASE '+t).encode())) for t in P.ROUTINE_TESTS}) for d in ('kde','xfce')}
        raw=canon(edge);sig=sign(raw)
        rows.append(dict(approvedAt=now-250,manifest=base64.b64encode(raw).decode(),signature=base64.b64encode(sig).decode()))
        states.append(I.state(target_pin,sha(target_managed),sha(F.canonical(cat))))
        pin=target_pin;managed=target_managed
    mk=lambda seq,issued,expires,edges,head,hseq:dict(schemaVersion=4,product=P.PRODUCT,productRelease=LAB,channel=P.CHANNEL,sequence=seq,issuedAt=issued,expiresAt=expires,base=base,head=head,baseSequence=0,headSequence=hseq,edges=edges,major=None)
    feed(mk(1,now-30,now+21600,[],base,0),'initial')
    feed(mk(2,now-300,now-200,rows,states[-1],len(rows)),'expired')
    feed(mk(2,now-20,now+21600,rows,states[-1],len(rows)),'valid')
    publish_saved('initial')
    write(R/'expected.json',canon(dict(states=states,custom=sha(custom.read_bytes()),basePin=base_pin,nextPin=next_pin,edges=len(rows))))
    print('SYNTHETIC_EXPIRED_EDGES_FRESH_SIGNED_INDEX_CREATED',len(rows))
class Handler(BaseHTTPRequestHandler):
    truncated=False
    def do_GET(self):
        fname={'/stable/index.json':'index.json','/stable/index.sig':'index.sig'}.get(self.path)
        if fname is None:self.send_error(404);return
        raw=(R/fname).read_bytes()
        self.send_response(200);self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw[:-1] if self.truncated else raw)
def server(mode='serve'):
    product()
    Handler.truncated=mode=='serve-truncated'
    srv=ThreadingHTTPServer(('127.0.0.1',18443),Handler)
    prefix='untrusted' if mode=='serve-untrusted' else 'tls'
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(R/(prefix+'-public.pem'),R/(prefix+'-private.pem'))
    srv.socket=ctx.wrap_socket(srv.socket,server_side=True)
    srv.serve_forever()
def verify_custom():
    e=read(R/'expected.json');now=facts();old=read(R/'base-facts.json')
    assert all(now[k]==old[k] for k in ('hardware','config','profileConfig'))
    current=read(ROOT/'flake.lock');original=read(R/'base-lock.json')
    pin=current['nodes']['nixpkgs']['locked']
    assert pin in [e['basePin'],e['nextPin']]
    original['nodes']['nixpkgs']['locked']=pin
    assert current==original, 'non-pin lock mutation'
    assert sha(Path('/home/rc3test/.config/ayusos-synthetic-retain.txt').read_bytes())==e['custom']
def check():
    product()
    p=run('ayusos-stable-update','--check-only',capture_output=True,text=True)
    print(p.stdout.strip())
def interrupt_after_commit():
    P,I,F,U=product()
    import stable_update as S
    notice=read(STATE/('update-notice-stable-'+LAB+'.json'))
    assert notice['sequence']==2 and notice['manualAllowed'] and notice['status']=='available'
    assert re.fullmatch(P.DIGEST,notice['manifestSha256'])
    prepared=STATE/('prepared-system-stable-'+LAB+'.json')
    journal=STATE/('update-stable-'+LAB+'.json')
    # Determine actual product path from its own constructor, not a guessed
    # fixture path. No privilege/trust bypass. Deliberate process fault only.
    local=P.identity(Path('/etc/ayusos/release-identity.json').read_bytes())
    tx=S.StableTransaction(ROOT,STATE,PROFILE,BOOT,Path('/proc/sys/kernel/random/boot_id'),local)
    assert prepared==tx.prepared
    journal=tx.journal
    original=U.atomic
    def cut(path,data,*args,**kwargs):
        if Path(path)==prepared:
            assert read(journal)['phase']=='committed'
            print('SYNTHETIC_ACTUAL_PROCESS_CUT_AFTER_DURABLE_COMMIT',flush=True)
            os._exit(73)
        return original(path,data,*args,**kwargs)
    U.atomic=cut
    sys.argv=['ayusos-stable-update','--apply',notice['manifestSha256']]
    S.main()
    raise AssertionError('expected deliberate cut absent')

def main():
    guard();phase=sys.argv[1]
    if phase=='prepare':prepare()
    elif phase=='create-feed':create_feed()
    elif phase=='create-feed-lan':create_feed(allow_next=False)
    elif phase=='create-feed-consent':create_feed(allow_next=False,consent=True)
    elif phase in ('serve','serve-truncated','serve-untrusted'):server(phase)
    elif phase=='first-edge-digest':product();print(sha(base64.b64decode(read(R/'valid.json')['edges'][0]['manifest'],validate=True)))
    elif phase in ('initial','expired','valid'):product();publish_saved(phase)
    elif phase=='tamper':product();publish_saved('valid');write(R/'index.json',(R/'index.json').read_bytes()+b' ')
    elif phase=='check':check()
    elif phase=='legacy-refusal':
        P,I,F,U=product()
        legacy=dict(product=P.PRODUCT,id='RC4-DEVELOPMENT',kind='testing',nixosRelease='26.11',updateChannel='TESTING')
        try:P.identity(canon(legacy))
        except ValueError:print('NATIVE_EXPLICIT_RC4_NOT_A_SUPPORTED_STABLE_MIGRATION')
        else:raise AssertionError('unsafe legacy acceptance')
    elif phase=='interrupt':interrupt_after_commit()
    elif phase=='facts':product();verify_custom();print(json.dumps(facts()))
    else:raise ValueError('unknown phase')
if __name__=='__main__':main()
