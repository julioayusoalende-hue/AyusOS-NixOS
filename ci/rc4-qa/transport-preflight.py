"""Real, short, read-only exact Live-image test of private serial transport."""
import argparse, hashlib
from rc3_vm import Lab
p=argparse.ArgumentParser()
for v in ('iso','sha256','desktop','tools-iso','work'):p.add_argument('--'+v,required=True)
a=p.parse_args()
lab=Lab(a.iso,a.desktop,a.work,a.tools_iso,a.sha256,memory=6144)
try:
    lab.start('live',online=False)
    lab.wait_text(r'instalar|install|bienvenid[ao]|welcome',timeout=200,tag='preflight-real-live-desktop')
    lab.enter_root_tty(installed=False)
    # Large arbitrary mixed-case/punctuation payload crosses serial transport,
    # and preserves exact bytes and per-request nonces, not keyboard emulation.
    value=('ABCdef0123!@#$/?:_-+='*450)
    want=hashlib.sha256(value.encode()).hexdigest()
    lab.run_guest("printf %s '"+value+"' | sha256sum",marker=want,timeout=60)
    lab.run_guest('printf "NONZERO_EXPECTED\\n"; exit 19',marker=None,check=False)
    assert lab.last_guest_rc==19 and 'NONZERO_EXPECTED' in lab.last_guest_output
    for i in range(3):
        lab.gui()
        lab.wait_text(r'instalar|install|bienvenid[ao]|welcome',timeout=35,tag='preflight-real-gui-'+str(i))
        lab.run_guest('echo SERIAL_ROUNDTRIP_'+str(i),marker='SERIAL_ROUNDTRIP_'+str(i),timeout=30)
    print('RC4_REAL_SERIAL_NONCE_EXIT_OUTPUT_GUI_TTY_PASS',flush=True)
    lab.shutdown_guest(timeout=90)
    lab.verify_secondary()
finally:
    if lab.proc:lab.stop(force=True)
