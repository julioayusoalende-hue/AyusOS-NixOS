"""Actual isolated D-Bus wire protocol; synthetic server, no user session."""
import os,pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"scripts"))
import stable_gui as G
from test_update_notification_dbus import DbusTransportTest

@unittest.skipUnless(os.environ.get("AYUSOS_TEST_ISOLATED_DBUS")=="1","requires dbus-run-session")
class StableDbus(unittest.TestCase):
    recv=DbusTransportTest.recv
    wait_signal=DbusTransportTest.wait_signal
    def start_server(self,actions):
        DbusTransportTest.start_server(self,actions)
        self.events=[]
        self.transport=G.Transport(self.events.append)
    def test_exact_apply_action_and_dismiss_later(self):
        self.start_server(True)
        key=("available","fixture-boot",4,"a"*64,True,"manual-review")
        event=G.Event("Actualización disponible","Entrega firmada",key,"apply")
        self.transport.send(event)
        kind,ident,args=self.recv();self.assertEqual(kind,"notify")
        self.assertEqual(args[5],["apply","Preparar actualización","later","Más tarde"])
        self.assertEqual(args[6]["desktop-entry"],"ayusos-stable-update-status")
        # No unexpected action can trigger callback.
        self.pipe.send(("action",ident,"confirm"))
        self.pipe.send(("action",ident,"apply"))
        self.assertTrue(self.wait_signal(lambda:self.events==[event]))
        self.assertEqual(self.recv(),("close",ident))
        self.transport.send(event)
        _,ident,_=self.recv();self.pipe.send(("action",ident,"later"))
        self.assertTrue(self.wait_signal(lambda:ident not in self.transport.owners))
        self.assertEqual(self.recv(),("close",ident))
        self.assertEqual(self.events,[event])
        self.transport.send(event);_,ident,_=self.recv()
        self.transport.close_stale(("current",))
        self.assertEqual(self.recv(),("close",ident))
        self.assertNotIn(ident,self.transport.owners)
    def test_confirm_reboot_and_check_actions(self):
        self.start_server(True)
        for act in ("confirm","reboot","check"):
            e=G.Event("Estado","Texto",(act,),act)
            self.transport.send(e);_,ident,args=self.recv()
            self.assertEqual(args[5],[act,G.ACTION_LABEL[act],"later","Más tarde"])
            self.pipe.send(("action",ident,act))
            self.assertTrue(self.wait_signal(lambda:self.events and self.events[-1]==e))
            self.assertEqual(self.recv(),("close",ident))
    def test_no_capability_fallback_never_dispatches(self):
        self.start_server(False)
        e=G.Event("Reinicio pendiente","Texto",("reboot",),"reboot")
        self.transport.send(e);_,ident,args=self.recv()
        self.assertEqual(args[5],[])
        self.assertIn("menú «AyusOS · Actualizaciones»",args[4])
        self.pipe.send(("action",ident,"reboot"))
        self.pipe.send(("dismiss",ident))
        self.assertFalse(self.events)
        self.assertNotIn(ident,self.transport.owners)

if __name__=="__main__":unittest.main()
