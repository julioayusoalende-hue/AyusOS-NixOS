"""Desktop notifier safety and idempotence; never starts a real reboot."""
import json
import hashlib
from pathlib import Path
import os
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import update_notifications as api

BOOT = "e2108519-ad7e-41d9-8191-37cf0748f269"
OLD_BOOT = "a4a73d29-9bf0-4c7e-97e2-e9026ad44d57"
TARGET = "a" * 64
OTHER_TARGET = "b" * 64


def notice_dict(status="prepared-for-boot", sequence=7, reboot=7, checked=1798600000, boot=BOOT, target=TARGET):
    obj = {"status": status, "checkedAt": checked, "bootId": boot, "rebootNeeded": reboot is not None}
    if sequence is not None:
        obj["sequence"] = sequence
    if reboot is not None:
        obj["rebootSequence"] = reboot
        obj["rebootTarget"] = target
    return obj


def parsed(**kwargs):
    return api.parse_notice(json.dumps(notice_dict(**kwargs)).encode())


class StrictNoticeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "notice.json"

    def write(self, data=None, mode=0o644):
        self.path.unlink(missing_ok=True)
        self.path.write_bytes(data if data is not None else json.dumps(notice_dict()).encode())
        self.path.chmod(mode)

    def read(self):
        return api.read_notice(self.path, owner=os.getuid())

    def test_valid_atomic_regular_root_contract(self):
        self.write()
        self.assertEqual(self.read(), parsed())
        self.assertIsNone(api.read_notice(self.path, owner=os.getuid() + 1))
        self.assertIsNotNone(self.read())

    def test_reject_unsafe_modes_and_parent(self):
        for mode in (0o666, 0o664, 0o600, 0o444):
            with self.subTest(mode=oct(mode)):
                self.write(mode=mode)
                self.assertIsNone(self.read())
        self.write()
        self.root.chmod(0o777)
        self.assertIsNone(self.read())
        self.root.chmod(0o700)

    def test_reject_special_mode_bits(self):
        # Nix's build sandbox may disallow setting setuid bits. Exercise the
        # same production fstat mode check without requiring that permission.
        self.write()
        original_fstat = os.fstat

        def altered_fstat(fd):
            details = original_fstat(fd)
            if stat.S_ISREG(details.st_mode):
                return SimpleNamespace(st_mode=details.st_mode | stat.S_ISUID,
                                       st_uid=details.st_uid, st_size=details.st_size)
            return details

        with unittest.mock.patch.object(api.os, "fstat", side_effect=altered_fstat):
            self.assertIsNone(self.read())

    def test_reject_symlink_fifo_missing_or_large(self):
        self.assertIsNone(self.read())
        original = self.root / "target"
        original.write_text(json.dumps(notice_dict()))
        original.chmod(0o644)
        self.path.symlink_to(original)
        self.assertIsNone(self.read())
        self.path.unlink()
        os.mkfifo(self.path, 0o644)
        self.assertIsNone(self.read())
        self.path.unlink()
        self.write(b"{" + b" " * api.MAX_BYTES + b"}")
        self.assertIsNone(self.read())
        sub = self.root / "real"
        sub.mkdir()
        target = sub / "notice.json"
        target.write_text(json.dumps(notice_dict()))
        target.chmod(0o644)
        alias = self.root / "parent-alias"
        alias.symlink_to(sub, target_is_directory=True)
        self.assertIsNone(api.read_notice(alias / "notice.json", owner=os.getuid()))

    def test_reject_schema_tampering(self):
        cases = [b"", b"not json", b"[]", b"\xff", b"{\"status\":\"error\",\"status\":\"current\"}"]
        for mutate in ({"status": "<script>alert(1)</script>"}, {"status": []}, {"checkedAt": True},
                       {"checkedAt": -1}, {"rebootNeeded": 1}, {"sequence": True}, {"rebootSequence": 0},
                       {"command": "sudo reboot -f"}, {"bootId": "$(reboot)"}, {"bootId": []},
                       {"rebootNeeded": False}, {"sequence": None}, {"rebootTarget": None},
                       {"rebootTarget": "A" * 64}, {"rebootTarget": "a" * 63}, {"rebootTarget": "g" * 64},
                       {"rebootTarget": "$(reboot)"}):
            cases.append(json.dumps(dict(notice_dict(), **mutate)).encode())
        missing = notice_dict()
        del missing["rebootSequence"]
        cases.append(json.dumps(missing).encode())
        missing = notice_dict()
        del missing["rebootTarget"]
        cases.append(json.dumps(missing).encode())
        cases.append(json.dumps(dict(notice_dict(reboot=None), rebootTarget=TARGET)).encode())
        for data in cases:
            with self.subTest(data=data):
                self.write(data)
                self.assertIsNone(self.read())

    def test_boot_identity(self):
        bootfile = self.root / "boot_id"
        bootfile.write_text(BOOT + "\n")
        self.assertTrue(api.notice_from_this_boot(parsed(), bootfile))
        self.assertFalse(api.notice_from_this_boot(parsed(boot=OLD_BOOT), bootfile))
        bootfile.unlink()
        self.assertFalse(api.notice_from_this_boot(parsed(), bootfile))


class EventTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "state/update-notifications.json"
        self.transport = Mock()
        self.notice = parsed(status="available", reboot=None, sequence=2)

    def watcher(self):
        return api.Watcher(self.transport, self.path, read=lambda: self.notice,
                           prepared=lambda target: True, current_boot=lambda n: n.boot_id == BOOT)

    def test_deduplicate_across_checks_dismiss_and_new_process(self):
        watcher = self.watcher()
        watcher.poll()
        self.assertEqual(self.transport.send.call_count, 1)
        self.assertEqual("Actualización disponible", self.transport.send.call_args.args[0].title)
        self.notice = parsed(status="available", reboot=None, sequence=2, checked=1798601000)
        watcher.poll()
        self.assertEqual(self.transport.send.call_count, 1)
        # A dismissed notification cannot be recreated by restarting the
        # desktop watcher or merely re-running the same daily check.
        self.watcher().poll()
        self.assertEqual(self.transport.send.call_count, 1)
        self.notice = parsed(status="available", reboot=None, sequence=3)
        watcher.poll()
        self.assertEqual(self.transport.send.call_count, 2)
        self.assertEqual(self.transport.send.call_args.args[0].title, "Actualización disponible")
        self.notice = parsed(status="current", reboot=None, sequence=3)
        watcher.poll()
        self.assertEqual(self.transport.send.call_count, 2)

    def test_reboot_identity_persists_across_error_and_later_notices(self):
        watcher = self.watcher()
        self.notice = parsed(sequence=7, reboot=7)
        watcher.poll()
        event = self.transport.send.call_args.args[0]
        self.assertEqual(event.reboot_sequence, 7)
        self.assertEqual(event.reboot_target, TARGET)
        self.assertIn("No se reiniciará automáticamente", event.body)
        self.notice = parsed(status="error", sequence=None, reboot=7)
        watcher.poll()
        self.assertEqual(self.transport.send.call_count, 2)
        event = self.transport.send.call_args.args[0]
        self.assertIsNone(event.reboot_sequence)
        self.assertIn("reinicio pendiente", event.body)
        self.notice = parsed(status="pending", sequence=8, reboot=7)
        self.watcher().poll()
        self.assertEqual(self.transport.send.call_count, 2)
        self.assertEqual(api.read_seen(self.path).reboot_sequence, 7)
        self.assertEqual(api.read_seen(self.path).reboot_target, TARGET)
        self.notice = parsed(status="prepared-for-boot", sequence=9, reboot=9, target=OTHER_TARGET)
        watcher = self.watcher()
        watcher.poll()
        self.assertEqual(self.transport.send.call_args.args[0].reboot_sequence, 9)
        self.assertEqual(api.read_seen(self.path).reboot_sequence, 9)
        self.assertEqual(api.read_seen(self.path).reboot_target, OTHER_TARGET)
        self.notice = parsed(status="applied", sequence=9, reboot=None)
        watcher.poll()
        self.assertIsNone(api.read_seen(self.path).reboot_sequence)
        self.transport.close_stale.assert_called_with(None)
        self.assertEqual(self.transport.send.call_args.args[0].title, "Actualización aplicada")

    def test_old_boot_and_invalid_or_already_booted_are_quiet(self):
        watcher = self.watcher()
        self.notice = parsed(boot=OLD_BOOT)
        watcher.poll()
        self.transport.send.assert_not_called()
        self.notice = None
        watcher.poll()
        self.transport.send.assert_not_called()
        self.notice = parsed()
        watcher.prepared = lambda target: False
        watcher.poll()
        self.transport.send.assert_not_called()
        self.transport.close_stale.assert_called_with(None)

    def test_notice_for_wrong_profile_closes_stale_reboot_action(self):
        watcher = self.watcher()
        self.notice = parsed()
        watcher.poll()
        self.assertEqual(self.transport.send.call_count, 1)
        self.transport.close_stale.assert_called_with((7, TARGET))
        # A manual profile C invalidates the previously validated target B.
        watcher.prepared = lambda target: target == OTHER_TARGET
        watcher.poll()
        self.assertEqual(self.transport.send.call_count, 1)
        self.transport.close_stale.assert_called_with(None)
        # If a new validated target is emitted, the previous target cannot
        # remain actionable, even when the sequence appears unchanged.
        self.notice = parsed(target=OTHER_TARGET)
        watcher.poll()
        self.assertEqual(self.transport.send.call_count, 2)
        self.transport.close_stale.assert_called_with((7, OTHER_TARGET))
        self.assertEqual(self.transport.send.call_args.args[0].reboot_target, OTHER_TARGET)

    def test_pending_renewal_is_quiet_and_continuous_errors_deduplicated(self):
        watcher = self.watcher()
        for seq in (1, 2, 3):
            self.notice = parsed(status="pending", sequence=seq, reboot=None)
            watcher.poll()
        self.transport.send.assert_not_called()
        for seq in (None, 3, 4):
            self.notice = parsed(status="error", sequence=seq, reboot=None)
            watcher.poll()
        self.assertEqual(self.transport.send.call_count, 1)
        self.notice = parsed(status="current", sequence=4, reboot=None)
        watcher.poll()
        self.notice = parsed(status="error", sequence=None, reboot=None)
        watcher.poll()
        self.assertEqual(self.transport.send.call_count, 2)

    def test_failed_delivery_does_not_mark_seen(self):
        self.transport.send.side_effect = OSError("notification server unavailable")
        watcher = self.watcher()
        with self.assertRaises(OSError):
            watcher.poll()
        self.assertEqual(api.read_seen(self.path), api.Seen())
        self.transport.send.side_effect = None
        watcher.poll()
        self.assertEqual(api.read_seen(self.path).sequence, 2)
        self.assertEqual(self.transport.send.call_count, 2)


class SessionAndRebootTests(unittest.TestCase):
    def setUp(self):
        self.current = parsed()
        self.read = Mock(side_effect=lambda: self.current)
        self.session = Mock(return_value=api.Session(True, True))
        self.prepared = Mock(return_value=True)
        self.boot = Mock(side_effect=lambda n: n.boot_id == BOOT)
        self.confirm = Mock(return_value=True)
        self.info = Mock()
        self.call = Mock(return_value=subprocess.CompletedProcess(api.REBOOT_COMMAND, 0))

    def reboot(self, sequence=7, target=TARGET):
        return api.reboot_request(sequence, target, read=self.read, session=self.session, prepared=self.prepared,
                                  current_boot=self.boot, confirm=self.confirm, info=self.info, call=self.call)

    def test_not_automatic_cancelled_or_dismissed(self):
        self.confirm.return_value = False
        self.assertFalse(self.reboot())
        self.confirm.assert_called_once()
        self.call.assert_not_called()

    def test_stale_changed_missing_invalid_or_already_booted(self):
        for value in (None, parsed(boot=OLD_BOOT), parsed(reboot=None), parsed(reboot=8), parsed(target=OTHER_TARGET)):
            self.current = value
            self.assertFalse(self.reboot())
        self.current = parsed()
        self.prepared.return_value = False
        self.assertFalse(self.reboot())
        self.prepared.return_value = True
        self.session.return_value = api.Session(False, False)
        self.assertFalse(self.reboot())
        self.call.assert_not_called()
        self.confirm.assert_not_called()

    def test_rereads_after_confirmation(self):
        for altered in (None, parsed(reboot=8), parsed(boot=OLD_BOOT), parsed(target=OTHER_TARGET)):
            self.read.side_effect = [parsed(), altered]
            self.assertFalse(self.reboot())
        self.read.side_effect = lambda: parsed()
        self.prepared.side_effect = [True, False]
        self.assertFalse(self.reboot())
        self.prepared.side_effect = None
        self.session.side_effect = [api.Session(True, True), api.Session(True, False)]
        self.assertFalse(self.reboot())
        self.call.assert_not_called()

    def test_confirmed_uses_only_regular_inhibitor_aware_reboot(self):
        self.assertTrue(self.reboot())
        self.call.assert_called_once()
        args, kwargs = self.call.call_args
        self.assertEqual(args[0], ["systemctl", "--check-inhibitors=yes", "reboot"])
        self.assertNotIn("shell", kwargs)
        self.assertNotIn("sudo", args[0])
        self.assertNotIn("--force", args[0])
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)

    def test_denial_not_forced_or_retried(self):
        self.call.return_value = subprocess.CompletedProcess(api.REBOOT_COMMAND, 1)
        self.assertFalse(self.reboot())
        self.call.assert_called_once()
        self.assertIn("No se ha forzado", self.info.call_args.args[0])

    def test_default_cancel_confirmation(self):
        with unittest.mock.patch.object(api.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)) as run:
            self.assertFalse(api.ask_confirmation())
            args = run.call_args.args[0]
            self.assertIn("--default-cancel", args)
            self.assertIn("--ok-label=Reiniciar ahora", args)
            self.assertIn("--cancel-label=Más tarde", args)

    def test_local_active_graphical_session_required(self):
        environ = {"DISPLAY": ":0", "XDG_SESSION_ID": "7"}
        local = "User=1000\nClass=user\nType=x11\nRemote=no\nActive=yes\nState=active"
        def make_run(result):
            return lambda args: "" if "show-user" in args else result
        self.assertEqual(api.graphical_session(make_run(local), uid=1000, environ=environ), api.Session(True, True))
        for invalid in (local.replace("1000", "1001"), local.replace("Remote=no", "Remote=yes"),
                        local.replace("Class=user", "Class=greeter"), local.replace("Type=x11", "Type=tty")):
            self.assertEqual(api.graphical_session(make_run(invalid), uid=1000, environ=environ), api.Session(False, False))
        offline = local.replace("Active=yes", "Active=no").replace("State=active", "State=online")
        self.assertEqual(api.graphical_session(make_run(offline), uid=1000, environ=environ), api.Session(True, False))
        self.assertEqual(api.graphical_session(make_run(local), uid=0, environ=environ), api.Session(False, False))
        self.assertEqual(api.graphical_session(make_run(local), uid=1000, environ={}), api.Session(False, False))

    def test_generation_check(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            profile, booted = path / "profile", path / "booted"
            self.assertFalse(api.generation_pending(TARGET, profile, booted))
            first, second, unrelated = path / "generation1", path / "generation2", path / "generation3"
            first.mkdir()
            second.mkdir()
            unrelated.mkdir()
            first_target = hashlib.sha256(os.fsencode(str(first.resolve()))).hexdigest()
            second_target = hashlib.sha256(os.fsencode(str(second.resolve()))).hexdigest()
            profile.symlink_to(first)
            booted.symlink_to(first)
            self.assertFalse(api.generation_pending(first_target, profile, booted))
            profile.unlink()
            profile.symlink_to(second)
            self.assertTrue(api.generation_pending(second_target, profile, booted))
            profile.unlink()
            profile.symlink_to(unrelated)
            self.assertFalse(api.generation_pending(second_target, profile, booted))

    def test_real_profile_replaced_during_confirmation_never_reboots(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            profile, booted = path / "profile", path / "booted"
            a, b, c = (path / name for name in ("generation-a", "generation-b", "generation-c"))
            for generation in (a, b, c):
                generation.mkdir()
            booted.symlink_to(a)
            profile.symlink_to(b)
            target = hashlib.sha256(os.fsencode(str(b.resolve()))).hexdigest()
            self.current = parsed(target=target)
            self.prepared.side_effect = lambda identity: api.generation_pending(identity, profile, booted)

            def confirmation():
                profile.unlink()
                profile.symlink_to(c)
                return True

            self.confirm.side_effect = confirmation
            self.assertFalse(self.reboot(target=target))
            self.confirm.assert_called_once()
            self.call.assert_not_called()
            # The stale offer also cannot reach confirmation if clicked later.
            self.assertFalse(self.reboot(target=target))
            self.confirm.assert_called_once()
            self.call.assert_not_called()

    def test_runtime_lock_rejects_duplicate_watchers_and_symlinks(self):
        with tempfile.TemporaryDirectory() as temp, unittest.mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": temp}):
            name = "ayusos-update-watch.lock"
            fd = api.acquire_lock(name)
            self.assertIsNotNone(fd)
            try:
                self.assertIsNone(api.acquire_lock(name))
            finally:
                os.close(fd)
            fd = api.acquire_lock(name)
            self.assertIsNotNone(fd)
            os.close(fd)
            path = Path(temp) / name
            path.unlink()
            path.symlink_to(Path(temp) / "unrelated")
            self.assertIsNone(api.acquire_lock(name))
            self.assertFalse((Path(temp) / "unrelated").exists())


if __name__ == "__main__":
    unittest.main()
