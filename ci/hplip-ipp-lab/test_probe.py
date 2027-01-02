import unittest, types, re
from test_fallback import fn

class FakeError(Exception): pass
class Probe(unittest.TestCase):
    def runprobe(self, responses, models=None, network=None, search='', filter=None):
        calls=[]
        def make(ip,port):
            calls.append(ip);return responses.get(ip,(1,''))
        def parse(uri):
            m=re.fullmatch(r'(hp|ipp):/net/([^?]+)\?ip=([^&]+)',uri)
            if not m:raise FakeError()
            b,model,ip=m.groups();return b,b=='hp','net',model,'','',ip,'',1
        ns=dict(DEFAULT_PROBE_BUS=('net',),DEFAULT_FILTER=None,VALID_BUSES=('net','usb','par','cups'),re=re,log=types.SimpleNamespace(**{x:lambda *_:None for x in ('debug','error')}),socket=types.SimpleNamespace(),Error=FakeError, update_spinner=lambda:None,cleanup_spinner=lambda:None,hpmudext=types.SimpleNamespace(make_net_uri=make,HPMUD_R_OK=0),to_string_utf8=lambda s:s,parseDeviceURI=parse,queryModelByModel=lambda m:(models or {'DeskJet_2700_series':{'support-type':2}}).get(m),SUPPORT_TYPE_NONE=0,__checkFilter=lambda f,m:m.get('scan-type',0)>0, avahi=types.SimpleNamespace(ipp_candidates=lambda:tuple(responses),detectNetworkDevices=lambda *_:network or {}),mdns=types.SimpleNamespace(detectNetworkDevices=lambda *_:network or {}),slp=types.SimpleNamespace(detectNetworkDevices=lambda *_:network or {}),parseDeviceID=lambda x:{'MDL':x},models=types.SimpleNamespace(normalizeModelName=lambda x:x))
        probe=fn('device.py','probeDevices',ns)
        return probe(bus=('net',),net_search='mdns',search=search,filter=filter),calls
    def test_hp(self):
        uri='hp:/net/DeskJet_2700_series?ip=192.168.3.22';self.assertEqual(self.runprobe({'192.168.3.22':(0,uri)})[0],{uri:('DeskJet_2700_series','DeskJet_2700_series','192.168.3.22')})
    def test_native_fails(self):self.assertEqual(self.runprobe({'192.168.3.22':(1,'')})[0],{})
    def test_wrong_uri(self):self.assertEqual(self.runprobe({'192.168.3.22':(0,'hp:/net/DeskJet_2700_series?ip=192.168.3.23')})[0],{})
    def test_non_hp(self):self.assertEqual(self.runprobe({'192.168.3.22':(0,'ipp:/net/DeskJet_2700_series?ip=192.168.3.22')})[0],{})
    def test_unsupported(self):self.assertEqual(self.runprobe({'192.168.3.22':(0,'hp:/net/Unknown?ip=192.168.3.22')})[0],{})
    def test_filtered(self):self.assertEqual(self.runprobe({'192.168.3.22':(0,'hp:/net/DeskJet_2700_series?ip=192.168.3.22')},filter={'scan-type':1})[0],{})
    def test_search(self):self.assertEqual(self.runprobe({'192.168.3.22':(0,'hp:/net/DeskJet_2700_series?ip=192.168.3.22')},search='LaserJet')[0],{})
    def test_existing_and_new(self):
        a='hp:/net/DeskJet_2700_series?ip=192.168.3.22';b='hp:/net/DeskJet_2700_series?ip=192.168.3.23'
        d,calls=self.runprobe({'192.168.3.22':(0,a),'192.168.3.23':(0,b)},network={'192.168.3.22':{'num_devices':1,'num_ports':1,'device1':'DeskJet_2700_series'}})
        self.assertEqual(set(d),{a,b}); self.assertEqual(calls,['192.168.3.22','192.168.3.23'])
if __name__=='__main__':unittest.main(verbosity=2)
