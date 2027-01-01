"""Phase A+B: isolated stable policy candidate. Not a system updater.

No entry point activates a feed, changes profiles, runs builds, or reboots.
Major transitions are signed notices only; approval requires future migration
logic, not a boolean or the existing RC maintenance transaction.
"""
import json
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import quote
import stable_files as F

from update_system import (BASE_TESTS, RC2_TESTS, RC2_KDE_TESTS, RC3_TESTS,
                           RC3_XFCE_TESTS, MAX_MANIFEST, MAX_SIGNATURE,
                           MAX_SEQUENCE, MAX_AGE, freshness, package_data, sha, unique_object)

PRODUCT = 'AyusOS-NixOS'
CHANNEL = 'STABLE'
SCHEMA = 3
LEGACY_LAB_SCHEMA = 2
INDEX_SCHEMA = 4
ROUTINE_TESTS = ('build-closure','desktop-session','branding-defaults','network-printing','package-launchers','signed-maintenance','signature-replay','rollback-generation','interrupted-update','maintenance-guards','preserve-user')
STABLE_TESTS = ('avatar-persistence', 'hplip-native', 'bazaar-install-remove',
                'calamares-uefi-luks2', 'offline-first-boot', 'plain-btrfs',
                'signed-maintenance', 'rollback-generation', 'interrupted-update',
                'signature-replay', 'major-blocked', 'physical-live')
RELEASE_ID = r'[1-9][0-9]*\.[0-9]+(?:\.[0-9]+)?-STABLE'
NIXOS_RELEASE = r'[0-9]{2}\.(?:05|11)'
DIGEST = r'[a-f0-9]{64}'
REV = r'[a-f0-9]{40}'
BASE_FIELDS = {'schemaVersion','product','productRelease','channel','approved',
               'commit','sequence','issuedAt','expiresAt','transition'}


def exact(obj, fields):
    if not isinstance(obj, dict) or set(obj) != set(fields):
        raise ValueError('Esquema estable no admitido.')


def require(pattern, value):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError('Valor no admitido en el canal estable.')


def load(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object)


def identity(raw):
    obj = load(raw)
    exact(obj, {'product','id','kind','nixosRelease','updateChannel'})
    require(RELEASE_ID, obj['id'])
    require(NIXOS_RELEASE, obj['nixosRelease'])
    if (obj['product'],obj['kind'],obj['updateChannel']) != (PRODUCT,'stable',CHANNEL):
        raise ValueError('Instalación ajena al canal estable.')
    return obj


def channel_config(raw, local, key_bytes):
    obj = load(raw)
    fields={'schemaVersion','product','productRelease','nixosRelease','channel','url','keySha256','minSequence','autoApply'}
    if isinstance(obj,dict) and obj.get('schemaVersion')==INDEX_SCHEMA:fields.add('minEdgeSequence')
    exact(obj,fields)
    if (type(obj['schemaVersion']) is not int or obj['schemaVersion'] not in (SCHEMA,LEGACY_LAB_SCHEMA,INDEX_SCHEMA)
            or obj['product'] != PRODUCT or obj['productRelease'] != local['id']
            or obj['nixosRelease'] != local['nixosRelease'] or obj['channel'] != CHANNEL
            or type(obj['autoApply']) is not bool
            or type(obj['minSequence']) is not int
            or not 1 <= obj['minSequence'] <= MAX_SEQUENCE
            or sha(key_bytes) != obj['keySha256']):
        raise ValueError('Configuración o clave estable incorrecta.')
    if obj['schemaVersion']==INDEX_SCHEMA and (type(obj['minEdgeSequence']) is not int or not 1<=obj['minEdgeSequence']<=MAX_SEQUENCE):
        raise ValueError('Secuencia mínima de arista inválida.')
    require(r'https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:/[A-Za-z0-9._~-]+)*', obj['url'])
    if any(p in ('.','..') for p in obj['url'].split('/')):
        raise ValueError('Ruta del canal incorrecta.')
    return obj


def locked(obj):
    exact(obj, {'type','owner','repo','rev','narHash','lastModified'})
    if ((obj['type'],obj['owner'],obj['repo']) != ('github','NixOS','nixpkgs')
            or type(obj['lastModified']) is not int or obj['lastModified'] <= 0):
        raise ValueError('Pin Nixpkgs inválido.')
    require(REV,obj['rev'])
    require(r'sha256-[a-zA-Z0-9+/]{43}=',obj['narHash'])


def verify(raw, signature, key, local, *, observed_at=None):
    """Authenticate exact signed bytes, then validate strict stable schema."""
    if not 0 < len(raw) <= MAX_MANIFEST or not 0 < signature.stat().st_size <= MAX_SIGNATURE:
        raise ValueError('Tamaño de manifiesto o firma inválido.')
    subprocess.run(['openssl','dgst','-sha256','-verify',key,'-signature',signature],
                   input=raw,check=True)
    obj = load(raw)
    if not isinstance(obj, dict) or type(obj.get('approved')) is not bool:
        raise ValueError('Manifest inválido.')
    revision_fields = {'previous','nixpkgs','managed','source','validation'} if obj.get('schemaVersion')==SCHEMA else {'previous','nixpkgs','managed','images'}
    exact(obj, BASE_FIELDS | (revision_fields if obj['approved'] else set()))
    if observed_at is None:
        freshness(obj)
    else:
        # Confirm a previously prepared generation, not a new update. The
        # exact signed bytes had to be fresh when accepted; expiry afterwards
        # cannot convert an already installed release into a new authorization.
        now=int(time.time())
        if (type(observed_at) is not int or type(obj['issuedAt']) is not int
                or type(obj['expiresAt']) is not int
                or not obj['issuedAt']<=observed_at<obj['expiresAt']
                or obj['expiresAt']-obj['issuedAt']>MAX_AGE or observed_at>now):
            raise ValueError('Fecha histórica de autenticación inválida.')
    if (type(obj['schemaVersion']) is not int or obj['schemaVersion'] not in (SCHEMA,LEGACY_LAB_SCHEMA)
            or (obj['channel'],obj['product'],obj['productRelease']) != (CHANNEL,PRODUCT,local['id'])
            or type(obj['sequence']) is not int or not 1 <= obj['sequence'] <= MAX_SEQUENCE):
        raise ValueError('Entrega no válida para la identidad local.')
    require(REV,obj['commit'])
    transition = obj['transition']
    exact(transition, {'kind','fromNixos','toNixos'})
    for k in ('fromNixos','toNixos'):
        require(NIXOS_RELEASE,transition[k])
    if transition['fromNixos'] != local['nixosRelease']:
        raise ValueError('Origen de migración distinto al sistema local.')
    if transition['kind'] == 'major':
        if transition['fromNixos'] >= transition['toNixos'] or obj['approved']:
            raise ValueError('Migración mayor: aprobación automática prohibida.')
        return obj
    if transition['kind'] != 'maintenance' or transition['fromNixos'] != transition['toNixos']:
        raise ValueError('Una revisión no puede cambiar la versión de NixOS.')
    if not obj['approved']:
        return obj
    locked(obj['previous'])
    locked(obj['nixpkgs'])
    if (obj['nixpkgs']['lastModified'] < obj['previous']['lastModified']
            or (obj['nixpkgs']['rev'] == obj['previous']['rev'] and obj['nixpkgs'] != obj['previous'])):
        raise ValueError('Retroceso o pin inconsistente.')
    exact(obj['managed'], {'packages','previousSha256','sha256'})
    package_data(obj)
    if obj['schemaVersion']==SCHEMA:
        F.source_spec(obj['source'])
        candidate=F.sha(F.canonical({k:obj[k] for k in ('productRelease','commit','previous','nixpkgs','managed','source')}))
        exact(obj['validation'],{'kde','xfce'})
        for desktop,proof in obj['validation'].items():
            exact(proof,{'candidateSha256','tests'})
            if proof['candidateSha256']!=candidate:
                raise ValueError('Pruebas de candidato distinto.')
            exact(proof['tests'],ROUTINE_TESTS)
            for result in proof['tests'].values():
                exact(result,{'candidateSha256','pass','evidence'})
                require(DIGEST,result['evidence'])
                if result['candidateSha256']!=candidate or result['pass'] is not True:
                    raise ValueError('Prueba de revisión ausente o distinta.')
        return obj
    exact(obj['images'], {'kde','xfce'})
    for desktop,image in obj['images'].items():
        exact(image, {'sha256','tests'})
        require(DIGEST,image['sha256'])
        required = BASE_TESTS + RC2_TESTS + RC3_TESTS + STABLE_TESTS
        required += RC2_KDE_TESTS + ('physical-magic-lamp',) if desktop == 'kde' else RC3_XFCE_TESTS
        exact(image['tests'], required)
        for result in image['tests'].values():
            exact(result, {'sha256','pass','evidence'})
            require(DIGEST,result['evidence'])
            if result['sha256'] != image['sha256'] or result['pass'] is not True:
                raise ValueError('Prueba ausente o de otra imagen.')
    return obj


def decision(obj, *, local, config, raw, seen, applied, now, old_lock, old_catalog,
             booted, selected, previous_generation, on_ac, fallback=False, source_matches=True, source_base=True):
    """Pure policy; caller must persist watermark atomically *before* action.

    'prepare' only authorizes the next validation/build phase, never activation.
    The persisted watermark must be loaded from root-only state and separate
    from RC channels. A replay may repeat check-only, not re-stage applied data.
    """
    seq = obj['sequence']
    if type(applied) is not int or not 0 <= applied <= MAX_SEQUENCE:
        raise ValueError('Secuencia aplicada no válida.')
    if seq < max(config['minSequence'], applied):
        raise ValueError('Secuencia anterior.')
    if seen is not None:
        exact(seen, {'productRelease','channel','sequence','sha256','observedAt'})
        if (seen['productRelease'] != local['id'] or seen['channel'] != CHANNEL
                or type(seen['sequence']) is not int or not 1 <= seen['sequence'] <= MAX_SEQUENCE
                or type(seen['observedAt']) is not int or now < seen['observedAt']
                or seq < seen['sequence']
                or (seq == seen['sequence'] and sha(raw) != seen['sha256'])):
            raise ValueError('Reutilización de secuencia, canal o reloj atrasado.')
        require(DIGEST,seen['sha256'])
    watermark = dict(productRelease=local['id'],channel=CHANNEL,sequence=seq,
                     sha256=sha(raw),observedAt=now)
    if fallback:
        return 'rollback-held', watermark
    if obj['transition']['kind'] == 'major':
        return 'major-review-required', watermark
    if not obj['approved']:
        return 'pending', watermark
    matches = old_lock == obj['nixpkgs'] and old_catalog == package_data(obj) and source_matches
    if seq == applied:
        if not matches:
            raise ValueError('Secuencia aplicada no coincide con la base local.')
        return 'current', watermark
    if not matches and (old_lock != obj['previous']
                        or sha(old_catalog.encode()) != obj['managed']['previousSha256'] or not source_base):
        raise ValueError('Pin o catálogo local incompatible.')
    if matches:
        return 'current', watermark
    if not config['autoApply'] or not on_ac or not booted or booted != selected or previous_generation != booted:
        return 'available', watermark
    return 'prepare', watermark


def verify_prefetched_release(result, source, expected, target):
    """Validate locked NAR identity and actual source release, not declaration."""
    if result.get('hash') != target['narHash'] or Path(result['storePath']) != source:
        raise ValueError('El NAR obtenido no coincide con el pin.')
    version = (source / '.version').resolve(strict=True)
    if source.resolve(strict=True) not in version.parents or not version.is_file():
        raise ValueError('Metadatos de versión fuera del origen fijado.')
    with version.open('rb') as f:
        actual = f.read(32)
    if actual.decode('ascii').strip() != expected:
        raise ValueError('La versión real de Nixpkgs no coincide.')


def verify_nixpkgs_release(target, expected):
    locked(target)
    ref = 'github:NixOS/nixpkgs/' + target['rev'] + '?narHash=' + quote(target['narHash'],safe='')
    result = load(subprocess.run(['nix','--option','flake-registry','','flake','prefetch',
                                  '--json',ref],capture_output=True,check=True,timeout=600).stdout)
    source = Path(result['storePath'])
    if source.parent != Path('/nix/store') or source.resolve(strict=True) != source:
        raise ValueError('Origen prefijado fuera del store.')
    verify_prefetched_release(result,source,expected,target)


def verify_generation(closure, expected_identity):
    if identity((closure/'etc/ayusos/release-identity.json').read_bytes()) != expected_identity:
        raise ValueError('La generación no pertenece a esta identidad estable.')
    # The closure must prove both the distro identity and native NixOS version.
    values = {}
    for line in (closure/'etc/os-release').read_text().splitlines():
        if '=' in line:
            key,value = line.split('=',1)
            if key in ('VERSION_ID','AYUSOS_RELEASE'):
                if key in values:
                    raise ValueError('Versión duplicada en la generación.')
                values[key] = value.strip('"')
    if values != {'VERSION_ID':expected_identity['nixosRelease'],'AYUSOS_RELEASE':expected_identity['id']}:
        raise ValueError('Versión real de la generación no coincide.')


def verify_prior_generation(profile, generation, closure, local):
    """Check concrete rollback link immediately before a future transaction.

    A future orchestrator repeats this under the shared maintenance lock before
    staging and recovering. This helper intentionally performs no activation.
    """
    require(r'[1-9][0-9]*', generation)
    prior = profile.parent / ('system-' + generation + '-link')
    if not prior.is_symlink() or prior.resolve(strict=True) != closure.resolve(strict=True):
        raise ValueError('Desapareció la generación anterior; no se prepara la actualización.')
    if profile.resolve(strict=True) != closure.resolve(strict=True):
        raise ValueError('El perfil seleccionado no coincide con la generación del arranque.')
    verify_generation(closure, local)
