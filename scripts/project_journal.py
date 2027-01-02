"""LAB ONLY: durable project migration evidence and shared write-ahead journal.

Only the future immutable operator may use this under maintenance.lock, after
cryptographic verification and native preflight. This module owns storage and
phase sequencing, NOT authorization, activation, boot verification or recovery.
No CLI, no default system paths, no automatic management of a production host.
"""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import stat
import re
import project_migration as PM
import project_evidence as E
import update_system as U

PHASES=("armed","roots-ready","exchanging","source-exchanged","selecting",
        "await-voluntary-boot","confirming","seeded","committed")
NEXT={a:{b} for a,b in zip(PHASES,PHASES[1:])}
for p in PHASES[:-1]:
    NEXT.setdefault(p,set()).add("rolling-back")
NEXT["rolling-back"]={"rollback-held"}
PRIVATE_NAMES={k:"prior-"+k for k in E.PRIVATE}
LIMITS={k:(PM.LIMIT if k=="archive.zip" else 8192 if k.endswith(".sig")
           else 512*1024) for k in E.ARTIFACTS}
LIMITS.update({v:131072 for v in PRIVATE_NAMES.values()})
LIMITS["plan.json"]=2*1024*1024
LIMITS["confirmation.json"]=2*1024*1024
LIMITS["receipt.json"]=2*1024*1024
JFIELDS={"schema","kind","epoch","transactionId","planSha256","bridgeSha256","phase"}

def exists(p): return p.exists() or p.is_symlink()

def secure_directory(p,owner,*,private=False):
    st=p.lstat()
    PM.check(stat.S_ISDIR(st.st_mode) and st.st_uid==owner and p.resolve(strict=True)==p
             and not st.st_mode&0o022 and (not private or stat.S_IMODE(st.st_mode)==0o700),
             "unsafe evidence directory")

def read(path,owner,limit,*,optional=False):
    try:fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    except FileNotFoundError:
        if optional:return None
        raise
    try:
        st=os.fstat(fd)
        PM.check(stat.S_ISREG(st.st_mode) and st.st_uid==owner and st.st_nlink==1
                 and stat.S_IMODE(st.st_mode)==0o600 and 0<st.st_size<=limit,
                 "unsafe evidence file")
        with os.fdopen(fd,"rb",closefd=False) as f:raw=f.read(limit+1)
        PM.check(len(raw)==st.st_size and len(raw)<=limit,"evidence size changed")
        return raw
    finally:os.close(fd)

def put_identical(path,raw,owner,limit):
    PM.check(isinstance(raw,bytes) and 0<len(raw)<=limit,"evidence bounds")
    prior=read(path,owner,limit,optional=True)
    if prior is None:
        U.atomic(path,raw)
        prior=read(path,owner,limit)
    PM.check(prior==raw,"refuse to overwrite existing evidence")

@contextlib.contextmanager
def maintenance(state,owner):
    secure_directory(state,owner)
    fd=os.open(state/"maintenance.lock",os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        st=os.fstat(fd)
        PM.check(stat.S_ISREG(st.st_mode) and st.st_uid==owner and st.st_nlink==1
                 and not st.st_mode&0o022,"unsafe maintenance lock")
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        j=Journal(state,owner,fd)
        try:yield j
        finally:j.active=False
    finally:os.close(fd)

class Journal:
    def __init__(self,state,owner,fd):
        self.state=state;self.owner=owner;self.fd=fd;self.active=True
        self.deposit=state/"project-epoch-1"
        self.journal=state/"update.json"
        self.marker=state/"stable-protected.json"

    def secure(self):
        PM.check(self.active,"maintenance lock no longer held")
        st=os.fstat(self.fd); disk=(self.state/"maintenance.lock").lstat()
        PM.check((st.st_dev,st.st_ino)==(disk.st_dev,disk.st_ino),"maintenance lock replaced")
        secure_directory(self.state,self.owner)

    def private(self):
        self.secure()
        secure_directory(self.deposit,self.owner,private=True)

    def record(self):
        self.secure()
        raw=read(self.journal,self.owner,4096)
        j=PM.load(raw)
        PM.check(isinstance(j,dict) and set(j)==JFIELDS and type(j["schema"]) is int
                 and j["schema"]==1 and j["kind"]=="project-transaction-v1"
                 and type(j["epoch"]) is int and j["epoch"]==1
                 and isinstance(j["transactionId"],str) and re.fullmatch(r"[a-f0-9]{32}",j["transactionId"])
                 and PM.digest(j["planSha256"]) and PM.digest(j["bridgeSha256"])
                 and j["phase"] in set(PHASES)|{"rolling-back","rollback-held"},
                 "foreign or invalid shared journal")
        return j

    def store_plan(self,plan,artifacts,private):
        """May resume only a byte-identical pre-journal deposit. No overwrite."""
        self.secure()
        PM.check(not exists(self.journal) and not exists(self.marker),"maintenance already protected")
        PM.check(isinstance(plan,dict) and set(artifacts)==E.ARTIFACTS and set(private)==E.PRIVATE
                 and plan.get("artifactHashes")=={k:PM.sha(v) for k,v in artifacts.items()}
                 and plan.get("privateSnapshots")=={k:E.nullable_hash(v) for k,v in private.items()}
                 and isinstance(plan.get("transactionId"),str) and re.fullmatch(r"[a-f0-9]{32}",plan["transactionId"]),
                 "invalid plan evidence binding")
        if not exists(self.deposit):
            self.deposit.mkdir(mode=0o700)
            U.sync_dir(self.state)
        self.private()
        expected={**artifacts,**{PRIVATE_NAMES[k]:v for k,v in private.items() if v is not None},
                  "plan.json":PM.canonical(plan)}
        PM.check(set(p.name for p in self.deposit.iterdir())<=set(expected),"unexpected deposit file")
        # Plan written last; an incomplete deposit cannot be armed.
        for k,v in expected.items():put_identical(self.deposit/k,v,self.owner,LIMITS[k])
        PM.check(self.load_plan()[0]==plan,"plan roundtrip mismatch")

    def load_plan(self):
        self.private()
        plan=PM.load(read(self.deposit/"plan.json",self.owner,LIMITS["plan.json"]))
        artifacts={k:read(self.deposit/k,self.owner,LIMITS[k]) for k in E.ARTIFACTS}
        private={k:read(self.deposit/v,self.owner,LIMITS[v],optional=True)
                 for k,v in PRIVATE_NAMES.items()}
        PM.check(isinstance(plan,dict) and plan.get("artifactHashes")=={k:PM.sha(v) for k,v in artifacts.items()}
                 and plan.get("privateSnapshots")=={k:E.nullable_hash(v) for k,v in private.items()},
                 "deposit hashes changed")
        return plan,artifacts,private

    def marker_bytes(self,j):
        return PM.canonical({"kind":"project","epoch":1,"bridgeSha256":j["bridgeSha256"]})

    def arm(self,expected_plan):
        """Caller reauthenticates complete plan and *current* native preflight.
        Shared journal is durable first; old recovery rejects its foreign kind.
        Then the permanent legacy marker is durable, before roots or exchange."""
        self.secure()
        PM.check(not exists(self.journal) and not exists(self.marker),"maintenance already protected")
        plan,artifacts,_=self.load_plan()
        PM.check(plan==expected_plan,"expected verified plan differs")
        j={"schema":1,"kind":"project-transaction-v1","epoch":1,
           "transactionId":plan["transactionId"],"planSha256":PM.sha(PM.canonical(plan)),
           "bridgeSha256":PM.sha(artifacts["bridge.json"]),"phase":"armed"}
        put_identical(self.journal,PM.canonical(j),self.owner,4096)
        put_identical(self.marker,self.marker_bytes(j),self.owner,4096)
        return self.record()

    def authenticate_storage(self,expected_plan,*,repair_armed_marker=False):
        """Byte binding only. Caller still reauthenticates public signatures,
        machine/local preflight and actual native state before every mutation."""
        j=self.record()
        plan,artifacts,private=self.load_plan()
        PM.check(plan==expected_plan and j["transactionId"]==plan["transactionId"]
                 and j["planSha256"]==PM.sha(PM.canonical(plan))
                 and j["bridgeSha256"]==PM.sha(artifacts["bridge.json"]),"journal plan mismatch")
        if j["phase"]=="armed" and repair_armed_marker:
            # Only the immutable operator may request this after current native
            # state/plan verification. Never reconstruct marker at later phase.
            put_identical(self.marker,self.marker_bytes(j),self.owner,4096)
        PM.check(read(self.marker,self.owner,4096)==self.marker_bytes(j),"legacy marker mismatch")
        return j,artifacts,private

    def advance(self,expected_plan,phase,target):
        """Only following a verified operation/precondition, never a CLI."""
        j,_,_=self.authenticate_storage(expected_plan)
        PM.check(j["phase"]==phase and target in NEXT.get(phase,set()),"invalid phase transition")
        j["phase"]=target
        U.atomic(self.journal,PM.canonical(j))
        PM.check(self.record()==j,"phase persistence mismatch")

    def write_confirmation(self,expected_plan,confirmation):
        j,_,_=self.authenticate_storage(expected_plan)
        PM.check(j["phase"]=="confirming","not confirming")
        put_identical(self.deposit/"confirmation.json",PM.canonical(confirmation),self.owner,LIMITS["confirmation.json"])

    def write_receipt(self,expected_plan,receipt):
        j,_,_=self.authenticate_storage(expected_plan)
        PM.check(j["phase"]=="seeded","not seeded")
        # No commitment or journal release here. Native operator must verify
        # actual boot, seed, receipt and all roots; the next step reauthenticates.
        put_identical(self.deposit/"receipt.json",receipt,self.owner,LIMITS["receipt.json"])
