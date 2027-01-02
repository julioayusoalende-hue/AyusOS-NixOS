#!/usr/bin/env python3
"""Stable desktop consumer: signed-check status only, explicit manual action.
Never updates automatically itself, never runs arbitrary privileged commands.
"""
from __future__ import annotations
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import time
import update_notifications as base

TITLE=base.TITLE
CHECK_SERVICE="ayusos-stable-check.service"
ROOT_COMMAND="@STABLE_ROOT_COMMAND@"
SYSTEMCTL="@SYSTEMCTL@"
PKEXEC="/run/wrappers/bin/pkexec"
ZENITY="@ZENITY@"
MAX_AGE=36*3600
STATUS=base.STABLE_STATUSES|{"confirm-needed"}
REASONS={"manual-review","power","prepared-profile","rollback-held","not-approved","major-review","busy","protected"}
MESSAGES=dict(base.STABLE_MESSAGES,**{
    "confirm-needed":("Confirma el arranque correcto","Si todo funciona correctamente tras el reinicio, confirma el arranque para finalizar la actualización. Si algo falla, conserva la generación anterior y consulta el soporte."),
})
REASON_TEXT={
    "manual-review":"La actualización firmada necesita tu autorización.",
    "power":"Conecta el equipo a la corriente y vuelve a comprobar.",
    "prepared-profile":"Ya hay una generación preparada; comprueba el estado antes de continuar.",
    "rollback-held":"La generación anterior se conserva. No se preparará otra actualización automáticamente.",
    "not-approved":"Todavía no hay una entrega aprobada.",
    "major-review":"Se revisará la nueva versión antes de ofrecer una migración.",
    "busy":"Hay otra tarea de mantenimiento. Vuelve a comprobar más tarde.",
    "protected":"Hay una generación protegida pendiente de revisión. Consulta el estado; no se preparará otra actualización.",
}
ACTION_LABEL={"apply":"Preparar actualización","confirm":"Confirmar arranque","reboot":"Reiniciar ahora","check":"Comprobar ahora"}
@dataclass(frozen=True)
class Notice(base.Notice):
    manifest_sha:str|None=None
    manual_allowed:bool=False
    reason:str|None=None

def parse_notice(raw:bytes)->Notice:
    if not raw or len(raw)>base.MAX_BYTES:raise ValueError("invalid size")
    obj=base._json(raw)
    if type(obj) is not dict or obj.get("status") not in STATUS:raise ValueError("invalid status")
    allowed={"status","checkedAt","rebootNeeded","bootId","sequence","rebootSequence","rebootTarget","manifestSha256","manualAllowed","reason"}
    if not set(obj)<=allowed:raise ValueError("invalid schema")
    digest=obj.get("manifestSha256")
    if "manifestSha256" in obj and not base._target_digest(digest):raise ValueError("invalid digest")
    manual=obj.get("manualAllowed",False)
    reason=obj.get("reason")
    if type(manual) is not bool or ("reason" in obj and reason not in REASONS):raise ValueError("invalid eligibility")
    if manual and (obj["status"]!="available" or not base._target_digest(digest) or not base._positive_int(obj.get("sequence")) or obj.get("rebootNeeded") or reason not in (None,"manual-review")):
        raise ValueError("invalid manual eligibility")
    basic={k:v for k,v in obj.items() if k not in {"manifestSha256","manualAllowed","reason"}}
    if obj["status"]=="confirm-needed":
        if obj.get("rebootNeeded") or not base._positive_int(obj.get("sequence")):raise ValueError("invalid confirmation notice")
        basic["status"]="current" # same strict boot/sequence/flag checks
    n=base.parse_notice(json.dumps(basic).encode(),stable=True)
    return Notice(obj["status"],n.checked_at,n.sequence,n.reboot_needed,n.reboot_sequence,n.boot_id,n.reboot_target,digest,manual,reason)

def read_notice(path:Path,owner=0,now=time.time)->Notice|None:
    directory=fd=None
    try:
        directory=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC)
        i=os.fstat(directory)
        if i.st_uid!=owner or i.st_mode&0o022:return None
        fd=os.open(path.name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC,dir_fd=directory)
        i=os.fstat(fd)
        if not stat.S_ISREG(i.st_mode) or i.st_uid!=owner or stat.S_IMODE(i.st_mode)!=0o644 or not 0<i.st_size<=base.MAX_BYTES:return None
        n=parse_notice(base._read_fd(fd))
        if not 0<=now()-n.checked_at<=MAX_AGE:return None
        return n
    except (OSError,ValueError,TypeError,UnicodeError,RecursionError):return None
    finally:
        if fd is not None:os.close(fd)
        if directory is not None:os.close(directory)

def get_stable_id(etc=Path("/etc/ayusos")):
    # stable_notice_id verifies release identity and cannot use RC notices.
    if (etc/"live").exists():return None
    return base.stable_notice_id(etc)

def actions(n,*,reboot_ok=base.generation_pending):
    if n is None:return ["check"]
    if n.reboot_needed:
        # Never offer installation on top of a prepared profile.
        return (["reboot"] if reboot_ok(n.reboot_target) else [])+["check"]
    if n.status=="available" and n.manual_allowed:return ["apply","check"]
    if n.status=="confirm-needed":return ["confirm","check"]
    return ["check"]

def identity(n):
    if n is None:return None
    if n.reboot_needed:return ("reboot",n.boot_id,n.reboot_sequence,n.reboot_target)
    if n.status=="error":return ("error",n.boot_id)
    return (n.status,n.boot_id,n.sequence,n.manifest_sha,n.manual_allowed,n.reason)

def describe(n):
    if n is None:return "Todavía no hay una comprobación válida de este arranque. Puedes comprobar ahora."
    title,body=MESSAGES[n.status]
    if n.reboot_needed:body+=" "+base.REBOOT_BODY
    if n.reason in REASON_TEXT:body+=" "+REASON_TEXT[n.reason]
    return title+"\n\n"+body

def show_info(text):
    try:subprocess.run([ZENITY,"--info","--no-markup",f"--title={TITLE}","--width=460",f"--text={text}"],check=False)
    except OSError:pass

def ask(text,label):
    try:return subprocess.run([ZENITY,"--question","--default-cancel","--no-markup",f"--title={TITLE}","--width=460",f"--text={text}",f"--ok-label={label}","--cancel-label=Más tarde"],check=False).returncode==0
    except OSError:return False

def run_result(args):
    try:return subprocess.run(args,capture_output=True,text=True,check=False)
    except OSError:return subprocess.CompletedProcess(args,1,"","")

def valid_reader(path):
    def read():
        n=read_notice(path)
        return n if n is not None and base.notice_from_this_boot(n) else None
    return read

def perform(action,expected,*,read,session=base.graphical_session,confirm=ask,info=show_info,call=run_result,reboot_ok=base.generation_pending,reboot=base.reboot_request):
    """Expected identity is rechecked after the dialog. Root rechecks trust."""
    if not session().active:return False
    current=read()
    if action=="check":
        result=call([SYSTEMCTL,"start",CHECK_SERVICE])
        if result.returncode!=0:
            info("No se pudo completar la comprobación. Puede haber otra tarea de mantenimiento o falta de conexión. Vuelve a intentarlo.");return False
        info(describe(read()));return True
    if identity(current)!=expected or action not in actions(current,reboot_ok=reboot_ok):
        info("El estado ha cambiado. Consulta las actualizaciones de nuevo.");return False
    if action=="reboot":
        # Ordinary systemctl request, no pkexec, no forced restart, inhibitors honored.
        return reboot(current.reboot_sequence,current.reboot_target,read=read,session=session,prepared=reboot_ok,
                      confirm=lambda:confirm(base.REBOOT_BODY+" ¿Reiniciar ahora?",ACTION_LABEL["reboot"]),info=info)
    if action not in ("apply","confirm"):return False
    text=("Se preparará únicamente la actualización firmada revisada. No se reiniciará automáticamente. La generación anterior queda conservada."
          if action=="apply" else "Confirma solo si el sistema funciona correctamente tras el arranque. Si tienes algún problema, elige Más tarde y conserva la generación anterior.")
    if not confirm(text,ACTION_LABEL[action]):return False
    fresh=read()
    if not session().active or identity(fresh)!=expected or action not in actions(fresh,reboot_ok=reboot_ok):
        info("El estado ha cambiado. No se ha realizado ninguna acción.");return False
    args=[PKEXEC,ROOT_COMMAND,"--apply",fresh.manifest_sha] if action=="apply" else [PKEXEC,ROOT_COMMAND,"--confirm-booted"]
    result=call(args)
    if result.returncode in (126,127):
        info("Autorización cancelada o no disponible. No se ha confirmado ningún cambio.");return False
    token="prepared-for-boot" if action=="apply" else "applied"
    if result.returncode==0 and result.stdout.strip()==token:
        info(("Actualización preparada. Reinicia cuando quieras; no se reiniciará automáticamente." if action=="apply" else "Arranque confirmado correctamente."));return True
    info("No se ha confirmado la operación. Consulta el estado y vuelve a comprobar; no reinicies para resolver este aviso.")
    return False

@dataclass(frozen=True)
class Event:
    title:str
    body:str
    key:tuple
    action:str|None=None

def event_for(n,reboot_ok=base.generation_pending):
    if n is None:return None
    if n.reboot_needed:
        if not reboot_ok(n.reboot_target):return None
        return Event("Reinicio pendiente",base.REBOOT_BODY,identity(n),"reboot")
    if n.status not in {"available","confirm-needed","applied","error","major-review-required","rollback-held"}:return None
    title,body=MESSAGES[n.status]
    if n.reason in REASON_TEXT:body+=" "+REASON_TEXT[n.reason]
    action="apply" if n.status=="available" and n.manual_allowed else "confirm" if n.status=="confirm-needed" else "check" if n.status in ("available","error") else None
    return Event(title,body,identity(n),action)

def state_path(stable_id):
    return base.state_path(stable_id).with_name("stable-gui-"+stable_id+"-epoch-1.json")

def read_seen(path):
    fd=None
    try:
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:return None
        obj=base._json(base._read_fd(fd))
        return tuple(obj) if type(obj) is list and 1<=len(obj)<=6 and all(type(v) in (str,int,bool,type(None)) for v in obj) else None
    except (OSError,ValueError,UnicodeError,TypeError):return None
    finally:
        if fd is not None:os.close(fd)

def save_seen(path,key):
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",dir=path.parent,delete=False) as f:
            temp=Path(f.name);json.dump(key,f);f.flush();os.fsync(f.fileno())
        os.replace(temp,path)
    finally:
        if temp is not None:temp.unlink(missing_ok=True)

class Transport(base.Transport):
    """Stable actions retain exact event identity, not a mutable button label."""
    def _signal(self,_connection,_sender,_path,_interface,signal,parameters,*_):
        ident,value=parameters.unpack()
        item=self.owners.get(ident)
        if signal=="NotificationClosed":self.owners.pop(ident,None)
        elif item is not None and value in (item.action,"later"):
            self.owners.pop(ident,None)
            try:self._call("CloseNotification",self.GLib.Variant("(u)",(ident,)))
            except self.GLib.Error:pass
            if value!="later":self.callback(item)
    def send(self,event):
        if not isinstance(event,Event):return super().send(event)
        supports=False
        if event.action:
            try:(caps,)=self._call("GetCapabilities",None,"(as)").unpack();supports="actions" in caps
            except self.GLib.Error:pass
        buttons=[event.action,ACTION_LABEL[event.action],"later","Más tarde"] if supports else []
        body=event.body if supports or not event.action else event.body+" "+base.STATUS_MENU
        hints={"desktop-entry":self.GLib.Variant("s","ayusos-stable-update-status"),"urgency":self.GLib.Variant("y",1)}
        (ident,)=self._call("Notify",self.GLib.Variant("(susssasa{sv}i)",("AyusOS",0,base.ICON,event.title,body,buttons,hints,0 if event.action else -1)),"(u)").unpack()
        if supports:self.owners[ident]=event
    def close_stale(self,key):
        for ident,event in list(self.owners.items()):
            if event.key!=key:
                self.owners.pop(ident,None)
                try:self._call("CloseNotification",self.GLib.Variant("(u)",(ident,)))
                except self.GLib.Error:pass

class Watcher:
    def __init__(self,transport,path,read,reboot_ok=base.generation_pending):
        self.transport,self.path,self.read,self.reboot_ok=transport,path,read,reboot_ok
        self.seen=read_seen(path)
    def poll(self):
        n=self.read()
        if n is None or (n.reboot_needed and not self.reboot_ok(n.reboot_target)):
            self.transport.close_stale(None);return
        key=identity(n)
        self.transport.close_stale(key)
        if key==self.seen:return
        event=event_for(n,self.reboot_ok)
        if event is not None:self.transport.send(event) # only dedup delivered
        self.seen=key
        try:save_seen(self.path,key)
        except OSError:pass

def run_watch(stable_id,read):
    from gi.repository import GLib
    from backup_notice import poll_backup_notice
    loop=GLib.MainLoop();missing=0;child=None;transport=None;watcher=None
    def action(event):
        nonlocal child
        if not base.graphical_session().active or (child is not None and child.poll() is None):return
        if identity(read())!=event.key and event.action!="check":return
        try:
            # Same immutable store import path and isolated interpreter as launcher.
            entry="import sys,runpy;sys.path.insert(0,"+repr(str(Path(__file__).resolve().parent))+");runpy.run_module('stable_gui',run_name='__main__')"
            child=subprocess.Popen([sys.executable,"-I","-B","-c",entry,"--action",event.action,json.dumps(event.key)])
        except OSError:pass
    def tick():
        nonlocal missing,transport,watcher
        session=base.graphical_session()
        if not session.valid:
            missing+=1
            if missing>=4:loop.quit();return False
        else:
            missing=0
            if session.active:
                try:
                    if transport is None or transport.bus.is_closed():
                        transport=Transport(action);watcher=Watcher(transport,state_path(stable_id),read)
                    watcher.poll()
                    def notify_backup(title,body):
                        try:transport.send(base.Event(title,body));return True
                        except GLib.Error:return False
                    poll_backup_notice(notify_backup)
                except (GLib.Error,OSError,ValueError):pass
        return True
    tick();GLib.timeout_add_seconds(30,tick);loop.run()

def status_menu(read):
    n=read()
    options=actions(n)
    try:
        result=subprocess.run([ZENITY,"--list","--width=500","--height=360",f"--title={TITLE}",f"--text={describe(n)}",
                               "--column=Acción","--hide-header",*[ACTION_LABEL[k] for k in options]],capture_output=True,text=True,check=False)
    except OSError:return
    if result.returncode!=0:return
    selected=next((k for k in options if result.stdout.strip()==ACTION_LABEL[k]),None)
    if selected:perform(selected,identity(n),read=read)

def main():
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--watch",action="store_true");group.add_argument("--status",action="store_true")
    group.add_argument("--action",nargs=2,metavar=("ACTION","IDENTITY"))
    args=parser.parse_args()
    ident=get_stable_id()
    if os.getuid()==0 or not base.graphical_session().valid:return
    if not ident:
        if args.status and base.graphical_session().active:
            show_info("El canal estable todavía no está disponible. No se realizará ninguna actualización.")
        return
    read=valid_reader(base.NOTICE.parent/("update-notice-stable-"+ident+"-epoch-1.json"))
    lock=base.acquire_lock("ayusos-stable-watch.lock" if args.watch else "ayusos-stable-dialog.lock")
    if lock is None:return
    try:
        if args.watch:run_watch(ident,read)
        elif args.status and base.graphical_session().active:status_menu(read)
        elif args.action and args.action[0] in ACTION_LABEL:
            try:expected=tuple(json.loads(args.action[1]))
            except (TypeError,ValueError):return
            perform(args.action[0],expected,read=read)
    finally:os.close(lock)
if __name__=="__main__":main()
