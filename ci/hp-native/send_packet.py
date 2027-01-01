"""Run only inside isolated hplab simulator netns; never target outside fixture."""
import sys
from scapy.all import Ether, IP, IPv6, UDP, Raw, sendp
mode=sys.argv[1]
iface='hp-sim0'
guest='52:54:00:ab:cd:02'
# DNS header all zeros deliberately invalid: no service should answer.
# Good and bad unicast use separate synthetic source IPs (no replies).
def emit(ip,mac,port=5353):
    packet=Ether(dst=mac)/ip/UDP(sport=5353,dport=port)/Raw(b'\x00'*12)
    sendp(packet,iface=iface,count=3,inter=.1,verbose=False)
if mode=='v4-bad':emit(IP(src='192.0.2.11',dst='192.0.2.2',ttl=64),guest)
elif mode=='v4-good':emit(IP(src='192.0.2.12',dst='192.0.2.2',ttl=255),guest)
elif mode=='v6-bad':emit(IPv6(src='fd42:aa:2027::11',dst='fd42:aa:2027::2',hlim=64),guest)
elif mode=='v6-good':emit(IPv6(src='fd42:aa:2027::12',dst='fd42:aa:2027::2',hlim=255),guest)
elif mode=='v4-mcast':emit(IP(src='192.0.2.13',dst='224.0.0.251',ttl=255),'01:00:5e:00:00:fb')
elif mode=='v6-mcast':emit(IPv6(src='fd42:aa:2027::13',dst='ff02::fb',hlim=255),'33:33:00:00:00:fb')
else:raise ValueError('unsupported lab packet')
print('HP_LAB_PACKET_'+mode)
