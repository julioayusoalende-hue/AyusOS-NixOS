#!/usr/bin/env python3
"""User-session consumer of AyusOS's root-owned public update status.

Never applies updates or edits privileged state. Reboot is a user-confirmed,
ordinary logind/systemctl request; it must not override shutdown inhibitors.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import fcntl
import hashlib
import json
import os
import re
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import uuid

NOTICE = Path("/var/lib/ayusos/update-notice.json")
MAX_BYTES = 4096
STATUSES = frozenset({"pending", "current", "available", "prepared-for-boot", "applied", "error"})
STABLE_STATUSES = STATUSES | {"major-review-required", "rollback-held"}
TITLE = "AyusOS · Actualizaciones"
ICON = "system-software-update"
REBOOT_LABEL = "Reiniciar ahora"
LATER_LABEL = "Más tarde"
REBOOT_COMMAND = ["systemctl", "--check-inhibitors=yes", "reboot"]


@dataclass(frozen=True)
class Notice:
    status: str
    checked_at: int
    sequence: int | None
    reboot_needed: bool
    reboot_sequence: int | None
    boot_id: str
    reboot_target: str | None


@dataclass(frozen=True)
class Seen:
    status: str | None = None
    sequence: int | None = None
    reboot_sequence: int | None = None
    reboot_target: str | None = None


@dataclass(frozen=True)
class Event:
    title: str
    body: str
    reboot_sequence: int | None = None
    reboot_target: str | None = None


def _positive_int(value):
    return type(value) is int and 0 < value <= 2**63 - 1


def _target_digest(value):
    return type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _json(data):
    return json.loads(data, object_pairs_hook=_unique_object)


def parse_notice(data: bytes, *, stable=False) -> Notice:
    if not data or len(data) > MAX_BYTES:
        raise ValueError("invalid size")
    obj = _json(data)
    required = {"status", "checkedAt", "rebootNeeded", "bootId"}
    if type(obj) is not dict or not required <= obj.keys() or not obj.keys() <= required | {"sequence", "rebootSequence", "rebootTarget"}:
        raise ValueError("invalid schema")
    if type(obj["status"]) is not str or obj["status"] not in (STABLE_STATUSES if stable else STATUSES):
        raise ValueError("invalid status")
    if not _positive_int(obj["checkedAt"]) or type(obj["rebootNeeded"]) is not bool:
        raise ValueError("invalid time or flag")
    for key in ("sequence", "rebootSequence"):
        if key in obj and not _positive_int(obj[key]):
            raise ValueError("invalid sequence")
    if (obj["rebootNeeded"] != ("rebootSequence" in obj)
            or obj["rebootNeeded"] != ("rebootTarget" in obj)
            or (obj["rebootNeeded"] and not _target_digest(obj["rebootTarget"]))):
        raise ValueError("missing/inconsistent reboot identity")
    if obj["status"] in {"major-review-required", "rollback-held"} and obj["rebootNeeded"]:
        raise ValueError("review/rollback cannot request restart")
    if type(obj["bootId"]) is not str or str(uuid.UUID(obj["bootId"])) != obj["bootId"]:
        raise ValueError("invalid boot identity")
    return Notice(obj["status"], obj["checkedAt"], obj.get("sequence"), obj["rebootNeeded"],
                  obj.get("rebootSequence"), obj["bootId"], obj.get("rebootTarget"))


def _read_fd(fd, size_limit=MAX_BYTES):
    data = b""
    while len(data) <= size_limit:
        chunk = os.read(fd, size_limit + 1 - len(data))
        if not chunk:
            return data
        data += chunk
    raise ValueError("status too large")


def read_notice(path=NOTICE, owner=0, *, stable=False) -> Notice | None:
    """Reject non-root, writable, symlink, device, oversized and invalid data."""
    dirfd = fd = None
    try:
        dirfd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        directory = os.fstat(dirfd)
        if directory.st_uid != owner or directory.st_mode & 0o022:
            return None
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=dirfd)
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != owner
                or stat.S_IMODE(info.st_mode) != 0o644 or not 0 < info.st_size <= MAX_BYTES):
            return None
        return parse_notice(_read_fd(fd), stable=stable)
    except (OSError, ValueError, UnicodeError, RecursionError):
        return None
    finally:
        if fd is not None:
            os.close(fd)
        if dirfd is not None:
            os.close(dirfd)


def state_path(stable_id=None):
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    if not base.is_absolute():
        base = Path.home() / ".local/state"
    return base / ("ayusos/update-notifications-stable-"+stable_id+"-epoch-1.json" if stable_id else "ayusos/update-notifications.json")


def read_seen(path, *, stable=False) -> Seen:
    fd = None
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_size > MAX_BYTES):
            return Seen()
        obj = _json(_read_fd(fd))
        if (type(obj) is not dict or set(obj) not in ({"status", "sequence", "rebootSequence"},
                                                     {"status", "sequence", "rebootSequence", "rebootTarget"})
                or (obj["status"] is not None and (type(obj["status"]) is not str or obj["status"] not in (STABLE_STATUSES if stable else STATUSES)))
                or any(obj[key] is not None and not _positive_int(obj[key]) for key in ("sequence", "rebootSequence"))
                or (obj.get("rebootTarget") is not None and not _target_digest(obj["rebootTarget"]))):
            return Seen()
        # Older dedup state lacks a target digest. It cannot mark the new
        # exact reboot identity as already delivered.
        return Seen(obj["status"], obj["sequence"], obj["rebootSequence"], obj.get("rebootTarget"))
    except (OSError, ValueError, UnicodeError, RecursionError):
        return Seen()
    finally:
        if fd is not None:
            os.close(fd)


def save_seen(path, seen: Seen):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            temp = Path(handle.name)
            json.dump({"status": seen.status, "sequence": seen.sequence, "rebootSequence": seen.reboot_sequence,
                       "rebootTarget": seen.reboot_target}, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


MESSAGES = {
    "pending": ("Actualización pendiente de aprobación", "La próxima entrega aún no está aprobada para instalarse."),
    "current": ("Sistema al día", "No hay ninguna actualización aprobada pendiente de instalar."),
    "available": ("Actualización disponible", "Hay una actualización validada disponible. Todavía no se ha preparado para el arranque."),
    "prepared-for-boot": ("Actualización preparada", "La nueva generación está preparada para el próximo arranque."),
    "applied": ("Actualización aplicada", "El sistema ha aplicado una actualización validada."),
    "error": ("Comprobación de actualizaciones incompleta", "No se pudo completar la comprobación o preparación. AyusOS volverá a comprobarlo."),
}
STABLE_MESSAGES = dict(MESSAGES, **{
    "major-review-required": ("Nueva versión mayor pendiente de revisión", "AyusOS revisará esta versión de NixOS antes de ofrecer una migración. No se instalará automáticamente."),
    "rollback-held": ("Generación anterior conservada", "Se ha arrancado una generación anterior. AyusOS no volverá a preparar automáticamente la actualización."),
})
REBOOT_BODY = "Guarda tu trabajo y reinicia cuando te venga bien. No se reiniciará automáticamente."
STATUS_MENU = "Puedes consultar el estado y solicitar el reinicio en el menú «AyusOS · Actualizaciones»."


def next_event(notice: Notice, seen: Seen, *, stable=False) -> tuple[Event | None, Seen]:
    """Dedup independently by signed update event and prepared generation."""
    new_reboot = notice.reboot_needed and (seen.reboot_sequence, seen.reboot_target) != (notice.reboot_sequence, notice.reboot_target)
    # Do not repeatedly announce an ongoing error, and don't disturb users
    # merely because an unapproved (pending) signed notice was renewed.
    new_status = notice.status != seen.status or (notice.status != "error" and notice.sequence != seen.sequence)
    messages = STABLE_MESSAGES if stable else MESSAGES
    title, body = messages[notice.status]
    result = None
    if new_reboot:
        if notice.status != "prepared-for-boot":
            body += " Hay una generación anterior preparada para arrancar."
        result = Event("Reinicio pendiente", body + " " + REBOOT_BODY, notice.reboot_sequence, notice.reboot_target)
    elif new_status and notice.status in ({"available", "applied", "error", "major-review-required", "rollback-held"} if stable else {"available", "applied", "error"}):
        if notice.reboot_needed:
            body += " Sigue habiendo un reinicio pendiente; " + STATUS_MENU
        result = Event(title, body)
    return result, Seen(notice.status, notice.sequence, notice.reboot_sequence if notice.reboot_needed else None,
                        notice.reboot_target if notice.reboot_needed else None)


def _run_text(args):
    try:
        return subprocess.run(args, text=True, capture_output=True, timeout=5, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


@dataclass(frozen=True)
class Session:
    valid: bool
    active: bool


def graphical_session(run=_run_text, uid=None, environ=None) -> Session:
    uid = os.getuid() if uid is None else uid
    environ = os.environ if environ is None else environ
    if uid == 0 or not (environ.get("WAYLAND_DISPLAY") or environ.get("DISPLAY")):
        return Session(False, False)
    # XDG_SESSION_ID is sometimes absent under Plasma's systemd autostart.
    def candidates():
        sid = environ.get("XDG_SESSION_ID", "")
        if sid:
            yield sid
        display = run(["loginctl", "show-user", str(uid), "--property=Display", "--value"])
        if display != sid:
            yield display

    for sid in candidates():
        if not sid or len(sid) > 128 or not all(c.isascii() and (c.isalnum() or c in "_.-") for c in sid) or sid.startswith("-"):
            continue
        text = run(["loginctl", "show-session", sid, "--property=User", "--property=Class",
                    "--property=Type", "--property=Remote", "--property=Active", "--property=State"])
        values = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
        if (values.get("User") != str(uid) or values.get("Class") not in {"user", "user-early"}
                or values.get("Type") not in {"x11", "wayland"} or values.get("Remote") != "no"
                or values.get("State") not in {"active", "online"}):
            continue
        return Session(True, values.get("Active") == "yes")
    return Session(False, False)


def generation_pending(target, profile=Path("/nix/var/nix/profiles/system"), booted=Path("/run/booted-system")) -> bool:
    try:
        # Fail closed if NixOS is not ready or the prepared generation is
        # already booted or has been replaced by a manually prepared profile.
        if not _target_digest(target):
            return False
        prepared = profile.resolve(strict=True)
        return (prepared != booted.resolve(strict=True)
                and hashlib.sha256(os.fsencode(str(prepared))).hexdigest() == target)
    except (OSError, RuntimeError):
        return False


def notice_from_this_boot(notice, boot_path=Path("/proc/sys/kernel/random/boot_id")) -> bool:
    try:
        # A previous boot's request cannot authorize another reboot, even
        # when the user selected an older generation in the GRUB menu.
        return notice.boot_id == boot_path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return False


def show_info(message):
    try:
        subprocess.run(["zenity", "--info", f"--title={TITLE}", "--width=460", f"--text={message}", "--no-markup"], check=False)
    except OSError:
        pass


def ask_confirmation() -> bool:
    # A distinct, user-visible confirmation with the non-destructive default.
    message = "La nueva generación está preparada para el próximo arranque. Guarda tu trabajo y cierra las aplicaciones. ¿Quieres reiniciar el equipo ahora?"
    try:
        return subprocess.run(["zenity", "--question", f"--title={TITLE}", "--width=460", f"--text={message}",
                               "--no-markup", f"--ok-label={REBOOT_LABEL}", f"--cancel-label={LATER_LABEL}",
                               "--default-cancel"], check=False).returncode == 0
    except OSError:
        return False


def reboot_request(expected: int, expected_target: str, read=read_notice, session=graphical_session, prepared=generation_pending,
                   current_boot=notice_from_this_boot,
                   confirm=ask_confirmation, info=show_info, call=subprocess.run) -> bool:
    def still_valid():
        value = read()
        return bool(session().active and value is not None and current_boot(value) and value.reboot_needed
                    and value.reboot_sequence == expected and value.reboot_target == expected_target
                    and prepared(expected_target))

    if not _positive_int(expected) or not _target_digest(expected_target) or not still_valid():
        info("El reinicio ya no está pendiente o el estado ha cambiado. Consulta las actualizaciones de nuevo.")
        return False
    if not confirm():
        return False
    # The notice, session and actual boot generation may have changed while
    # the dialog was open. Revalidate before asking the OS to shut down.
    if not still_valid():
        info("El estado ha cambiado. No se ha solicitado ningún reinicio.")
        return False
    try:
        success = call(REBOOT_COMMAND, check=False, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    except OSError:
        success = False
    if not success:
        info("No se ha podido solicitar el reinicio. Comprueba si hay aplicaciones o sesiones que lo impidan. No se ha forzado el reinicio.")
    return success


def acquire_lock(name):
    """Avoid duplicate watchers/dialogs without relying on a PID or stale file."""
    directory = Path(os.environ.get("XDG_RUNTIME_DIR", ""))
    fd = None
    try:
        if not directory.is_absolute():
            return None
        details = directory.stat()
        if details.st_uid != os.getuid() or details.st_mode & 0o022 or not stat.S_ISDIR(details.st_mode):
            return None
        fd = os.open(directory / name, os.O_CREAT | os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            os.close(fd)
            return None
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except OSError:
        if fd is not None:
            os.close(fd)
        return None


class Transport:
    """Freedesktop notification API, shared by Plasma and Xfce."""
    NAME = "org.freedesktop.Notifications"
    PATH = "/org/freedesktop/Notifications"

    def __init__(self, callback):
        from gi.repository import Gio, GLib
        self.Gio, self.GLib = Gio, GLib
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.callback = callback
        self.owners = {}
        self.bus.signal_subscribe(self.NAME, self.NAME, "ActionInvoked", self.PATH, None,
                                  Gio.DBusSignalFlags.NONE, self._signal)
        self.bus.signal_subscribe(self.NAME, self.NAME, "NotificationClosed", self.PATH, None,
                                  Gio.DBusSignalFlags.NONE, self._signal)
        self.bus.signal_subscribe("org.freedesktop.DBus", "org.freedesktop.DBus", "NameOwnerChanged",
                                  "/org/freedesktop/DBus", self.NAME, Gio.DBusSignalFlags.NONE,
                                  self._owner_changed)

    def _call(self, method, parameters, result_type=None):
        return self.bus.call_sync(self.NAME, self.PATH, self.NAME, method, parameters,
                                  self.GLib.VariantType.new(result_type) if result_type else None,
                                  self.Gio.DBusCallFlags.NONE, 5000, None)

    def _owner_changed(self, *_):
        self.owners.clear()

    def _signal(self, _connection, _sender, _path, _interface, signal, parameters, *_):
        ident, value = parameters.unpack()
        item = self.owners.get(ident)
        if signal == "NotificationClosed":
            self.owners.pop(ident, None)
        elif item is not None and item[2] and value in {"reboot", "later"}:
            seq, target, _ = self.owners.pop(ident)
            try:
                self._call("CloseNotification", self.GLib.Variant("(u)", (ident,)))
            except self.GLib.Error:
                pass
            self.callback(seq, target, value)

    def send(self, event: Event):
        supports_actions = False
        if event.reboot_sequence is not None:
            if not _positive_int(event.reboot_sequence) or not _target_digest(event.reboot_target):
                raise ValueError("invalid reboot event identity")
            try:
                (caps,) = self._call("GetCapabilities", None, "(as)").unpack()
                supports_actions = "actions" in caps
            except self.GLib.Error:
                # Legacy/minimal servers may not implement capabilities.
                # Still try an ordinary notification and point to the menu.
                pass
        actions = ["reboot", REBOOT_LABEL, "later", LATER_LABEL] if supports_actions else []
        body = event.body if supports_actions or event.reboot_sequence is None else event.body + " " + STATUS_MENU
        hints = {"desktop-entry": self.GLib.Variant("s", "ayusos-update-status"),
                 "urgency": self.GLib.Variant("y", 1)}
        args = self.GLib.Variant("(susssasa{sv}i)", ("AyusOS", 0, ICON, event.title, body, actions,
                                                       hints, 0 if event.reboot_sequence is not None else -1))
        (ident,) = self._call("Notify", args, "(u)").unpack()
        if event.reboot_sequence is not None:
            self.owners[ident] = (event.reboot_sequence, event.reboot_target, supports_actions)

    def close_stale(self, reboot_identity):
        for ident, (seq, target, _) in list(self.owners.items()):
            if (seq, target) != reboot_identity:
                self.owners.pop(ident, None)
                try:
                    self._call("CloseNotification", self.GLib.Variant("(u)", (ident,)))
                except self.GLib.Error:
                    pass


class Watcher:
    def __init__(self, transport, seen_path, read=read_notice, prepared=generation_pending,
                 current_boot=notice_from_this_boot, stable=False):
        self.stable=stable
        self.transport, self.path, self.read, self.prepared = transport, seen_path, read, prepared
        self.current_boot = current_boot
        self.seen = read_seen(seen_path, stable=stable)

    def poll(self):
        notice = self.read()
        if notice is None or not self.current_boot(notice):
            self.transport.close_stale(None)
            return
        if notice.reboot_needed and not self.prepared(notice.reboot_target):
            # Stale boot status while recover service catches up. Do not mark
            # a reboot event seen or give the user an unnecessary restart.
            self.transport.close_stale(None)
            return
        self.transport.close_stale((notice.reboot_sequence, notice.reboot_target) if notice.reboot_needed else None)
        event, updated = next_event(notice, self.seen, stable=self.stable)
        if event is not None:
            self.transport.send(event)  # Only mark delivered after D-Bus success.
        if updated != self.seen:
            self.seen = updated
            try:
                save_seen(self.path, updated)
            except OSError:
                # In-memory dedup still works for this session.
                pass


def run_watch(stable_id=None, reader=read_notice):
    from gi.repository import GLib
    from backup_notice import poll_backup_notice
    missing_sessions = 0
    loop = GLib.MainLoop()
    confirmation = None

    def on_action(seq, target, action):
        nonlocal confirmation
        if action != "reboot" or not _target_digest(target) or not graphical_session().active:
            return
        if confirmation is not None and confirmation.poll() is None:
            return
        try:
            confirmation = subprocess.Popen([sys.executable, __file__, *(["--stable"] if stable_id else []), "--restart", str(seq), target])
        except OSError:
            pass

    transport = watcher = None

    def tick():
        nonlocal missing_sessions, transport, watcher
        session = graphical_session()
        if not session.valid:
            missing_sessions += 1
            if missing_sessions >= 4:
                loop.quit()
                return False
        else:
            missing_sessions = 0
            if session.active:
                try:
                    if transport is None or transport.bus.is_closed():
                        transport = Transport(on_action)
                        watcher = Watcher(transport, state_path(stable_id), read=reader, stable=bool(stable_id))
                    watcher.poll()
                except GLib.Error:
                    # No daemon yet or temporary D-Bus failure; retry later.
                    pass
                if transport is not None:
                    def notify_backup(title, body):
                        try:
                            transport.send(Event(title, body))
                            return True
                        except GLib.Error:
                            return False
                    try:
                        # The backup consumer validates its own public schema
                        # and keeps a separate dedup state. One session watcher.
                        poll_backup_notice(notify_backup)
                    except (OSError, ValueError):
                        pass
        return True

    tick()
    GLib.timeout_add_seconds(30, tick)
    loop.run()


def stable_notice_id(etc=Path("/etc/ayusos")):
    # Stable user-session path selection is explicitly guarded by the
    # installed identity. Never interpret a stale RC notice as stable.
    try:
        if (etc/"testing-channel.json").exists() or not (etc/"stable-channel.json").is_file():
            return None
        obj=_json((etc/"release-identity.json").read_bytes())
        if (set(obj)=={"product","id","kind","nixosRelease","updateChannel"}
                and obj["product"]=="AyusOS-NixOS" and obj["kind"]=="stable"
                and obj["updateChannel"]=="STABLE" and isinstance(obj["id"],str)
                and re.fullmatch(r"[1-9][0-9]*\.[0-9]+(?:\.[0-9]+)?-STABLE",obj["id"])):
            return obj["id"]
    except (OSError,ValueError,TypeError):
        pass
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stable", action="store_true")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--watch", action="store_true")
    group.add_argument("--status", action="store_true")
    group.add_argument("--restart", nargs=2, metavar=("SEQUENCE", "TARGET"))
    args = parser.parse_args()
    if (os.getuid() == 0 or Path("/etc/ayusos/live").exists()
            or not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))):
        return
    stable_id=stable_notice_id() if args.stable else None
    if args.stable and not stable_id:
        return
    reader = (lambda: read_notice(NOTICE.parent/("update-notice-stable-"+stable_id+"-epoch-1.json"),stable=True)) if stable_id else read_notice
    if args.watch:
        lock = acquire_lock("ayusos-update-watch.lock")
        if lock is not None:
            try:
                run_watch(stable_id,reader)
            finally:
                os.close(lock)
        return
    if not graphical_session().active:
        return
    notice = reader()
    if args.restart is not None:
        try:
            expected = int(args.restart[0])
            expected_target = args.restart[1]
        except ValueError:
            return
    elif (notice is not None and notice_from_this_boot(notice) and notice.reboot_needed
          and generation_pending(notice.reboot_target)):
        expected, expected_target = notice.reboot_sequence, notice.reboot_target
    else:
        if notice is None or not notice_from_this_boot(notice):
            show_info("Todavía no hay un estado de actualización válido. AyusOS comprobará las actualizaciones en segundo plano.")
        elif notice.reboot_needed:
            show_info("La generación preparada ya no coincide con el perfil del sistema o ya está arrancada. No se ofrecerá el reinicio hasta una nueva comprobación.")
        else:
            title, body = (STABLE_MESSAGES if stable_id else MESSAGES)[notice.status]
            show_info(title + "\n\n" + body)
        return
    lock = acquire_lock("ayusos-update-reboot.lock")
    if lock is not None:
        try:
            reboot_request(expected, expected_target, read=reader)
        finally:
            os.close(lock)


if __name__ == "__main__":
    main()
