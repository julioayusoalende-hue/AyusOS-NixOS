"""LAB ONLY: authenticated installed-source preparation and snapshot proof.

The caller must hold the real maintenance flock and supply the result of the
original-key bridge verifier; no CLI, activation, reboot or production paths.
"""
import os
import ctypes
import stat
import shutil
from pathlib import Path
import tempfile
import project_migration as PM
import stable_files as F
import update_system as U

PREFIX="ayusos"

def require(ok, message):
    if not ok:
        raise ValueError(message)

def inspect_tree(root, owner):
    # Use the actual 1.0 outer snapshot contract. Never follow a symlink
    # outside the tree, accept unsafe ownership, or discard special files.
    result=F.snapshot(root,owner)
    for name,row in result.items():
        path=root/name
        require(path.lstat().st_dev==root.stat().st_dev, "nested mount requires review")
        # These attributes cannot be represented in the existing snapshot
        # format. Fail closed rather than silently dropping ACLs, flags, etc.
        require(not os.listxattr(path, follow_symlinks=False),
                "extended attributes require separate migration review")
        if row[0]=="file":
            require(path.lstat().st_nlink==1, "hard-linked config requires review")
        if not (name==PREFIX or name.startswith(PREFIX+"/")) and row[0]=="link":
            target=path.resolve(strict=True)
            require(root/PREFIX not in target.parents, "outer link into managed payload")
    require(result.get(PREFIX)==["dir",0o755], "managed payload root must be canonical")
    payload={name[len(PREFIX)+1:]:row for name,row in result.items() if name.startswith(PREFIX+"/")}
    require(all(row[0] in ("dir","file") and PM.path_valid(name)
                for name,row in payload.items()), "installed payload invalid")
    return result,payload

def create_stage(source, parent, archive, verified, *, owner):
    """Make a *new* sibling stage under an already authenticated parent.

    'verified' is the real bridge output (not a caller's JSON). The later
    root transaction must authenticate the signed bundle itself, bind this
    snapshot to its journal, and repeat verify_stage before atomic exchange.
    """
    source=Path(source);parent=Path(parent)
    require(source.parent==parent and source.resolve(strict=True)==source and parent.resolve(strict=True)==parent,
            "stage must be a canonical sibling")
    pstat=parent.lstat()
    require(stat.S_ISDIR(pstat.st_mode) and pstat.st_uid==owner and not pstat.st_mode&0o022,
            "unsafe configuration parent")
    require(parent.stat().st_dev==source.stat().st_dev, "cross-device configuration root")
    require(not os.listxattr(source,follow_symlinks=False), "configuration root attributes")
    before,old_payload=inspect_tree(source,owner)
    m=verified["manifest"]
    require(PM.sha(PM.canonical(old_payload))==m["previousSourceSha256"],"old payload differs")
    inv,contents=PM.archive_inventory(archive)
    require(PM.sha(archive)==m["archiveSha256"] and len(archive)==m["archiveBytes"]
            and PM.sha(PM.canonical(inv))==m["targetSourceSha256"]
            and PM.catalogue(inv,contents)==m["targetCatalogueSha256"],"candidate differs")
    for path in PM.PROTECTED:
        require(path in old_payload and inv.get(path)==old_payload[path], "protected payload changed")
    outer={name:row for name,row in before.items() if not name.startswith(PREFIX+"/")}
    expected={**outer,**{PREFIX+"/"+name:row for name,row in inv.items()}}
    # tempfile directory is created with mode 0700. Keep it private during
    # copying; the actual sibling tree inside it is later exchanged only
    # with a separately verified transaction adapter.
    holder=Path(tempfile.mkdtemp(prefix=".ayusos-project-stage-",dir=parent))
    stage=holder/"source"
    try:
        # Copy only outer machine-owned state via the audited source snapshot.
        # The managed payload is created exclusively from the verified bytes.
        shutil.copytree(source,stage,symlinks=True,
                        ignore=lambda d,n: [PREFIX] if Path(d)==source else [])
        (stage/PREFIX).mkdir(mode=0o755)
        (stage/PREFIX).chmod(0o755)
        for name,row in sorted(inv.items()):
            dest=stage/PREFIX/name
            if row[0]=="dir":
                dest.mkdir(mode=0o755)
                dest.chmod(0o755)
            else:
                fd=os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,row[1])
                with os.fdopen(fd,"wb") as stream:
                    stream.write(contents[name]);stream.flush()
                    os.fchmod(stream.fileno(),row[1]);os.fsync(stream.fileno())
        # Flush every regular file and directory, including preserved outer
        # device-specific configuration. The source remains untouched.
        for path in sorted(stage.rglob("*"),reverse=True):
            if path.is_symlink():continue
            if path.is_dir():U.sync_dir(path)
            else:
                fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
                try:os.fsync(fd)
                finally:os.close(fd)
        U.sync_dir(stage);U.sync_dir(holder);U.sync_dir(parent)
        require(stat.S_IMODE(stage.stat().st_mode)==stat.S_IMODE(source.stat().st_mode),"root directory mode changed")
        require(stage.stat().st_dev==source.stat().st_dev,"stage on another filesystem")
        actual,actual_payload=inspect_tree(stage,owner)
        require(actual==expected and actual_payload==inv,"staged source differs")
        require(inspect_tree(source,owner)[0]==before,"source changed during copy")
        return stage,{"before":F.snapshot_digest(before),"after":F.snapshot_digest(expected),
                      "outer":F.snapshot_digest(outer),
                      "rootMode":stat.S_IMODE(source.stat().st_mode)}
    except BaseException:
        shutil.rmtree(holder)
        U.sync_dir(parent)
        raise

def verify_stage(source,stage,proof,*,owner,phase):
    require(phase in ("before","after"),"unknown phase")
    require(source.stat().st_dev==stage.stat().st_dev and
            stat.S_IMODE(source.stat().st_mode)==stat.S_IMODE(stage.stat().st_mode)==proof["rootMode"],
            "root device or mode mismatch")
    first,_=inspect_tree(source,owner); second,_=inspect_tree(stage,owner)
    other="after" if phase=="before" else "before"
    require(F.snapshot_digest(first)==proof[phase] and F.snapshot_digest(second)==proof[other],
            "snapshot mismatch")
    for snap in (first,second):
        outer={name:row for name,row in snap.items() if not name.startswith(PREFIX+"/")}
        require(F.snapshot_digest(outer)==proof["outer"],"outer local configuration mismatch")


def exchange_stage(source,stage,proof,*,owner,phase):
    """LAB ONLY: exactly one reversible exchange; caller journals BEFORE.

    The native adapter must retain both dirs and record/sync its phase under
    lock. No fallback to a pair of renames, and no removal of either tree.
    """
    verify_stage(source,stage,proof,owner=owner,phase=phase)
    require(source.parent.resolve(strict=True)==source.parent
            and stage.parent.resolve(strict=True)==stage.parent,
            "noncanonical parent")
    for parent in (source.parent,stage.parent):
        info=parent.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid==owner and not info.st_mode&0o022,
                "unsafe exchange parent")
    require(stage.parent.parent==source.parent and stage.parent.name.startswith(".ayusos-project-stage-"),
            "unexpected staging holder")
    require(stat.S_IMODE(stage.parent.stat().st_mode)==0o700,"staging holder is not private")
    call=ctypes.CDLL(None,use_errno=True).renameat2
    call.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint]
    call.restype=ctypes.c_int
    if call(-100,os.fsencode(source),-100,os.fsencode(stage),2)!=0:
        err=ctypes.get_errno()
        raise OSError(err,os.strerror(err))
    U.sync_dir(source.parent);U.sync_dir(stage.parent)
    verify_stage(source,stage,proof,owner=owner,phase="after" if phase=="before" else "before")
