"""Stable coordinator candidate, not installed or enabled in RC4.

The production caller must hold /var/lib/ayusos/maintenance.lock. No activation
is possible through the RC4 packaging: release identity is development and the
stable configuration file is absent. Major transitions are notices only.
"""
import json
import base64
import os
from pathlib import Path
import tempfile
import re
import stat
import time

import stable_policy as P
import update_system as U


class StableTransaction(U.Update):
    """Reuse the reviewed next-boot journal, with stricter stable identity."""
    def __init__(self, source, state, profile, booted, boot_id, local, *, gcroots=Path("/nix/var/nix/gcroots"), fixture_root=None):
        # This constructor is private to the stable entry point. The legacy
        # updater CLI and CHANNELS are deliberately untouched.
        self.local=P.identity(json.dumps(local).encode())
        super().__init__(source,state,profile,booted,boot_id=boot_id,channel=U.CURRENT_CHANNEL)
        self.channel=P.CHANNEL
        suffix='-stable-'+self.local['id']
        self.cache=state/('verified'+suffix+'.json')
        self.sequence=state/('update-sequence'+suffix)
        self.check=state/('check'+suffix+'.json')
        self.prepared=state/('prepared-system'+suffix+'.json')
        self.notice=state/('update-notice'+suffix+'.json')
        # No CLI accepts a fixture root; native production always uses the
        # direct Nix store. Test doubles explicitly constrain to temp root.
        self.fixture_root=Path(fixture_root).resolve(strict=True) if fixture_root is not None else None
        self.owner=os.geteuid() if self.fixture_root is not None else 0
        self.gcroots=gcroots
        self.hold=state/'stable-protected.json'
        self.root_pair=[gcroots/('ayusos'+suffix+'-'+name) for name in ('previous','candidate')]

    def set_trust(self,key,config_raw):
        if self.fixture_root is None:
            resolved=key.resolve(strict=True)
            info=resolved.stat()
            if (not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022):
                raise ValueError('Clave pública local no segura.')
        self.trust=(key,config_raw)
        return P.channel_config(config_raw,self.local,key.read_bytes())

    def secure_dir(self,path):
        info=path.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid!=self.owner or info.st_mode&0o022
                or self.resolved(path)!=str(path)):
            raise ValueError('Directorio protegido no canónico o inseguro.')

    def secure_private(self,path):
        if not path.exists() and not path.is_symlink(): return
        info=path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=self.owner or info.st_mode&0o077:
            raise ValueError('Fichero privado no regular o inseguro.')

    def secure_state(self):
        for link in (self.profile,self.booted):
            if not link.is_symlink() or link.lstat().st_uid!=self.owner:
                raise ValueError('Enlace de perfil/arranque no seguro.')
        for path in (self.state,self.gcroots,self.profile.parent):
            self.secure_dir(path)
        for path in (self.hold,self.cache,self.sequence,self.prepared,self.journal):
            self.secure_private(path)

    def verify_closure(self,value):
        path=Path(value)
        parent=self.fixture_root or Path('/nix/store')
        if (path.parent!=parent or self.resolved(path)!=str(path)
                or (self.fixture_root is None and not re.fullmatch(r'[0-9a-df-np-sv-z]{32}-[^/]+',path.name))):
            raise ValueError('Closure fuera del store directo autorizado.')
        self.secure_dir(path)
        P.verify_generation(path,self.local)

    def verify_rollback_program(self,old):
        program=Path(old)/'bin/switch-to-configuration'
        real=program.resolve(strict=True)
        allowed=self.fixture_root or Path('/nix/store')
        if allowed not in real.parents:
            raise ValueError('Programa de recuperación fuera del store.')
        info=real.stat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid!=self.owner or info.st_mode&0o022
                or not info.st_mode&0o100):
            raise ValueError('Programa de recuperación no seguro.')

    def verify_prior_link(self,generation,old):
        P.require(r'[1-9][0-9]*',generation)
        prior=self.profile.parent/('system-'+generation+'-link')
        if (not prior.is_symlink() or prior.lstat().st_uid!=self.owner
                or self.resolved(prior)!=old):
            raise ValueError('Generación anterior ausente o sustituida.')
        self.verify_closure(old)

    def _protected(self):
        self.secure_state()
        if not self.hold.exists():
            if any(p.is_symlink() or p.exists() for p in self.root_pair):
                raise ValueError('Raíces de GC imprevistas; conservar.')
            return None
        if self.hold.stat().st_size>512*1024:
            raise ValueError('Registro protegido demasiado grande.')
        record=P.load(self.hold.read_bytes())
        P.exact(record,{'productRelease','old','new','generation','bootId','sequence','beforeSha256','afterSha256','managedSha256','manifestSha256','keySha256','observedAt','manifest','signature','releaseAuthorized'})
        if record['productRelease']!=self.local['id']:
            raise ValueError('Protección de otra release.')
        P.require(r'[1-9][0-9]*',record['generation'])
        P.require(U.BOOT_ID,record['bootId'])
        if type(record['sequence']) is not int or not 1<=record['sequence']<=U.MAX_SEQUENCE:
            raise ValueError('Secuencia protegida no válida.')
        for k in ('beforeSha256','afterSha256','managedSha256','manifestSha256','keySha256'): P.require(P.DIGEST,record[k])
        if type(record['releaseAuthorized']) is not bool:
            raise ValueError('Autorización protegida inválida.')
        for root,key in zip(self.root_pair,('old','new')):
            if root.exists() or root.is_symlink():
                if not root.is_symlink() or root.lstat().st_uid!=self.owner or self.resolved(root)!=record[key]:
                    raise ValueError('Raíz de GC manipulada; conservar.')
        return record

    def protect(self,old,new,generation):
        current=self._protected()
        record=dict(productRelease=self.local['id'],old=old,new=new,generation=generation,
                    bootId=self.boot_identity(),releaseAuthorized=False,**self.binding)
        if current is None:
            # Marker precedes roots: the existing cleanup service refuses
            # cleanup even if interrupted before the roots are all created.
            U.atomic(self.hold,json.dumps(record).encode())
        else:
            # The identical authenticated manifest may be observed again later
            # in the SAME boot after an interrupted protect() before journal.
            record['observedAt']=current['observedAt']
            if record!=current:
                raise ValueError('Existe una actualización protegida; requiere confirmación.')
        for root,key in zip(self.root_pair,('old','new')):
            if not root.is_symlink():
                root.symlink_to(record[key])
                U.sync_dir(self.gcroots)
            if self.resolved(root)!=record[key]:
                raise ValueError('No se pudo fijar la raíz de GC.')

    def authenticate_hold(self,current,key,config_raw):
        config=self.set_trust(key,config_raw)
        if config['keySha256']!=current['keySha256']:
            raise ValueError('Clave de aprobación local distinta.')
        raw=base64.b64decode(current['manifest'],validate=True)
        signature=base64.b64decode(current['signature'],validate=True)
        if U.sha(raw)!=current['manifestSha256'] or len(signature)>U.MAX_SIGNATURE:
            raise ValueError('Prueba autenticada manipulada.')
        with tempfile.TemporaryDirectory(dir=self.state) as tmp:
            sig=Path(tmp)/'release.sig'
            sig.write_bytes(signature)
            release=P.verify(raw,sig,key,self.local,observed_at=current['observedAt'])
        if (not release['approved'] or release['transition']['kind']!='maintenance'
                or release['sequence']!=current['sequence']):
            raise ValueError('La prueba no corresponde a una revisión aprobada.')
        return release

    def validate_watermark(self,current,*,allow_newer=True):
        """Validate root-owned observed watermark without lowering it."""
        self.secure_private(self.cache)
        seen=P.load(self.cache.read_bytes())
        P.exact(seen,{'productRelease','channel','sequence','sha256','observedAt'})
        P.require(P.DIGEST,seen['sha256'])
        if (seen['productRelease']!=self.local['id'] or seen['channel']!=P.CHANNEL
                or type(seen['sequence']) is not int
                or not current['sequence']<=seen['sequence']<=U.MAX_SEQUENCE
                or not allow_newer and seen['sequence']!=current['sequence']
                or type(seen['observedAt']) is not int
                or not current['observedAt']<=seen['observedAt']<=int(time.time())
                or (seen['sequence']==current['sequence'] and seen['sha256']!=current['manifestSha256'])):
            raise ValueError('Watermark incompatible con revisión protegida.')
        return seen

    def recover_orphan(self,key,config_raw):
        """Explicit abandon of *unactivated* protected candidate, not GC.

        The old generation must still be both booted and selected with exact
        original configuration. Never use after a prepared/committed update.
        """
        if self.journal.exists():
            raise ValueError('Diario pendiente; reconciliar primero.')
        current=self._protected()
        if (not current or current['releaseAuthorized'] or not self.boot_identity()
                or self.resolved(self.booted)!=current['old']
                or self.resolved(self.profile)!=current['old']):
            raise ValueError('La generación original no es la arrancada y seleccionada.')
        self.verify_prior_link(current['generation'],current['old'])
        self.verify_closure(current['new'])
        release=self.authenticate_hold(current,key,config_raw)
        applied=int(self.sequence.read_text()) if self.sequence.exists() else 0
        prepared=self.prepared_record()
        self.validate_watermark(current)
        if (not 0<=applied<current['sequence'] or (prepared and prepared['sequence']>=current['sequence'])):
            raise ValueError('La secuencia puede corresponder a una transacción ya preparada.')
        self.check_managed_path()
        lock=self.lock.read_bytes()
        if (U.sha(lock)!=current['beforeSha256']
                or P.load(lock)['nodes']['nixpkgs']['locked']!=release['previous']
                or U.sha(self.managed.read_bytes())!=release['managed']['previousSha256']):
            raise ValueError('Configuración original distinta, conservar raíces.')
        # Only known GC roots; previous generation link never touched. No
        # systemd command, no nix-env, no nix-store --gc or generation removal.
        for root in self.root_pair:
            root.unlink(missing_ok=True)
            U.sync_dir(self.gcroots)
        self.hold.unlink()
        U.sync_dir(self.state)

    def confirm_booted(self,key,config_raw):
        """Explicit root action, reauthenticate the *applied* release first."""
        if self.journal.exists():
            raise ValueError('Diario pendiente.')
        current=self._protected()
        if (not current or not self.boot_identity() or self.boot_identity()==current['bootId']
                or self.resolved(self.booted)!=current['new']
                or self.resolved(self.profile)!=current['new']):
            raise ValueError('La nueva generación no está arrancada.')
        # Require the canonical previous generation link and both native
        # identities. No writes on any incompatible/missing evidence.
        self.verify_prior_link(current['generation'],current['old'])
        self.verify_closure(current['new'])
        if not current['releaseAuthorized'] and any(self.resolved(root)!=current[name]
                     for root,name in zip(self.root_pair,('old','new'))):
            raise ValueError('Faltan raíces protegidas.')
        release=self.authenticate_hold(current,key,config_raw)
        self.validate_watermark(current)
        if int(self.sequence.read_text())!=current['sequence']:
            raise ValueError('Secuencia aplicada incompatible.')
        self.check_managed_path()
        lock=self.lock.read_bytes()
        if (U.sha(lock)!=current['afterSha256']
                or P.load(lock)['nodes']['nixpkgs']['locked']!=release['nixpkgs']
                or self.managed.read_text()!=P.package_data(release)):
            raise ValueError('Configuración aplicada distinta a la aprobada.')
        prepared=self.prepared_record()
        if (not prepared or prepared['target']!=current['new']
                or prepared['sequence']!=current['sequence']
                or prepared['preparedBootId']!=current['bootId']
                or not current['observedAt']<=prepared['preparedAt']<=int(time.time())):
            raise ValueError('Registro preparado incompatible.')
        # Durable explicit consent before unlink. After interruption, repeat
        # every validation; only then resume missing root removal.
        if not current['releaseAuthorized']:
            current['releaseAuthorized']=True
            U.atomic(self.hold,json.dumps(current).encode())
        for root in self.root_pair:
            root.unlink(missing_ok=True)
            U.sync_dir(self.gcroots)
        self.hold.unlink()
        U.sync_dir(self.state)

    def publish_result(self,result):
        if result not in U.NOTICE_STATUSES | {'major-review-required','rollback-held'}:
            raise ValueError('Estado estable no admitido.')
        checked=int(time.time())
        seen=P.load(self.cache.read_bytes()) if self.cache.exists() else {}
        seq=seen.get('sequence')
        # Major warning never offers a reboot; an explicitly prepared
        # maintenance generation can be queried again after this notice.
        reboot=dict(rebootNeeded=False)
        if result not in {'major-review-required','rollback-held','error'}:
            reboot=self.reboot_info()
            if self.boot_fallback():
                result,reboot='rollback-held',dict(rebootNeeded=False)
        payload=dict(status=result,checkedAt=checked,**reboot)
        if self.boot_identity():
            payload['bootId']=self.boot_identity()
        if type(seq) is int and 1<=seq<=U.MAX_SEQUENCE:
            payload['sequence']=seq
        U.atomic(self.notice,json.dumps(payload).encode(),0o644)

    def refresh_notice(self):
        if self.boot_fallback():
            self.publish_result('rollback-held')
        elif self.reboot_info()['rebootNeeded']:
            self.publish_result('prepared-for-boot')
        elif self.prepared_record() and self.resolved(self.booted)==self.prepared_record()['target']:
            self.publish_result('applied')
        # Otherwise preserve old notice; stale boot IDs are rejected by client.

    def apply(self,candidate,sequence,*,managed=None,expected=None,release=None,require_ac=False):
        if managed is None or expected is None or release is None:
            raise ValueError('Faltan datos de revisión autenticada.')
        self.binding=dict(**self.authenticated,sequence=sequence,beforeSha256=U.sha(expected.encode()),
                          afterSha256=U.sha(candidate.encode()),
                          managedSha256=U.sha(json.dumps(managed).encode()))
        try:
            super().apply(candidate,sequence,managed=managed,expected=expected,
                          release=release,require_ac=require_ac)
        finally:
            del self.binding

    def validate_stage(self, old, new, generation):
        self.secure_state()
        self.verify_prior_link(generation,old)
        if self.resolved(self.profile)!=old:
            raise ValueError('Perfil seleccionado distinto al anterior.')
        self.verify_closure(new)
        self.protect(old,new,generation)

    def save(self,data,phase):
        data['productRelease']=self.local['id']
        super().save(data,phase)

    def recover(self):
        self.secure_state()
        if self.journal.exists():
            data=P.load(self.journal.read_bytes())
            if (data.get('channel')!=P.CHANNEL
                    or data.get('productRelease')!=self.local['id']):
                raise ValueError('Diario ajeno. No se modifica.')
            P.exact(data,{'old','new','generation','before','after','sequence','channel',
                         'preparedBootId','managed','productRelease','phase'})
            if type(data['sequence']) is not int or not 1<=data['sequence']<=U.MAX_SEQUENCE:
                raise ValueError('Secuencia de diario incorrecta.')
            P.require(r'[1-9][0-9]*',data['generation'])
            self.verify_prior_link(data['generation'],data['old'])
            self.verify_closure(data['new'])
            hold=self._protected()
            if (not hold or hold['releaseAuthorized'] or any(hold[key]!=data[key] for key in ('old','new','generation'))
                    or hold['bootId']!=data['preparedBootId']
                    or hold['sequence']!=data['sequence']
                    or hold['beforeSha256']!=U.sha(data['before'].encode())
                    or hold['afterSha256']!=U.sha(data['after'].encode())
                    or hold['managedSha256']!=U.sha(json.dumps(data['managed']).encode())
                    or any(self.resolved(root)!=data[key] for root,key in zip(self.root_pair,('old','new')))):
                raise ValueError('Diario y raíces protegidas no coinciden.')
            if data['phase']=='prepared' and (self.resolved(self.profile)!=data['old']
                    or self.lock.read_text()!=data['before']
                    or self.managed.read_text()!=data['managed'][0]):
                raise ValueError('Fase preparada incompatible con estado local.')
            if data['phase']=='committed' and (self.resolved(self.profile)!=data['new']
                    or self.lock.read_text()!=data['after']
                    or self.managed.read_text()!=data['managed'][1]):
                raise ValueError('Fase confirmada incompatible con estado local.')
            previous=int(self.sequence.read_text()) if self.sequence.exists() else 0
            self.validate_watermark(hold,allow_newer=False)
            if not 0<=previous<=data['sequence']:
                raise ValueError('Diario no corresponde a la secuencia autenticada.')
            if not hasattr(self,'trust'):
                raise ValueError('Falta clave local para verificar diario.')
            approved=self.authenticate_hold(hold,*self.trust)
            before, after=P.load(data['before'].encode()),P.load(data['after'].encode())
            candidate=json.loads(data['before'])
            P.locked(before['nodes']['nixpkgs']['locked'])
            P.locked(after['nodes']['nixpkgs']['locked'])
            candidate['nodes']['nixpkgs']['locked']=after['nodes']['nixpkgs']['locked']
            if (before['nodes']['nixpkgs']['locked']!=approved['previous']
                    or after['nodes']['nixpkgs']['locked']!=approved['nixpkgs']
                    or U.sha(data['managed'][0].encode())!=approved['managed']['previousSha256']
                    or data['managed'][1]!=P.package_data(approved)):
                raise ValueError('Diario no corresponde a manifiesto autenticado.')
            if candidate!=after:
                raise ValueError('Cambio ajeno al pin en diario.')
            if (not isinstance(data['managed'],list) or len(data['managed'])!=2
                    or not all(isinstance(s,str) for s in data['managed'])):
                raise ValueError('Catálogo de diario inválido.')
            if data['phase']=='activating':
                self.verify_rollback_program(data['old'])
        super().recover()


def check_once(tx, key, config_raw, *, download=U.download, prefetch=P.verify_nixpkgs_release):
    """One local trusted-channel check. Caller holds the maintenance lock."""
    config=tx.set_trust(key,config_raw)
    tx.recover()
    if not tx.boot_identity():
        raise ValueError('Arranque no identificado.')
    if tx.boot_fallback():
        return 'rollback-held'
    raw,signature=download(config['url'])
    with tempfile.TemporaryDirectory(dir=tx.state) as tmp:
        sig=Path(tmp)/'release.sig'
        sig.write_bytes(signature)
        release=P.verify(raw,sig,key,tx.local)
    tx.check_managed_path()
    before=tx.lock.read_text()
    lock=P.load(before.encode())
    old=tx.resolved(tx.profile)
    booted=tx.resolved(tx.booted)
    generation=Path(os.readlink(tx.profile)).name.split('-')[1]
    prior=tx.profile.parent/('system-'+generation+'-link')
    seen=P.load(tx.cache.read_bytes()) if tx.cache.exists() else None
    applied=int(tx.sequence.read_text()) if tx.sequence.exists() else 0
    catalog=tx.managed.read_text()
    action,watermark=P.decision(release,local=tx.local,config=config,raw=raw,seen=seen,
                 applied=applied,now=int(time.time()),old_lock=lock['nodes']['nixpkgs']['locked'],
                 old_catalog=catalog,booted=booted,selected=old,
                 previous_generation=tx.resolved(prior),on_ac=U.on_ac_power())
    # Durable anti-replay watermark precedes any preparation/build.
    U.atomic(tx.cache,json.dumps(watermark).encode())
    if action!='prepare':
        # No sequence write during mere check. Existing prepared record remains.
        return action
    tx.verify_prior_link(generation,old)
    if tx.resolved(tx.profile)!=old:
        raise ValueError('Perfil anterior ya no seleccionado.')
    prefetch(release['nixpkgs'],tx.local['nixosRelease'])
    lock['nodes']['nixpkgs']['locked']=release['nixpkgs']
    try:
        tx.authenticated=dict(manifest=base64.b64encode(raw).decode(),
                              signature=base64.b64encode(signature).decode(),
                              manifestSha256=U.sha(raw),keySha256=config['keySha256'],
                              observedAt=watermark['observedAt'])
        tx.apply(json.dumps(lock),release['sequence'],managed=(catalog,P.package_data(release)),
                 expected=before,release=release,require_ac=True)
    except U.PowerUnavailable:
        return 'available'
    finally:
        tx.__dict__.pop('authenticated',None)
    return 'prepared-for-boot'


def main():
    """Root-only candidate entry: refuse RC4, Live and testing coexistence.

    Not wired to a systemd unit or packaged in this phase. The no-feed guard
    is repeated here so direct invocation of an uninstalled script is inert.
    """
    import fcntl
    import sys
    if os.geteuid()!=0 or Path('/etc/ayusos/live').exists():
        raise SystemExit('Sólo sistema estable instalado.')
    etc=Path('/etc/ayusos')
    if (etc/'testing-channel.json').exists() or not (etc/'stable-channel.json').is_file():
        raise SystemExit('Canal estable inactivo o testing presente.')
    local=P.identity((etc/'release-identity.json').read_bytes())
    state=Path('/var/lib/ayusos')
    if sys.argv[1:] not in ([],['--recover'],['--confirm-booted'],['--recover-orphan']):
        raise SystemExit('Argumento no admitido.')
    with (state/'maintenance.lock').open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return
        tx=StableTransaction(Path('/etc/nixos'),state,Path('/nix/var/nix/profiles/system'),
                             Path('/run/booted-system'),Path('/proc/sys/kernel/random/boot_id'),local)
        if sys.argv[1:]==['--recover-orphan']:
            tx.recover_orphan(etc/'stable-update-public.pem',(etc/'stable-channel.json').read_bytes())
            return
        if sys.argv[1:]==['--confirm-booted']:
            tx.confirm_booted(etc/'stable-update-public.pem',(etc/'stable-channel.json').read_bytes())
            return
        if sys.argv[1:]:
            tx.set_trust(etc/'stable-update-public.pem',(etc/'stable-channel.json').read_bytes())
            tx.recover()
            tx.refresh_notice()
            return
        try:
            result=check_once(tx,etc/'stable-update-public.pem',(etc/'stable-channel.json').read_bytes())
            tx.publish_result(result)
            print(result)
        except Exception:
            tx.publish_result('error')
            raise

if __name__=='__main__': main()
