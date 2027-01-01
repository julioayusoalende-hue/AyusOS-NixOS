import unittest
from pathlib import Path
from dialog_identity import TITLE, ARGS, active_window,window_pid,zenity_from_gui,verify_process
class Test(unittest.TestCase):
    z=Path('/nix/store/'+'a'*32+'-zenity-4.2.2/bin/zenity')
    gui=Path('/nix/store/'+'b'*32+'-ayusos-rc4-testing-gui')
    def data(self):return dict(exe=str(self.z.with_name('.zenity-wrapped')),argv=[str(self.z),*ARGS],uid=1000,parent_uid=1000,parent_argv=['/nix/store/python/bin/python3','-I',str(self.gui),'--notify'],zenity=self.z,gui_path=self.gui,root_owned_readonly=True)
    def test_native_window(self):
        self.assertEqual(active_window('_NET_ACTIVE_WINDOW(WINDOW): window id # 0x4a00002'),'0x4a00002')
        self.assertEqual(window_pid(f'_NET_WM_PID(CARDINAL) = 1541\n_NET_WM_NAME(UTF8_STRING) = "{TITLE}"\nWM_CLASS(STRING) = "zenity", "Zenity"'),1541)
    def test_wrong_window(self):
        with self.assertRaises(ValueError):window_pid('_NET_WM_PID(CARDINAL) = 1541\n_NET_WM_NAME(UTF8_STRING) = "Different"\nWM_CLASS(STRING) = "zenity", "Zenity"')
    def test_duplicate_pid(self):
        with self.assertRaises(ValueError):window_pid(f'_NET_WM_PID(CARDINAL) = 1541\n_NET_WM_PID(CARDINAL) = 1542\n_NET_WM_NAME(UTF8_STRING) = "{TITLE}"\nWM_CLASS(STRING) = "zenity", "Zenity"')
    def test_immutable_gui_assignment(self):self.assertEqual(zenity_from_gui(f'ZENITY={str(self.z)!r}'),self.z)
    def test_valid_notify(self):self.assertEqual(verify_process(**self.data()),'notification')
    def test_valid_manual(self):
        d=self.data();d['parent_argv'].pop();self.assertEqual(verify_process(**d),'manual')
    def test_wrong_body(self):
        d=self.data();d['argv'][-1]='--text=Different operation';self.assertRaises(ValueError,verify_process,**d)
    def test_missing_default_cancel(self):
        d=self.data();d['argv'].remove('--default-cancel');self.assertRaises(ValueError,verify_process,**d)
    def test_wrong_binary(self):
        d=self.data();d['exe']='/tmp/zenity';self.assertRaises(ValueError,verify_process,**d)
    def test_wrong_parent(self):
        d=self.data();d['parent_argv'][2]='/tmp/gui';self.assertRaises(ValueError,verify_process,**d)
    def test_writable_binary(self):
        d=self.data();d['root_owned_readonly']=False;self.assertRaises(ValueError,verify_process,**d)
if __name__=='__main__':unittest.main(verbosity=2)
