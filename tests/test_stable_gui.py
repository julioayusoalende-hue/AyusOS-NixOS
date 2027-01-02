"""Private host tests: real parser/files, mock desktop and privileged endpoints."""
import json,os,pathlib,subprocess,tempfile,time,unittest
from unittest.mock import patch,Mock
import sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"scripts"))
import stable_gui as G
import update_notifications as B

BOOT="b0a41000-1111-2222-3333-444444444444"
DIGEST="a"*64
TARGET="b"*64
def raw(**kw):
    d=dict(status="available",checkedAt=1000,bootId=BOOT,sequence=4,rebootNeeded=False,
           manifestSha256=DIGEST,manualAllowed=True,reason="manual-review")
    d.update(kw);return json.dumps(d).encode()
def notice(**kw):return G.parse_notice(raw(**kw))
def session():return B.Session(True,True)
def result(token="",rc=0):return subprocess.CompletedProcess([],rc,token,"")

class StableGui(unittest.TestCase):
    def test_exact_status_and_eligibility(self):
        n=notice()
        self.assertEqual(G.actions(n),["apply","check"])
        for reason in ("power","prepared-profile","rollback-held","protected"):
            self.assertEqual(G.actions(notice(manualAllowed=False,reason=reason)),["check"])
        for status in ("pending","current","error","major-review-required","rollback-held","applied"):
            self.assertEqual(G.actions(notice(status=status,manualAllowed=False,reason="protected")),["check"])
        self.assertEqual(G.actions(notice(status="confirm-needed",manualAllowed=False,reason="protected")),["confirm","check"])
        untrusted=json.loads(raw());del untrusted["manualAllowed"]
        self.assertEqual(G.actions(G.parse_notice(json.dumps(untrusted).encode())),["check"])
    def test_bad_eligibility_and_schema(self):
        for changes in (dict(status="major-review-required"),dict(reason="power"),dict(manifestSha256="bad"),dict(sequence=True),
                        dict(manualAllowed="true"),dict(secret="secret"),dict(bootId="bad"),dict(rebootNeeded=True,rebootSequence=4,rebootTarget=TARGET)):
            with self.subTest(changes=changes),self.assertRaises((ValueError,TypeError)):notice(**changes)
        with self.assertRaises(ValueError):G.parse_notice(raw()[:-1]+b',"status":"available"}')
    def test_secure_fresh_notice_read(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"notice";p.write_bytes(raw());p.chmod(0o644)
            self.assertIsNotNone(G.read_notice(p,os.getuid(),now=lambda:1001))
            self.assertIsNone(G.read_notice(p,os.getuid(),now=lambda:999))
            self.assertIsNone(G.read_notice(p,os.getuid(),now=lambda:1000+G.MAX_AGE+1))
            p.chmod(0o666);self.assertIsNone(G.read_notice(p,os.getuid(),now=lambda:1001))
            p.unlink();p.symlink_to("/dev/null");self.assertIsNone(G.read_notice(p,os.getuid(),now=lambda:1001))
    def test_manual_exact_immutable_root_command(self):
        n=notice();calls=[];info=[]
        self.assertTrue(G.perform("apply",G.identity(n),read=lambda:n,session=session,confirm=lambda *_:True,info=info.append,call=lambda args:calls.append(args) or result("prepared-for-boot\n")))
        self.assertEqual(calls,[[G.PKEXEC,G.ROOT_COMMAND,"--apply",DIGEST]])
        self.assertIn("Reinicia cuando quieras",info[-1])
    def test_manual_cancel_and_changed_notice_no_privilege(self):
        n=notice();call=Mock();info=Mock()
        self.assertFalse(G.perform("apply",G.identity(n),read=lambda:n,session=session,confirm=lambda *_:False,call=call,info=info))
        changed=notice(manifestSha256="c"*64);reads=iter([n,changed])
        self.assertFalse(G.perform("apply",G.identity(n),read=lambda:next(reads),session=session,confirm=lambda *_:True,call=call,info=info))
        call.assert_not_called()
    def test_incompatible_and_pending_never_apply(self):
        call=Mock()
        for n in (notice(reason="power",manualAllowed=False),notice(status="pending",manualAllowed=False),notice(status="rollback-held",manualAllowed=False),notice(status="major-review-required",manualAllowed=False)):
            self.assertFalse(G.perform("apply",G.identity(n),read=lambda:n,session=session,confirm=lambda *_:True,call=call,info=lambda _:None))
        call.assert_not_called()
    def test_failed_or_false_success_no_prepared_message(self):
        n=notice()
        for response in [result("prepared-for-boot",1),result("diagnostic\nprepared-for-boot",0),result("available",0),result("",126)]:
            info=[]
            self.assertFalse(G.perform("apply",G.identity(n),read=lambda:n,session=session,confirm=lambda *_:True,call=lambda _:response,info=info.append))
            self.assertNotIn("Actualización preparada.",info[-1])
    def test_check_only_fixed_unit_no_privileged_arbitrary_command(self):
        calls=[]
        self.assertTrue(G.perform("check",None,read=lambda:notice(manualAllowed=False,reason="power"),session=session,call=lambda args:calls.append(args) or result(),info=lambda _:None))
        self.assertEqual(calls,[[G.SYSTEMCTL,"start","ayusos-stable-check.service"]])
        self.assertFalse(G.perform("check",None,read=lambda:None,session=lambda:B.Session(True,False),call=lambda args:calls.append(args) or result(),info=lambda _:None))
        self.assertEqual(len(calls),1)
    def test_confirm_booted_explicit_confirmation(self):
        n=notice(status="confirm-needed",manualAllowed=False,reason="protected")
        call=Mock(return_value=result("applied\n"))
        self.assertFalse(G.perform("confirm",G.identity(n),read=lambda:n,session=session,confirm=lambda *_:False,call=call,info=lambda _:None))
        call.assert_not_called()
        self.assertTrue(G.perform("confirm",G.identity(n),read=lambda:n,session=session,confirm=lambda *_:True,call=call,info=lambda _:None))
        call.assert_called_once_with([G.PKEXEC,G.ROOT_COMMAND,"--confirm-booted"])
    def test_reboot_stale_and_guard(self):
        n=notice(status="prepared-for-boot",manualAllowed=False,reason="prepared-profile",rebootNeeded=True,rebootSequence=4,rebootTarget=TARGET)
        self.assertEqual(G.actions(n,reboot_ok=lambda _:True),["reboot","check"])
        self.assertEqual(G.actions(n,reboot_ok=lambda _:False),["check"])
        request=Mock(return_value=True)
        self.assertTrue(G.perform("reboot",G.identity(n),read=lambda:n,session=session,reboot_ok=lambda _:True,reboot=request,info=lambda _:None))
        self.assertEqual(request.call_args.args,(4,TARGET))
        self.assertEqual(B.REBOOT_COMMAND,["systemctl","--check-inhibitors=yes","reboot"])
    def test_event_dedup_and_notification_failure_retries(self):
        class T:
            def __init__(self):self.events=[];self.fail=True;self.stale=[]
            def close_stale(self,x):self.stale.append(x)
            def send(self,e):
                if self.fail:raise ValueError("fixture")
                self.events.append(e)
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"seen";t=T();n=[notice()]
            w=G.Watcher(t,p,lambda:n[0])
            with self.assertRaises(ValueError):w.poll()
            self.assertIsNone(w.seen)
            t.fail=False;w.poll();w.poll();self.assertEqual(len(t.events),1)
            self.assertEqual(t.events[0].action,"apply")
            n[0]=notice(manifestSha256="c"*64);w.poll();self.assertEqual(len(t.events),2)
            n[0]=notice(status="error",manualAllowed=False,reason="busy");w.poll()
            n[0]=notice(status="error",manualAllowed=False,reason="busy",sequence=5,checkedAt=1010);w.poll()
            self.assertEqual(len(t.events),3)
            self.assertEqual(t.events[-1].action,"check")
    def test_no_actions_for_unconfirmed_major_or_rollback(self):
        for status in ("major-review-required","rollback-held","applied"):
            self.assertIsNone(G.event_for(notice(status=status,manualAllowed=False)).action)
        self.assertEqual(G.event_for(notice(status="confirm-needed",manualAllowed=False)).action,"confirm")
        self.assertIsNone(G.event_for(notice(status="pending",manualAllowed=False)))
    def test_transport_mocked_exact_actions_later_and_stale(self):
        class V:
            def __init__(self,typ,value):self.value=value
            def unpack(self):return self.value
        class L:
            Variant=V
            class Error(Exception):pass
        calls=[];events=[]
        t=G.Transport.__new__(G.Transport);t.GLib=L;t.owners={};t.callback=events.append
        number=[0];caps=[True]
        def call(name,params,result=None):
            calls.append((name,None if params is None else params.unpack()))
            if name=="GetCapabilities":return V(None,(["actions"] if caps[0] else [],))
            if name=="Notify":number[0]+=1;return V(None,(number[0],))
            return V(None,())
        t._call=call
        event=G.Event("Firmada","Preparar",("available",4,DIGEST),"apply")
        t.send(event)
        self.assertEqual(calls[-1][1][5],["apply","Preparar actualización","later","Más tarde"])
        t._signal(None,None,None,None,"ActionInvoked",V(None,(1,"confirm")))
        self.assertEqual(events,[])
        t._signal(None,None,None,None,"ActionInvoked",V(None,(1,"apply")))
        self.assertEqual(events,[event]);self.assertEqual(calls[-1],("CloseNotification",(1,)))
        t.send(event);t._signal(None,None,None,None,"ActionInvoked",V(None,(2,"later")))
        self.assertEqual(events,[event]);self.assertEqual(calls[-1],("CloseNotification",(2,)))
        t.send(event);t.close_stale(("current",))
        self.assertEqual(calls[-1],("CloseNotification",(3,)))
        caps[0]=False;t.send(event)
        self.assertEqual(calls[-1][1][5],[]);self.assertIn("menú",calls[-1][1][4])
        t._signal(None,None,None,None,"ActionInvoked",V(None,(4,"apply")))
        self.assertEqual(events,[event])

if __name__=="__main__":unittest.main()
