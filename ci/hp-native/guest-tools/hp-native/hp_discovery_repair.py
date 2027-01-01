"""One-time signed RC4 printer-discovery generation repair candidate.

No production entry enabled until independent/native review and real signature.
Tests generate an isolated RSA key and inject fake OS build/boot commands.
No feed, automatic updates, switch, reboot, factory reset or data migration.
"""
from pathlib import Path
import base64
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

# Independently pinned RC4 original RSA3072 PUBLIC PEM; never self-bootstrap
# trust from a public key or checksum included in the repair bundle itself.
ORIGINAL_PEM_SHA = 'f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c'
BASE = '53ce7e0708052729b4689f26026750c5a652d9e9'
CANDIDATE = 'c6d8bb7032ac46c48180971c85aa25b8de5eee91'
SOURCE = 'ayusos/modules/peripherals.nix'
BEFORE = 'd3ebd25d3288a03da5664d2b2456e9d2fead889a1f4013c6bceeea33ebc51340'
AFTER = 'f7d88151686dfaa78543a56fdf275d906746f7d4a4d70600fed124447059f433'
PIN = dict(lastModified=1798433153,narHash='sha256-QrYslaqZivGIsnmrhSal4Jb/S4zR0DQvNH4F2uDWxG0=',
           owner='NixOS',repo='nixpkgs',rev='c0e0185d28c3e3e945c9a937dc59cc1f7ea5c684',type='github')
ENABLED = False
MAX_MANIFEST = 16*1024
MAX_MODULE = 128*1024
MAX_TREE = 128*1024*1024
FIELDS = {'schemaVersion','kind','product','release','sourceCommit','targetCommit','sourcePath',
          'beforeSha256','afterSha256','nixpkgs','issuedAt','expiresAt'}

def sha(data): return hashlib.sha256(data).hexdigest()
def pairs(values):
    out=dict(values)
    if len(out)!=len(values):raise ValueError('Clave JSON duplicada.')
    return out
def load(raw):return json.loads(raw,object_pairs_hook=pairs)
def exact(data,fields):
    if not isinstance(data,dict) or set(data)!=set(fields):raise ValueError('Esquema de reparación inválido.')
def read_small(path,limit):
    with path.open('rb') as f:raw=f.read(limit+1)
    if not 0<len(raw)<=limit:raise ValueError('Fichero vacío o demasiado grande.')
    return raw
def sync_dir(path):
    fd=os.open(path,os.O_DIRECTORY|os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)
def atomic(path,data,mode=0o600):
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.repair-')
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchmod(f.fileno(),mode)
            f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path);sync_dir(path.parent)
    finally:Path(tmp).unlink(missing_ok=True)
def json_bytes(data): return json.dumps(data,sort_keys=True,separators=(',',':')).encode()
def manifest_template(now):
    return dict(schemaVersion=1,kind='hp-discovery-repair',product='AyusOS-NixOS',release='RC4-DEVELOPMENT',
                sourceCommit=BASE,targetCommit=CANDIDATE,sourcePath=SOURCE,beforeSha256=BEFORE,
                afterSha256=AFTER,nixpkgs=PIN,issuedAt=now,expiresAt=now+7*86400)

def acceptance_time(obj,now=None):
    now=int(time.time()) if now is None else now
    if (type(now) is not int or type(obj['issuedAt']) is not int or type(obj['expiresAt']) is not int
            or not obj['issuedAt']<=now<obj['expiresAt']
            or not 0<obj['expiresAt']-obj['issuedAt']<=7*86400):
        raise ValueError('Manifiesto futuro o caducado.')
    return now

def verify_bundle(manifest,signature,key,payload,*,trusted_key_sha=ORIGINAL_PEM_SHA,runner=subprocess.run,now=None):
    """Authentication before any writes to the local source or profile."""
    raw=read_small(manifest,MAX_MANIFEST)
    pem=read_small(key,8192)
    sig=read_small(signature,8192)
    target=read_small(payload,MAX_MODULE)
    if sha(pem)!=trusted_key_sha:raise ValueError('La clave no corresponde al pin RC4.')
    # Snapshot exact bytes to prevent a path substitution between hash and
    # OpenSSL. Temporary copies are non-persistent and contain public data.
    with tempfile.TemporaryDirectory(prefix='hp-repair-proof-') as tmp:
        tmp=Path(tmp);(tmp/'key').write_bytes(pem);(tmp/'sig').write_bytes(sig)
        runner(['openssl','dgst','-sha256','-verify',tmp/'key','-signature',tmp/'sig'],
               input=raw,check=True)
    obj=load(raw);exact(obj,FIELDS)
    expected=manifest_template(0)
    if any(type(obj[k])!=type(expected[k]) or obj[k]!=expected[k] for k in FIELDS-{'issuedAt','expiresAt'}):
        raise ValueError('Corrección no corresponde al candidato revisado.')
    acceptance_time(obj,now)
    if sha(target)!=AFTER:raise ValueError('Contenido de la corrección alterado.')
    return obj,target,raw,sig,pem

class Repair:
    def __init__(self,source,state,profile,booted,bootid,gcroots,*,runner=subprocess.run,fixture_root=None,fixture_key_sha=None):
        self.source,self.state,self.profile,self.booted,self.bootid,self.gcroots=map(Path,(source,state,profile,booted,bootid,gcroots))
        self.fixture_root=Path(fixture_root).resolve() if fixture_root is not None else None
        if fixture_key_sha is not None and self.fixture_root is None:
            raise ValueError('No se puede sustituir el pin de producción.')
        self.key_sha=fixture_key_sha if self.fixture_root is not None else ORIGINAL_PEM_SHA
        if not self.key_sha:raise ValueError('Fixture sin pin.')
        self.owner=os.geteuid() if self.fixture_root else 0
        self.run=runner
        self.dir=self.state/'hp-discovery-repair'
        self.record=self.dir/'transaction.json'
        self.original=self.dir/'peripherals.original.nix'
        self.target=self.dir/'peripherals.target.nix'
        self.roots=[self.gcroots/'ayusos-hp-discovery-previous',self.gcroots/'ayusos-hp-discovery-candidate']

    def secure(self,path,kind):
        info=path.lstat()
        if info.st_uid!=self.owner or info.st_mode&0o022:
            raise ValueError('Propiedad/permisos inseguros.')
        if kind=='dir' and not stat.S_ISDIR(info.st_mode):raise ValueError('Directorio no regular.')
        if kind=='file' and not stat.S_ISREG(info.st_mode):raise ValueError('Fichero no regular.')
        return info
    def resolved(self,path):return str(path.resolve(strict=True))
    def closure(self,path):
        p=Path(path);parent=self.fixture_root or Path('/nix/store')
        if p.parent!=parent or self.resolved(p)!=str(p):
            raise ValueError('Generación no canónica.')
        if not self.fixture_root and not re.fullmatch(r'[0-9a-df-np-sv-z]{32}-[^/]+',p.name):
            raise ValueError('Generación fuera del store.')
        self.secure(p,'dir')
        values={}
        for line in (p/'etc/os-release').read_text().splitlines():
            if '=' in line:
                k,v=line.split('=',1)
                if k in ('ID','AYUSOS_RELEASE','VERSION_ID'):
                    if k in values:raise ValueError('Identidad repetida.')
                    values[k]=v.strip('"')
        if values!={'ID':'ayusos','AYUSOS_RELEASE':'RC4-DEVELOPMENT','VERSION_ID':'26.11'}:
            raise ValueError('Generación ajena a RC4.')
        return p
    def selected(self):
        for p in (self.profile,self.booted):
            if not p.is_symlink() or p.lstat().st_uid!=self.owner:raise ValueError('Perfil no seguro.')
        generation=re.fullmatch(r'system-([1-9][0-9]*)-link',Path(os.readlink(self.profile)).name)
        if not generation:raise ValueError('Perfil no reconocido.')
        old=self.closure(self.resolved(self.profile))
        prior=self.profile.parent/('system-'+generation[1]+'-link')
        if not prior.is_symlink() or prior.lstat().st_uid!=self.owner or self.resolved(prior)!=str(old):
            raise ValueError('Generación anterior no disponible.')
        if self.resolved(self.booted)!=str(old):raise ValueError('Hay otro arranque preparado.')
        bid=self.bootid.read_text().strip()
        if not re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}',bid):
            raise ValueError('Arranque no identificado.')
        return old,generation[1],bid
    def tree(self,root):
        self.secure(root,'dir')
        if self.resolved(root)!=str(root):raise ValueError('Raíz de configuración no canónica.')
        result={};volume=0
        for p in sorted(root.rglob('*')):
            rel=p.relative_to(root).as_posix()
            info=p.lstat()
            if stat.S_ISLNK(info.st_mode):
                if info.st_uid!=self.owner:raise ValueError('Enlace ajeno en configuración.')
                link=os.readlink(p)
                if Path(link).is_absolute() or root not in p.resolve(strict=True).parents:
                    raise ValueError('Enlace externo: revisar configuración manualmente.')
                # Directory symlinks could hide contents, so refuse them.
                if not p.resolve(strict=True).is_file():raise ValueError('Enlace no regular.')
                result[rel]=['link',link]
            elif stat.S_ISDIR(info.st_mode):
                self.secure(p,'dir');result[rel]=['dir',stat.S_IMODE(info.st_mode)]
            elif stat.S_ISREG(info.st_mode):
                self.secure(p,'file');volume+=info.st_size
                if volume>MAX_TREE:raise ValueError('Configuración demasiado grande para reparación automática.')
                result[rel]=['file',stat.S_IMODE(info.st_mode),sha(p.read_bytes())]
            else:raise ValueError('Archivo especial en configuración.')
        return result
    def source_ok(self):
        snap=self.tree(self.source)
        p=self.source/SOURCE
        self.secure(p,'file')
        if snap.get(SOURCE,[None])[0]!='file' or sha(p.read_bytes())!=BEFORE:
            raise ValueError('Módulo modificado o ya corregido; no sobrescribir.')
        hardware='hardware-configuration.nix'
        if snap.get(hardware,[None])[0]!='file':raise ValueError('Configuración hardware no regular; revisión manual.')
        if snap.get('flake.lock',[None])[0]!='file':raise ValueError('Lock no regular.')
        if load((self.source/'flake.lock').read_bytes())['nodes']['nixpkgs']['locked']!=PIN:
            raise ValueError('Pin Nixpkgs distinto; no modificar.')
        return snap
    def other_sha(self,snapshot):
        return sha(json_bytes({k:v for k,v in snapshot.items() if k!=SOURCE}))
    def unchanged(self,snap,old,generation,bid):
        if self.tree(self.source)!=snap or self.selected()!=(old,generation,bid):
            raise ValueError('Cambios externos durante preparación; no activar.')
    @staticmethod
    def validate_eval(raw):
        c=load(raw)
        exact(c,{'avahi','nss4','nss6','ipv6','wideArea','publish','reflector','open','firewall','backend','udp','tcp','cups','share','browsed','cupsOpen','saned','rules'})
        if (c['avahi'] is not True or c['nss4'] is not True or type(c['ipv6']) is not bool
                or type(c['nss6']) is not bool or c['nss6']!=c['ipv6']
                or c['wideArea'] is not False or c['publish'] is not True or c['reflector'] is not False
                or c['open'] is not False or c['firewall'] is not True or c['backend'] not in ('iptables','nftables')
                or not isinstance(c['udp'],list) or not isinstance(c['tcp'],list)
                or any(p in c['udp'] for p in (427,5353,631)) or 631 in c['tcp']
                or c['cups']!=['localhost:631'] or c['share'] is not False or c['browsed'] is not False
                or c['cupsOpen'] is not False or c['saned'] is not False or not isinstance(c['rules'],str)):
            raise ValueError('Configuración efectiva no coincide con seguridad del candidato.')
        if c['backend']=='iptables':
            ipv4=['iptables -w -A nixos-fw -p udp -d 224.0.0.251 --sport 5353 --dport 5353 -j nixos-fw-accept',
                  'iptables -w -A nixos-fw -p udp --sport 5353 --dport 5353 -m ttl --ttl-eq 255 -m addrtype --dst-type LOCAL -j nixos-fw-accept']
            ipv6=['ip6tables -w -A nixos-fw -p udp -d ff02::fb --sport 5353 --dport 5353 -j nixos-fw-accept',
                  'ip6tables -w -A nixos-fw -p udp --sport 5353 --dport 5353 -m hl --hl-eq 255 -m addrtype --dst-type LOCAL -j nixos-fw-accept']
        else:
            ipv4=['ip daddr 224.0.0.251 udp sport 5353 udp dport 5353 accept',
                  'ip ttl 255 udp sport 5353 udp dport 5353 fib daddr type local accept']
            ipv6=['ip6 daddr ff02::fb udp sport 5353 udp dport 5353 accept',
                  'ip6 hoplimit 255 udp sport 5353 udp dport 5353 fib daddr type local accept']
        exact_rules=ipv4+(ipv6 if c['ipv6'] else [])
        # Ignore only full comment/blank lines; require exact active rules,
        # no additional statements referencing the discovery/sharing ports.
        # This is static effective-config validation, not a packet-path proof.
        lines=[' '.join(line.split()) for line in c['rules'].splitlines()
               if line.strip() and not line.lstrip().startswith('#')]
        relevant=[line for line in lines if re.search(r'(?<![0-9])(?:427|5353|631)(?![0-9])',line)]
        if sorted(relevant)!=sorted(exact_rules):
            raise ValueError('Reglas efectivas mDNS no coinciden con política delimitada.')
    def eval_stage(self,stage):
        expr='''c: { avahi=c.services.avahi.enable; nss4=c.services.avahi.nssmdns4;
        nss6=c.services.avahi.nssmdns6; ipv6=c.networking.enableIPv6;
        wideArea=c.services.avahi.wideArea; publish=c.services.avahi.settings.publish.disable-publishing;
        reflector=c.services.avahi.settings.reflector.enable-reflector;
        open=c.services.avahi.openFirewall; firewall=c.networking.firewall.enable;
        backend=c.networking.firewall.backend; udp=c.networking.firewall.allowedUDPPorts;
        tcp=c.networking.firewall.allowedTCPPorts; cups=c.services.printing.listenAddresses;
        share=c.services.printing.defaultShared; browsed=c.services.printing.browsed.enable;
        cupsOpen=c.services.printing.openFirewall; saned=c.services.saned.enable;
        rules=c.networking.firewall.extraCommands+c.networking.firewall.extraInputRules; }'''
        r=self.run(['nix','eval','--json','path:'+str(stage)+'#nixosConfigurations.ayusos.config',
                    '--no-write-lock-file','--apply',expr],check=True,capture_output=True)
        self.validate_eval(r.stdout)
    def save(self,data,phase):
        data['phase']=phase
        atomic(self.record,json_bytes(data))
    def rollback_failed(self,data,*,allow_changed_boot=False):
        """On same original boot only; never alter a running new generation."""
        if (not allow_changed_boot and self.bootid.read_text().strip()!=data['bootId'] or self.resolved(self.booted)!=data['old']):
            raise ValueError('Ya cambió el arranque: conservar diario y solicitar revisión manual.')
        if self.other_sha(self.tree(self.source))!=data['otherSha256']:
            raise ValueError('Configuración ajena cambió; conservar diario.')
        backup=self.original.read_bytes()
        if sha(backup)!=BEFORE:raise ValueError('Copia original alterada.')
        p=self.source/SOURCE
        if sha(p.read_bytes()) not in (BEFORE,AFTER):raise ValueError('Módulo ajeno alterado.')
        current=self.resolved(self.profile)
        if current not in (data['old'],data['new']):raise ValueError('Perfil ajeno; conservar diario.')
        prior=self.profile.parent/('system-'+data['generation']+'-link')
        if not prior.is_symlink() or self.resolved(prior)!=data['old']:
            raise ValueError('Enlace rollback ausente.')
        self.closure(data['old'])
        program=None
        if data['phase']=='activating' or current==data['new']:
            program=Path(data['old'])/'bin/switch-to-configuration'
            real=program.resolve(strict=True);info=self.secure(real,'file')
            if (self.fixture_root or Path('/nix/store')) not in real.parents or not info.st_mode&0o100:
                raise ValueError('Ejecutable rollback fuera del store.')
        # All recovery checks precede any profile or file mutation.
        if current==data['new']:
            self.run(['nix-env','--profile',self.profile,'--switch-generation',data['generation']],check=True)
        if program is not None:
            self.run([program,'boot'],check=True)
        if self.resolved(self.profile)!=data['old']:raise ValueError('No se restauró el perfil original.')
        atomic(p,backup,data['mode'])
        self.save(data,'restored')
    def authenticated_record(self):
        self.secure(self.dir,'dir')
        for p in (self.record,self.original,self.target,self.dir/'manifest.json',self.dir/'manifest.sig',self.dir/'public.pem'):
            info=self.secure(p,'file')
            if info.st_mode&0o077:raise ValueError('Diario o backup no privado.')
        data=load(read_small(self.record,MAX_MANIFEST))
        exact(data,{'old','new','generation','bootId','mode','otherSha256','manifestSha256','acceptedAt','phase'})
        if (type(data['acceptedAt']) is not int or data['acceptedAt']>int(time.time())
                or type(data['mode']) is not int or data['mode']&0o022 or not 0<=data['mode']<=0o777
                or data['phase'] not in ('authorized','source-written','activating','committed','restored')
                or data['old']==data['new']
                or not isinstance(data['bootId'],str) or not re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}',data['bootId'])
                or any(not isinstance(data[k],str) or not re.fullmatch(r'[a-f0-9]{64}',data[k]) for k in ('otherSha256','manifestSha256'))):
            raise ValueError('Diario no válido.')
        obj,target,raw,_,_=verify_bundle(self.dir/'manifest.json',self.dir/'manifest.sig',self.dir/'public.pem',self.target,
                        trusted_key_sha=self.key_sha,runner=self.run,now=data['acceptedAt'])
        if sha(raw)!=data['manifestSha256'] or sha(self.original.read_bytes())!=BEFORE or sha(target)!=AFTER:
            raise ValueError('Diario, manifiesto o copia de seguridad no coincide.')
        self.closure(data['old']);self.closure(data['new'])
        if not re.fullmatch(r'[1-9][0-9]*',data['generation']):
            raise ValueError('Número de generación inválido.')
        prior=self.profile.parent/('system-'+data['generation']+'-link')
        if not prior.is_symlink() or prior.lstat().st_uid!=self.owner or self.resolved(prior)!=data['old']:
            raise ValueError('Enlace anterior ausente.')
        for root,key in zip(self.roots,('old','new')):
            if root.exists() or root.is_symlink():
                if not root.is_symlink() or root.lstat().st_uid!=self.owner or self.resolved(root)!=data[key]:
                    raise ValueError('Raíz protegida alterada.')
        return data

    def recover_interrupted(self,confirm):
        """Explicit authenticated recovery; no boot or source mutation without consent."""
        lock=self.state/'maintenance.lock'
        fd=os.open(lock,os.O_NOFOLLOW|os.O_RDWR)
        try:
            self.secure(lock,'file');fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            data=self.authenticated_record()
            if data['phase'] in ('committed','restored'):
                return 'already-'+data['phase']
            def validate():
                if self.other_sha(self.tree(self.source))!=data['otherSha256']:
                    raise ValueError('Configuración ajena cambió; conservar diario.')
                for link in (self.profile,self.booted):
                    if not link.is_symlink() or link.lstat().st_uid!=self.owner:
                        raise ValueError('Enlace perfil/arranque ajeno.')
                current=self.resolved(self.profile);boot=self.resolved(self.booted)
                bid=self.bootid.read_text().strip()
                if not re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}',bid):
                    raise ValueError('Arranque no identificado.')
                module_hash=sha((self.source/SOURCE).read_bytes())
                if (current not in (data['old'],data['new']) or boot not in (data['old'],data['new'])
                        or module_hash not in (BEFORE,AFTER)):
                    raise ValueError('Estado ajeno, conservar diario.')
                if data['phase']!='activating' and current!=data['old']:
                    raise ValueError('Perfil no corresponde a fase no activada.')
                if (data['phase'] in ('source-written','activating') or module_hash==AFTER) and any(
                        not root.is_symlink() or self.resolved(root)!=data[name]
                        for root,name in zip(self.roots,('old','new'))):
                    raise ValueError('Protección incompleta después de escritura; conservar.')
                if boot==data['new']:
                    if (current!=data['new'] or data['phase']!='activating' or module_hash!=AFTER or bid==data['bootId']):
                        raise ValueError('Arranque nuevo no corresponde al diario.')
                    return 'adopt'
                # Old actually booted. Restore only original source+next boot
                # selection, never switch running system or restart it.
                return 'restore'
            action=validate()
            if not confirm():return 'cancelled'
            if self.authenticated_record()!=data or validate()!=action:
                raise ValueError('Estado cambió durante confirmación.')
            if action=='adopt':
                self.save(data,'committed')
                return 'committed-after-recovery'
            self.rollback_failed(data,allow_changed_boot=True)
            return 'restored-after-recovery'
        finally:os.close(fd)

    def restore_source_after_rollback(self,confirm):
        """Explicit restore after booting previous generation, no next boot changes."""
        lock=self.state/'maintenance.lock'
        fd=os.open(lock,os.O_NOFOLLOW|os.O_RDWR)
        try:
            self.secure(lock,'file');fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            data=self.authenticated_record()
            old,generation,bid=self.selected()
            if str(old)!=data['old'] or generation!=data['generation'] or bid==data['bootId']:
                raise ValueError('No se ha arrancado voluntariamente la generación anterior.')
            if data['phase']!='committed' or self.other_sha(self.tree(self.source))!=data['otherSha256']:
                raise ValueError('Diario o configuración ajena cambió.')
            path=self.source/SOURCE
            if sha(path.read_bytes())!=AFTER:raise ValueError('Módulo ya distinto al parche.')
            if not confirm():return 'cancelled'
            # Recheck after the user's dialog; never use stale confirmation.
            if self.authenticated_record()!=data or self.selected()!=(old,generation,bid) or self.other_sha(self.tree(self.source))!=data['otherSha256'] or sha(path.read_bytes())!=AFTER:
                raise ValueError('Cambios durante confirmación.')
            backup=self.original.read_bytes()
            if sha(backup)!=BEFORE:raise ValueError('Copia original alterada durante confirmación.')
            atomic(path,backup,data['mode'])
            self.save(data,'restored')
            # Keep durable signed backup and both GC roots until separate
            # review; do not auto-delete histories or generations.
            return 'source-restored'
        finally:os.close(fd)

    def prepare(self,manifest,signature,key,payload,confirm):
        bundle=verify_bundle(manifest,signature,key,payload,trusted_key_sha=self.key_sha,runner=self.run)
        return self._prepare(bundle,confirm)

    def _prepare(self,bundle,confirm):
        """Internal path: only called after pinned detached signature check."""
        obj,target,raw,sig,pem=bundle
        # Defensive repeat payload/source checks at transaction boundary.
        if (obj['beforeSha256']!=BEFORE or obj['afterSha256']!=AFTER or sha(target)!=AFTER):raise ValueError('Bundle no exacto.')
        for d in (self.state,self.gcroots,self.profile.parent):self.secure(d,'dir')
        lock=self.state/'maintenance.lock'
        # Verified input first. Acquire nonblocking shared lock before any source inspection.
        fd=os.open(lock,os.O_CREAT|os.O_NOFOLLOW|os.O_RDWR,0o600)
        try:
            self.secure(lock,'file');fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            if ((self.state/'update.json').exists() or (self.state/'stable-protected.json').exists()
                    or self.dir.exists() or any(p.exists() or p.is_symlink() for p in self.roots)):
                raise ValueError('Operación previa o protección pendiente; no interferir.')
            snap=self.source_ok();old,generation,bid=self.selected()
            with tempfile.TemporaryDirectory(dir=self.state,prefix='hp-stage-') as tmp:
                tmp=Path(tmp);stage=tmp/'config'
                shutil.copytree(self.source,stage,symlinks=True)
                if self.tree(stage)!=snap:raise ValueError('Copia no coincide.')
                p=stage/SOURCE;mode=snap[SOURCE][1]
                atomic(p,target,mode)
                staged=self.tree(stage)
                if self.other_sha(staged)!=self.other_sha(snap) or staged[SOURCE][2]!=AFTER:
                    raise ValueError('Cambio fuera del módulo autorizado.')
                self.eval_stage(stage)
                flake='path:'+str(stage)+'#ayusos'
                self.run(['nixos-rebuild','build','--flake',flake,'--no-write-lock-file'],cwd=tmp,check=True)
                new=self.closure(self.resolved(tmp/'result'))
                if new==old:raise ValueError('No se construyó una generación diferente.')
                def check_stage():
                    if self.tree(stage)!=staged or self.closure(self.resolved(tmp/'result'))!=new:
                        raise ValueError('Cambio externo en staging o generación construida.')
                self.unchanged(snap,old,generation,bid)
                check_stage()
                if not confirm():return 'cancelled'
                self.unchanged(snap,old,generation,bid)
                check_stage()
                self.eval_stage(stage)
                check_stage()
                accepted=acceptance_time(obj)
                # Backup and roots durable before modifying the original module.
                self.dir.mkdir(mode=0o700);sync_dir(self.state)
                atomic(self.original,(self.source/SOURCE).read_bytes())
                atomic(self.target,target)
                atomic(self.dir/'manifest.json',raw);atomic(self.dir/'manifest.sig',sig);atomic(self.dir/'public.pem',pem)
                data=dict(old=str(old),new=str(new),generation=generation,bootId=bid,mode=mode,
                          otherSha256=self.other_sha(snap),manifestSha256=sha(raw),acceptedAt=accepted)
                self.save(data,'authorized')
                for root,closure in zip(self.roots,(old,new)):
                    root.symlink_to(closure);sync_dir(self.gcroots)
                try:
                    self.unchanged(snap,old,generation,bid)
                    check_stage()
                    if acceptance_time(obj)<accepted:raise ValueError('Reloj retrocedió.')
                    atomic(self.source/SOURCE,target,mode)
                    self.save(data,'source-written')
                    self.save(data,'activating')
                    check_stage()
                    if acceptance_time(obj)<accepted or self.selected()!=(old,generation,bid):
                        raise ValueError('Vigencia o perfil cambió.')
                    if self.other_sha(self.tree(self.source))!=data['otherSha256'] or sha((self.source/SOURCE).read_bytes())!=AFTER:
                        raise ValueError('Configuración externa cambió.')
                    self.run(['nixos-rebuild','boot','--flake',flake,'--no-write-lock-file'],cwd=tmp,check=True)
                    check_stage()
                    if self.resolved(self.profile)!=str(new) or self.resolved(self.booted)!=str(old):
                        raise ValueError('Perfil preparado diferente o arranque cambió.')
                    if self.other_sha(self.tree(self.source))!=data['otherSha256'] or sha((self.source/SOURCE).read_bytes())!=AFTER:
                        raise ValueError('Configuración externa cambió.')
                    self.save(data,'committed')
                except Exception:
                    self.rollback_failed(self.authenticated_record())
                    raise
                return 'prepared-for-voluntary-boot'
        finally:os.close(fd)

def main():
    # Keep intentionally inert until reviewed native transaction, signature
    # and user authorization. No command-line override for trust or lab paths.
    if not ENABLED:
        raise SystemExit('Candidato privado inactivo; requiere firma y validación nativa antes de uso.')
    raise SystemExit('Entrada de producción aún no conectada.')
if __name__=='__main__':main()
