import ast, socket, subprocess, json, unittest, types
from pathlib import Path
from unittest.mock import patch

def fn(path,name,ns):
    n=next(n for n in ast.parse(Path(path).read_text()).body if isinstance(n,ast.FunctionDef) and n.name==name)
    exec(compile(ast.Module(body=[n],type_ignores=[]),path,'exec'),ns)
    return ns[name]

candidate=fn('avahi.py','ipp_candidates',{'socket':socket})

def row(ip,txt='"ty=HP DeskJet 2700 series"',iface='wlan0',service='_ipp._tcp',family='IPv4',domain='local'):
    return ';'.join(['=',iface,family,'Printer',service,domain,'printer.local',ip,'631',txt])

class Cases(unittest.TestCase):
    def run_candidate(self, rows, route=None, second=()):
        def runner(args, **kw):
            if args[0]=='avahi-browse':
                self.assertEqual(args[1], '-prt')
                return types.SimpleNamespace(stdout=('\n'.join(rows if args[-1]=='_ipp._tcp' else second)).encode())
            ip=args[-1]; return types.SimpleNamespace(stdout=json.dumps(route(ip) if route else [{'dev':'wlan0','dst':ip}]).encode())
        with patch.object(socket,'if_nametoindex',return_value=1),patch.object(subprocess,'run',side_effect=runner):return candidate()
    def test_hp(self):self.assertEqual(self.run_candidate([row('192.168.3.22')]),('192.168.3.22',))
    def test_hp_product(self):self.assertEqual(self.run_candidate([row('192.168.3.22','"product=(HP DeskJet 2700)"')]),('192.168.3.22',))
    def test_brother(self):self.assertEqual(self.run_candidate([row('192.168.3.23','"ty=Brother"')]),())
    def test_duplicate(self):self.assertEqual(self.run_candidate([row('192.168.3.22')],second=[row('192.168.3.22',service='_ipps._tcp')]),('192.168.3.22',))
    def test_routed(self):self.assertEqual(self.run_candidate([row('192.168.3.22')],lambda ip:[{'dev':'wlan0','gateway':'192.168.3.1'}]),())
    def test_wrong_interface(self):self.assertEqual(self.run_candidate([row('192.168.3.22')],lambda ip:[{'dev':'eth0'}]),())
    def test_wrong_family(self):self.assertEqual(self.run_candidate([row('fe80::1',family='IPv6')]),())
    def test_loopback_and_mcast(self):self.assertEqual(self.run_candidate([row('127.0.0.1'),row('224.0.0.251'),row('0.0.0.0')]),())
    def test_wrong_domain(self):self.assertEqual(self.run_candidate([row('192.168.3.22',domain='example.com')]),())
    def test_wrong_service(self):self.assertEqual(self.run_candidate([row('192.168.3.22',service='_ssh._tcp')]),())
    def test_invalid(self):self.assertEqual(self.run_candidate(['=;x',row('not-an-ip')]),())
    def test_maximum(self):self.assertEqual(len(self.run_candidate([row('192.168.3.'+str(i)) for i in range(10,30)])),8)
    def test_timeout(self):
        with patch.object(subprocess,'run',side_effect=subprocess.TimeoutExpired('avahi-browse',6)):self.assertEqual(candidate(),())

if __name__=='__main__':unittest.main(verbosity=2)
