"""Constrained signed declarative source updates. No arbitrary paths or commands."""
import base64
import configparser
import hashlib
import json
import re
import stat
from pathlib import Path

import update_system as U

PREFIX = "ayusos/"
CATALOG = "ayusos/stable-managed-source.json"
PATHS_FILE = "config/stable-source-paths.json"
DIGEST = r"[0-9a-f]{64}"
MAX_FILE = 16 * 1024
MAX_TREE = 128 * 1024 * 1024
MAX_ENTRIES = 8192
ALLOWED_FILES = {
    "config/kwinrc": {
        "Plugins": {k: "bool" for k in ("scaleEnabled", "glideEnabled", "fadeEnabled",
                    "maximizeEnabled", "magiclampEnabled", "squashEnabled", "fullscreenEnabled",
                    "windowapertureEnabled", "eyeonscreenEnabled", "slideEnabled", "fadedesktopEnabled")},
        "Effect-scale": {"Duration": "duration", "InScale": "scale", "OutScale": "scale"},
        "Effect-magiclamp": {"AnimationDuration": "duration"},
    },
    "config/dolphinrc": {
        "General": {**{k: "bool" for k in ("RememberOpenedTabs", "OpenExternallyCalledFolderInNewTab",
                    "ShowFullPathInTitlebar", "FilterBar", "AlwaysShowTabBar", "ShowCloseButtonOnTabs",
                    "OpenNewTabAfterLastTab", "SplitView")}, "TabStyle": "tab", "CloseSplitViewChoice": "split"},
        "ContextMenu": {k: "bool" for k in ("ShowOpenInNewTab", "ShowOpenInNewWindow",
                    "ShowOpenInSplitView", "ShowOpenTerminal", "ShowAddToPlaces", "ShowViewMode",
                    "ShowCopyToOtherSplitView", "ShowCopyLocation", "ShowDuplicateHere")},
    },
}

def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def validate_file(name, raw):
    if name not in ALLOWED_FILES or not 0 < len(raw) <= MAX_FILE:
        raise ValueError("Fichero declarativo no admitido.")
    # No interpolation, continuation, KConfig expansion/immutability markers,
    # commands or arbitrary sections. Only recognized exact scalar values.
    text = raw.decode("utf-8")
    if any(ord(c) < 32 and c != "\n" for c in text):
        raise ValueError("Caracteres de control no admitidos.")
    for line in text.splitlines():
        if line and not line.startswith("#") and not re.fullmatch(r"\[[A-Za-z0-9-]+\]|[A-Za-z0-9]+=[A-Za-z0-9.]+", line):
            raise ValueError("Sintaxis declarativa no admitida.")
    config = configparser.ConfigParser(interpolation=None, strict=True, delimiters=("=",), comment_prefixes=("#",))
    config.optionxform = str
    try:
        config.read_string(text)
    except configparser.Error as exc:
        raise ValueError("Configuración declarativa inválida.") from exc
    schema = ALLOWED_FILES[name]
    if config.defaults() or set(config.sections()) != set(schema):
        raise ValueError("Secciones declarativas no admitidas.")
    for section, keys in schema.items():
        if set(config[section]) != set(keys):
            raise ValueError("Claves declarativas no admitidas.")
        for key, typ in keys.items():
            value = config[section][key]
            valid = (typ == "bool" and value in ("true", "false")
                or typ == "duration" and bool(re.fullmatch(r"[1-9][0-9]{0,3}", value)) and 25 <= int(value) <= 1000
                or typ == "scale" and bool(re.fullmatch(r"(?:0\.[0-9]{1,2}|1(?:\.0{1,2})?)", value)) and .1 <= float(value) <= 1
                or typ == "tab" and value in ("AutoSize", "Fixed")
                or typ == "split" and value in ("ActiveView", "InactiveView"))
            if not valid:
                raise ValueError("Valor declarativo no admitido.")
    if name == "config/kwinrc":
        # Do not activate competing animation effects in one category.
        plugins = config["Plugins"]
        for group in (("scaleEnabled","glideEnabled","fadeEnabled"), ("magiclampEnabled","squashEnabled"),
                      ("windowapertureEnabled","eyeonscreenEnabled"), ("slideEnabled","fadedesktopEnabled")):
            if sum(plugins[k] == "true" for k in group) > 1:
                raise ValueError("Efectos incompatibles.")
    return raw

def source_spec(obj):
    if not isinstance(obj, dict) or set(obj) != {"previousSha256", "sha256", "files"}:
        raise ValueError("Catálogo de revisión no admitido.")
    for key in ("previousSha256", "sha256"):
        if not isinstance(obj[key], str) or not re.fullmatch(DIGEST, obj[key]):
            raise ValueError("Hash de catálogo inválido.")
    rows = obj["files"]
    if not isinstance(rows, list) or len(rows) > len(ALLOWED_FILES):
        raise ValueError("Lista declarativa no admitida.")
    result = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"path", "beforeSha256", "afterSha256", "data"}:
            raise ValueError("Entrada declarativa no admitida.")
        path = row["path"]
        if not isinstance(path, str) or path not in ALLOWED_FILES or path in result:
            raise ValueError("Ruta declarativa duplicada o ajena.")
        for key in ("beforeSha256", "afterSha256"):
            if not isinstance(row[key], str) or not re.fullmatch(DIGEST, row[key]):
                raise ValueError("Hash de fichero inválido.")
        if not isinstance(row["data"], str) or len(row["data"]) > (MAX_FILE * 4 // 3 + 4):
            raise ValueError("Contenido declarativo demasiado grande.")
        raw = base64.b64decode(row["data"], validate=True)
        if base64.b64encode(raw).decode() != row["data"] or sha(raw) != row["afterSha256"] or row["beforeSha256"] == row["afterSha256"]:
            raise ValueError("Contenido declarativo no corresponde al hash.")
        validate_file(path, raw)
        result[path] = raw
    if list(result) != sorted(result):
        raise ValueError("Orden declarativo no canónico.")
    if bool(rows) == (obj["previousSha256"] == obj["sha256"]):
        raise ValueError("Catálogo anterior y destino no corresponden a cambios.")
    return result

def secure_regular(root, rel, owner):
    p = root / rel
    if p.resolve(strict=True) != p:
        raise ValueError("Fichero gestionado fuera del árbol.")
    info = p.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != owner or info.st_mode & 0o022:
        raise ValueError("Fichero gestionado inseguro.")
    return p, stat.S_IMODE(info.st_mode)

def snapshot(root, owner):
    root = Path(root)
    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != owner or info.st_mode & 0o022 or root.resolve(strict=True) != root:
        raise ValueError("Raíz declarativa insegura.")
    result = {}
    total = 0
    for p in sorted(root.rglob("*")):
        if len(result) >= MAX_ENTRIES:
            raise ValueError("Árbol declarativo demasiado grande.")
        rel = p.relative_to(root).as_posix()
        info = p.lstat()
        mode = stat.S_IMODE(info.st_mode)
        if info.st_uid != owner:
            raise ValueError("Configuración de otro propietario.")
        if stat.S_ISLNK(info.st_mode):
            target = p.resolve(strict=True)
            if root not in target.parents or not target.is_file() or Path(p.readlink()).is_absolute():
                raise ValueError("Enlace externo o no regular.")
            result[rel] = ["link", str(p.readlink())]
        elif info.st_mode & 0o022:
            raise ValueError("Configuración modificable por terceros.")
        elif stat.S_ISDIR(info.st_mode):
            result[rel] = ["dir", mode]
        elif stat.S_ISREG(info.st_mode):
            total += info.st_size
            if total > MAX_TREE:
                raise ValueError("Árbol declarativo demasiado grande.")
            result[rel] = ["file", mode, sha(p.read_bytes())]
        else:
            raise ValueError("Ruta declarativa especial.")
    return result

def catalogue(root, closure, owner):
    # The catalog is generated by Nix in the actual immutable closure.
    c = closure / "etc" / CATALOG
    info = c.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != owner or info.st_mode & 0o022 or info.st_size > 512*1024:
        raise ValueError("Catálogo firmado de origen inseguro.")
    resolved = c.resolve(strict=True)
    if owner == 0 and not str(resolved).startswith("/nix/store/"):
        raise ValueError("Catálogo fuera del store.")
    actual = json.loads(c.read_bytes(), object_pairs_hook=U.unique_object)
    paths, _ = secure_regular(root, PREFIX+PATHS_FILE, owner)
    names = json.loads(paths.read_bytes())
    if not isinstance(names, list) or not names or names != sorted(set(names)) or set(actual) != set(names):
        raise ValueError("Inventario gestionado no coincide.")
    for name in names:
        if (not isinstance(name, str) or not re.fullmatch(r"(?:assets|config|modules|packages|scripts)/[A-Za-z0-9_./+ -]+", name)
                or any(x in (".", "..", "") for x in name.split("/"))):
            raise ValueError("Nombre de catálogo inválido.")
        p, _ = secure_regular(root, PREFIX+name, owner)
        if not isinstance(actual[name], str) or not re.fullmatch(DIGEST,actual[name]) or sha(p.read_bytes()) != actual[name]:
            raise ValueError("Configuración gestionada modificada localmente.")
    return actual

def closure_catalogue(closure, expected, owner):
    c=closure/"etc"/CATALOG
    info=c.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid!=owner or info.st_mode&0o022 or info.st_size>512*1024:
        raise ValueError("Catálogo de destino inseguro.")
    if owner==0 and not str(c.resolve(strict=True)).startswith("/nix/store/"):
        raise ValueError("Catálogo de destino fuera del store.")
    actual=json.loads(c.read_bytes(),object_pairs_hook=U.unique_object)
    if sha(canonical(actual))!=expected:
        raise ValueError("Catálogo construido distinto del firmado.")
    return actual

def plan(root, closure, release, owner):
    spec=release["source"]
    updates=source_spec(spec)
    current=catalogue(root,closure,owner)
    if sha(canonical(current))!=spec["previousSha256"]:
        raise ValueError("Base de catálogo distinta.")
    target=dict(current)
    rows=[]
    for row in spec["files"]:
        name=row["path"]
        if current.get(name)!=row["beforeSha256"]:
            raise ValueError("Base local declarativa distinta.")
        p,mode=secure_regular(root,PREFIX+name,owner)
        old=p.read_bytes()
        validate_file(name,old)
        rows.append(dict(path=PREFIX+name,mode=mode,before=base64.b64encode(old).decode(),after=row["data"]))
        target[name]=row["afterSha256"]
    if sha(canonical(target))!=spec["sha256"]:
        raise ValueError("Catálogo objetivo no corresponde a ficheros firmados.")
    return rows, current, target

def validate_rows(rows, release):
    source_spec(release["source"])
    signed=release["source"]["files"]
    if not isinstance(rows,list) or len(rows)!=len(signed):
        raise ValueError("Diario declarativo inválido.")
    for row, expected in zip(rows,signed):
        if not isinstance(row,dict) or set(row)!={"path","mode","before","after"} or row["path"]!=PREFIX+expected["path"] or row["after"]!=expected["data"] or type(row["mode"]) is not int or row["mode"]&0o022 or not 0<=row["mode"]<=0o777:
            raise ValueError("Diario declarativo no coincide.")
        old=base64.b64decode(row["before"],validate=True)
        if base64.b64encode(old).decode()!=row["before"] or sha(old)!=expected["beforeSha256"]:
            raise ValueError("Base de diario manipulada.")
        validate_file(expected["path"],old)

def apply_rows(root, rows, which, owner):
    for row in rows:
        path,mode=secure_regular(root,row["path"],owner)
        current=path.read_bytes()
        before=base64.b64decode(row["before"],validate=True);after=base64.b64decode(row["after"],validate=True)
        if mode!=row["mode"] or current not in (before,after):
            raise ValueError("Fichero declarativo cambió durante transacción.")
        U.atomic(path,before if which=="before" else after,mode)

def snapshot_digest(snap):
    return sha(canonical(snap))

def make_proof(root, closure, release, owner, lock_before, lock_after, packages_before, packages_after):
    rows, current, target = plan(root,closure,release,owner)
    original=snapshot(root,owner)
    changes=rows+[
        dict(path="flake.lock",mode=0o644,before=base64.b64encode(lock_before.encode()).decode(),after=base64.b64encode(lock_after.encode()).decode()),
        dict(path="ayusos/config/managed-packages.json",mode=0o644,before=base64.b64encode(packages_before.encode()).decode(),after=base64.b64encode(packages_after.encode()).decode()),
    ]
    prospective=dict(original)
    for row in changes:
        path,mode=secure_regular(root,row["path"],owner)
        if mode!=row["mode"] or original[row["path"]]!=["file",mode,sha(base64.b64decode(row["before"],validate=True))]:
            raise ValueError("Configuración base incompatible.")
        prospective[row["path"]]=["file",mode,sha(base64.b64decode(row["after"],validate=True))]
    return dict(rows=rows,changes=changes,beforeSha256=snapshot_digest(original),afterSha256=snapshot_digest(prospective),
                unaffectedSha256=snapshot_digest({k:v for k,v in original.items() if k not in {r["path"] for r in changes}}),
                catalogueBefore=sha(canonical(current)),catalogueAfter=sha(canonical(target)))

def verify_proof(proof, release):
    if not isinstance(proof,dict) or set(proof)!={"rows","changes","beforeSha256","afterSha256","unaffectedSha256","catalogueBefore","catalogueAfter"}:
        raise ValueError("Registro de configuración inválido.")
    for key in ("beforeSha256","afterSha256","unaffectedSha256","catalogueBefore","catalogueAfter"):
        if not isinstance(proof[key],str) or not re.fullmatch(DIGEST,proof[key]):
            raise ValueError("Hash de configuración inválido.")
    validate_rows(proof["rows"],release)
    if proof["catalogueBefore"]!=release["source"]["previousSha256"] or proof["catalogueAfter"]!=release["source"]["sha256"]:
        raise ValueError("Registro de catálogo ajeno.")
    changes=proof["changes"]
    if not isinstance(changes,list) or len(changes)!=len(proof["rows"])+2 or changes[:-2]!=proof["rows"]:
        raise ValueError("Registro de ficheros ajeno.")
    for row,path in zip(changes[-2:],("flake.lock","ayusos/config/managed-packages.json")):
        if not isinstance(row,dict) or set(row)!={"path","mode","before","after"} or row["path"]!=path or type(row["mode"]) is not int or row["mode"]!=0o644:
            raise ValueError("Registro de base ajeno.")
        for k in ("before","after"):
            if not isinstance(row[k],str) or len(row[k])>512*1024 or base64.b64encode(base64.b64decode(row[k],validate=True)).decode()!=row[k]:
                raise ValueError("Registro de base mal codificado.")
    lock,packages=changes[-2:]
    before,after=(json.loads(base64.b64decode(lock[k],validate=True),object_pairs_hook=U.unique_object) for k in ("before","after"))
    candidate=json.loads(base64.b64decode(lock["before"],validate=True),object_pairs_hook=U.unique_object)
    candidate["nodes"]["nixpkgs"]["locked"]=release["nixpkgs"]
    if before["nodes"]["nixpkgs"]["locked"]!=release["previous"] or after!=candidate:
        raise ValueError("Cambio ajeno al pin firmado.")
    if sha(base64.b64decode(packages["before"],validate=True))!=release["managed"]["previousSha256"] or base64.b64decode(packages["after"],validate=True)!=U.package_data(release).encode():
        raise ValueError("Catálogo de paquetes ajeno.")

def verify_tree(root, proof, owner, phase):
    snap=snapshot(root,owner)
    changes=proof["changes"]; paths={r["path"] for r in changes}
    if snapshot_digest({k:v for k,v in snap.items() if k not in paths})!=proof["unaffectedSha256"]:
        raise ValueError("Configuración externa cambió; conservar protección.")
    before=dict(snap);after=dict(snap)
    for row in changes:
        name=row["path"]; mode=row["mode"]
        b=["file",mode,sha(base64.b64decode(row["before"],validate=True))]
        a=["file",mode,sha(base64.b64decode(row["after"],validate=True))]
        if snap.get(name) not in (b,a) or (phase=="before" and snap[name]!=b) or (phase=="after" and snap[name]!=a):
            raise ValueError("Fichero gestionado no corresponde a la fase.")
        before[name]=b;after[name]=a
    if snapshot_digest(before)!=proof["beforeSha256"] or snapshot_digest(after)!=proof["afterSha256"]:
        raise ValueError("Instantánea de recuperación no coincide.")
