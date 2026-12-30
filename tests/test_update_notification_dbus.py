"""Exercise the Freedesktop notification transport against an isolated D-Bus.

Run under dbus-run-session with PyGObject, never on a user's real session.
No shutdown or GTK dialog command is invoked in this test.
"""
import multiprocessing
import os
from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import update_notifications as api

TARGET = "a" * 64
OTHER_TARGET = "b" * 64

XML = """<node><interface name='org.freedesktop.Notifications'>
 <method name='GetCapabilities'><arg type='as' direction='out'/></method>
 <method name='Notify'>
  <arg type='s' direction='in'/><arg type='u' direction='in'/><arg type='s' direction='in'/>
  <arg type='s' direction='in'/><arg type='s' direction='in'/><arg type='as' direction='in'/>
  <arg type='a{sv}' direction='in'/><arg type='i' direction='in'/><arg type='u' direction='out'/>
 </method>
 <method name='CloseNotification'><arg type='u' direction='in'/></method>
 <signal name='ActionInvoked'><arg type='u'/><arg type='s'/></signal>
 <signal name='NotificationClosed'><arg type='u'/><arg type='u'/></signal>
</interface></node>"""


def server(pipe, actions):
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    loop = GLib.MainLoop()
    name = api.Transport.NAME
    path = api.Transport.PATH
    ids = 0

    def method(_conn, _sender, _path, _iface, method_name, parameters, invocation):
        nonlocal ids
        if method_name == "GetCapabilities":
            invocation.return_value(GLib.Variant("(as)", (["actions"] if actions else [],)))
        elif method_name == "Notify":
            ids += 1
            pipe.send(("notify", ids, parameters.unpack()))
            invocation.return_value(GLib.Variant("(u)", (ids,)))
        elif method_name == "CloseNotification":
            ident, = parameters.unpack()
            pipe.send(("close", ident))
            invocation.return_value(None)
        else:
            invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", "invalid")

    node = Gio.DBusNodeInfo.new_for_xml(XML)
    bus.register_object(path, node.interfaces[0], method, None, None)
    # DO_NOT_QUEUE; fail rather than touching a real desktop's notification bus.
    result = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                           GLib.Variant("(su)", (name, 4)), GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, 5000, None)
    if result.unpack() != (1,):
        pipe.send(("error", "notification service is already running"))
        return
    pipe.send(("ready",))

    def commands():
        while pipe.poll():
            cmd = pipe.recv()
            if cmd[0] == "stop":
                loop.quit()
                return False
            if cmd[0] == "action":
                bus.emit_signal(None, path, name, "ActionInvoked", GLib.Variant("(us)", cmd[1:]))
            elif cmd[0] == "dismiss":
                bus.emit_signal(None, path, name, "NotificationClosed", GLib.Variant("(uu)", (cmd[1], 2)))
        return True
    GLib.timeout_add(10, commands)
    loop.run()


@unittest.skipUnless(os.environ.get("AYUSOS_TEST_ISOLATED_DBUS") == "1", "requires explicit isolated dbus-run-session")
class DbusTransportTest(unittest.TestCase):
    def start_server(self, actions):
        self.ctx = multiprocessing.get_context("spawn")
        pipe, child = self.ctx.Pipe()
        process = self.ctx.Process(target=server, args=(child, actions), daemon=True)
        process.start()
        child.close()

        def cleanup():
            if process.is_alive():
                pipe.send(("stop",))
                process.join(3)
            if process.is_alive():
                process.terminate()
                process.join(3)
            pipe.close()

        self.addCleanup(cleanup)
        self.pipe = pipe
        self.assertEqual(self.recv(), ("ready",))
        self.events = []
        self.transport = api.Transport(lambda seq, target, action: self.events.append((seq, target, action)))

    def recv(self):
        self.assertTrue(self.pipe.poll(5), "fake notification server did not respond")
        return self.pipe.recv()

    def wait_signal(self, predicate):
        from gi.repository import GLib
        context = GLib.MainContext.default()
        until = time.monotonic() + 3
        while time.monotonic() < until:
            while context.pending():
                context.iteration(False)
            if predicate():
                return True
            time.sleep(0.01)
        return False

    def send(self, sequence=42):
        self.transport.send(api.Event("Reinicio pendiente", api.REBOOT_BODY, sequence, TARGET))
        kind, ident, args = self.recv()
        self.assertEqual(kind, "notify")
        self.assertEqual(args[0], "AyusOS")
        self.assertEqual(args[3], "Reinicio pendiente")
        self.assertEqual(args[6]["desktop-entry"], "ayusos-update-status")
        self.assertEqual(args[7], 0)
        return ident, args

    def test_action_and_dismiss_via_real_bus(self):
        self.start_server(actions=True)
        ident, args = self.send()
        self.assertEqual(args[5], ["reboot", "Reiniciar ahora", "later", "Más tarde"])
        self.pipe.send(("action", ident, "reboot"))
        self.assertTrue(self.wait_signal(lambda: self.events == [(42, TARGET, "reboot")]))
        self.assertEqual(self.recv(), ("close", ident))
        ident, _ = self.send(43)
        self.pipe.send(("dismiss", ident))
        self.assertTrue(self.wait_signal(lambda: ident not in self.transport.owners))
        self.assertEqual(self.events, [(42, TARGET, "reboot")])
        ident, _ = self.send(44)
        self.pipe.send(("action", ident, "later"))
        self.assertTrue(self.wait_signal(lambda: self.events[-1] == (44, TARGET, "later")))
        self.assertEqual(self.recv(), ("close", ident))
        ident, _ = self.send(45)
        self.transport.close_stale((45, OTHER_TARGET))
        self.assertEqual(self.recv(), ("close", ident))
        self.assertNotIn(ident, self.transport.owners)

    def test_no_actions_fallback_via_real_bus(self):
        self.start_server(actions=False)
        ident, args = self.send()
        self.assertEqual(args[5], [])
        self.assertIn("menú «AyusOS · Actualizaciones»", args[4])
        # Even if the server sends an unsolicited action, don't dispatch it.
        self.pipe.send(("action", ident, "reboot"))
        self.pipe.send(("dismiss", ident))
        self.assertTrue(self.wait_signal(lambda: ident not in self.transport.owners))
        self.assertEqual(self.events, [])


if __name__ == "__main__":
    unittest.main()
