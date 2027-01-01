import unittest
from tty_bridge import *
class Tests(unittest.TestCase):
 def test_getty_no_login(self):
    self.assertIsNone(state('Created slice Slice /system/getty.\nStarted Getty on tty3.','rc3test'))
 def test_live_actual_ocr(self):
    self.assertEqual(state('ayusos-live login: nixos (automatic login)\nInixostayusos-live:“1$ _','nixos'),'user')
 def test_login(self):
    self.assertEqual(state('Welcome\nayusos login: _','rc3test'),'login')
 def test_historic_login(self):
    self.assertIsNone(state('ayusos login: _\nStarted Getty on tty3.','rc3test'))
 def test_password(self):
    self.assertEqual(state('[sudo] password for rc3test:', 'rc3test'),'password')
    self.assertEqual(state('Contraseña:', 'rc3test'),'password')
 def test_root(self):
    self.assertEqual(state('[root@host:~]# _','rc3test'),'root')
 def test_no_blind_password(self):
    self.assertIsNone(state('The nixos and root accounts have empty passwords.','nixos'))
 def test_wait(self):
    q=iter(['Started Getty on tty3.','ayusos login:'])
    self.assertEqual(await_state(lambda:next(q),'rc3test',['login'],clock=lambda:0,pause=lambda _:None),'login')
 def test_timeout(self):
    now=[0]
    def pause(n):now[0]+=n
    with self.assertRaises(TimeoutError):await_state(lambda:'Started Getty','rc3test',['login'],seconds=3,clock=lambda:now[0],pause=pause)
if __name__=='__main__':unittest.main()
