#!/usr/bin/env python3
"""Guest-only allowlist control over private QEMU serial, no shell dispatch."""
import argparse
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess as sp
import termios
import time
import tty

TOOLS=Path('/mnt/guest')
SERIAL=Path('/dev/ttyS0')
OPS={'root-proof','tools-proof','gui-vt','boot-id','bazaar-wait','unlock-primary','validate','manual-install','shutdown'}
APPS=frozenset('core flatpak-offline activate-gui notice-start start-qbit start-writer start-bazaar start-thunderbird thunderbird-check start-chromium chromium-check chromium-customize chromium-check-custom stop-app office printing scanner scanner-saved desktop-customize desktop-persist desktop bazaar-check bazaar-calc-installed bazaar-calc-removed smb-start smb-check voluntary-remove simulate-pending retry-offline retry-online factory-default-apps'.split())
CUTS={'cut-update','cut-keep'}
SECURITY=frozenset('preflight signed-update boot-verify recover-update rollback-verify backup markers verify-keep verify-erase wrong-esp resume-keep live-erase'.split())
LIVE_SECURITY={'wrong-esp','resume-keep','live-erase','cut-keep'}
REQUEST=re.compile(r'RC3REQ ([a-zA-Z0-9_-]{1,32}) ([a-z0-9-]+)(?: ([a-z0-9-]+))?\Z')
ID=re.compile(r'[a-zA-Z0-9_-]{1,32}')
DISK_PASSWORD=b'Rc3DiskOnly8w9'

def require(condition, message):
    if not condition: raise RuntimeError(message)

def parse_request(line):
    if not isinstance(line,str) or len(line)>180: raise ValueError('oversize or invalid request')
    match=REQUEST.fullmatch(line)
    if not match: raise ValueError('invalid request syntax')
    marker,op,phase=match.groups()
    if not ((op in OPS and phase is None) or (op=='apps' and phase in APPS)
            or (op=='security' and phase in SECURITY) or (op=='cut' and phase in CUTS)):
        raise ValueError('operation/phase not allowed')
    return marker,op,phase

def validate_disks(rows,desktop):
    disks=[(r['name'],r.get('serial')) for r in rows if r['type']=='disk']
    expected=[('vda','ayusos-rc3-'+desktop+'-main'),('vdb','ayusos-rc3-'+desktop+'-bak')]
    require(sorted(disks)==sorted(expected),'unexpected disk identity')

def output(*args):
    return sp.check_output(args,text=True,timeout=30,stdin=sp.DEVNULL).strip()

def tools_proof():
    require(TOOLS.is_dir() and not TOOLS.is_symlink(),'invalid tools mountpoint')
    source,opts=output('findmnt','-rn','--mountpoint',str(TOOLS),'-o','SOURCE,OPTIONS').split()
    require('ro' in opts.split(',') and 'rw' not in opts.split(','),'tools not read-only')
    require(Path(source).is_block_device(),'tools source not a block device')
    require(output('lsblk','-dn','-o','TYPE',source)=='rom','tools source not a ROM')
    require(output('blkid','-s','LABEL','-o','value',source)=='RC3LAB','tools label mismatch')
    require(os.path.samefile(source,'/dev/disk/by-label/RC3LAB'),'tools label identity mismatch')

def guest_guard(desktop):
    require(os.geteuid()==0,'root required')
    require(output('systemd-detect-virt') in ('qemu','kvm'),'not disposable virtualization')
    require(Path('/sys/firmware/efi').is_dir(),'UEFI required')
    release=Path('/etc/os-release').read_text()
    require(re.search(r'^ID="?ayusos"?$',release,re.M),'wrong distro')
    require(re.search(r'^AYUSOS_RELEASE="?RC3-TESTING"?$',release,re.M),'wrong release')
    live=Path('/etc/ayusos/live')
    if live.exists():require(live.read_text().strip()=='RC3-TESTING','wrong Live marker')
    else:
        require(output('findmnt','-n','-o','FSTYPE','/')=='btrfs','installed root not Btrfs')
        source=output('findmnt','-n','--nofsroot','-o','SOURCE','/')
        require('/dev/vda2' in output('lsblk','-s','-nrpo','NAME',source).splitlines(),'installed root not primary')
    validate_disks(json.loads(output('lsblk','-J','-d','-o','NAME,TYPE,SERIAL'))['blockdevices'],desktop)
    require(output('blockdev','--getsize64','/dev/vda')==str(64*1024**3),'wrong primary size')
    require(output('blockdev','--getsize64','/dev/vdb')==str(4*1024**3),'wrong secondary size')
    tools_proof()
    return live.exists()

def check_mode(op,phase,live):
    if op in ('apps','validate','bazaar-wait'): require(not live,'installed operation on Live')
    if op in ('manual-install','unlock-primary'): require(live,'Live operation on installed root')
    if op in ('security','cut'):
        require((phase in LIVE_SECURITY)==live,'wrong root mode for security phase')

def write(fd,text):
    if not isinstance(text,bytes): text=text.encode('utf-8')
    while text:
        n=os.write(fd,text); text=text[n:]

def command_for(desktop,op,phase):
    """Fixed argv only. No shell command assembled from requester bytes."""
    if op=='apps': return ['bash',str(TOOLS/'apps/rc3_apps.sh'),desktop,phase]
    if op in ('security','cut'):return ['sh',str(TOOLS/'security/run-security.sh'),desktop,phase]
    if op=='validate':return ['bash',str(TOOLS/'guest-validate.sh'),desktop]
    if op=='manual-install':return ['sh',str(TOOLS/'manual-install/run-manual-install.sh'),desktop,'--confirm-fresh-disposable','RC3-LAB-ONLY']
    return None

def unlock(fd):
    require('ayusos.recovery=1' in Path('/proc/cmdline').read_text().split(),'recovery flag missing')
    require(output('lsblk','-dn','-o','PKNAME','/dev/vda2')=='vda','not primary partition')
    require(re.search(r'^Version:\s+2\s*$',output('cryptsetup','luksDump','/dev/vda2'),re.M),'not LUKS2')
    require(not Path('/dev/mapper/rcvm').exists(),'mapper already exists')
    require(not output('lsblk','-nrpo','MOUNTPOINT','/dev/vda2'),'primary mounted')
    rc=sp.run(['cryptsetup','open','--key-file','-','/dev/vda2','rcvm'],input=DISK_PASSWORD,
               stdout=fd,stderr=fd,timeout=120,check=False).returncode
    require(rc==0 and Path('/dev/mapper/rcvm').is_block_device(),'primary unlock failed')
    require('/dev/vda2' in output('lsblk','-s','-nrpo','NAME','/dev/mapper/rcvm').splitlines(),'wrong mapper backing')
    write(fd,'RC3_PRIMARY_UNLOCKED\n')

def dispatch(fd,desktop,op,phase):
    live=guest_guard(desktop)
    check_mode(op,phase,live)
    command=command_for(desktop,op,phase)
    if command:
        if op=='cut':
            # Child emits actual READY marker itself after transactional cut point.
            # ACK is only spawn, never proof/cut permission.
            sp.Popen(command,stdin=sp.DEVNULL,stdout=fd,stderr=fd,start_new_session=True)
            return 0
        timeout={'manual-install':6600,'security':7200,'apps':1800,'validate':300}[op]
        with sp.Popen(command,stdin=sp.DEVNULL,stdout=fd,stderr=fd,start_new_session=True) as proc:
            try: return proc.wait(timeout=timeout)
            except sp.TimeoutExpired:
                os.killpg(proc.pid,signal.SIGKILL);proc.wait()
                write(fd,'RC3LAB operation timed out\n');return 124
    if op=='root-proof':write(fd,'ROOT_IN_DISPOSABLE_GUEST\n')
    elif op=='tools-proof':write(fd,'RC3LAB_TOOLS_RO_PASS\nro\n')
    elif op=='boot-id':
        value=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        require(re.fullmatch(r'[0-9a-f-]{36}',value),'invalid boot ID')
        write(fd,value+'\n')
    elif op=='gui-vt':
        sessions=output('loginctl','--no-legend','list-sessions')
        for line in sessions.splitlines():
            if not line.strip():continue
            session=line.split()[0]
            require(re.fullmatch(r'[a-zA-Z0-9_.-]+',session),'invalid session ID')
            user=output('loginctl','show-session',session,'-p','Name','--value')
            if user==('nixos' if live else 'rc3test') and output('loginctl','show-session',session,'-p','Type','--value') in ('x11','wayland'):
                vt=output('loginctl','show-session',session,'-p','VTNr','--value')
                require(vt.isdecimal(),'invalid VT')
                write(fd,'RC3GUIVT='+vt+'\n')
    elif op=='bazaar-wait':
        end=time.monotonic()+1500
        while not Path('/var/lib/ayusos/bazaar-installed').is_file():
            if time.monotonic()>=end:return 124
            time.sleep(15)
    elif op=='unlock-primary':unlock(fd)
    elif op=='shutdown':
        os.sync()
        # Launch after reply in main loop; no shutdown before acknowledgement.
    else: raise RuntimeError('unreachable opcode')
    return 0

def read_lines(fd):
    """Bounded raw bytes line parser; discard oversized/nonascii lines."""
    buf=bytearray();oversize=False
    while True:
        chunk=os.read(fd,256)
        if not chunk: return
        for char in chunk:
            if char==10:
                if oversize:yield None
                else:
                    try:yield buf.decode('ascii')
                    except UnicodeError:yield None
                buf.clear();oversize=False
            elif not oversize:
                if len(buf)>=180:buf.clear();oversize=True
                else:buf.append(char)

def serve(desktop):
    guest_guard(desktop)
    require(SERIAL.is_char_device(),'serial device missing')
    # Other getty must not consume requests; only the authenticated local TTY
    # starts this daemon. No serial login, TCP socket, or host filesystem sharing.
    sp.run(['systemctl','stop','serial-getty@ttyS0.service'],check=False,stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=30)
    fd=os.open(SERIAL,os.O_RDWR|os.O_NOCTTY)
    old=termios.tcgetattr(fd)
    tty.setraw(fd,termios.TCSANOW)
    try:
        write(fd,f'\nRC3SERIAL_READY {desktop} uid=0\n')
        seen=set();cut_active=False
        for line in read_lines(fd):
            if line is None:write(fd,'RC3LAB_SERIAL_REJECT\n');continue
            try: marker,op,phase=parse_request(line)
            except ValueError:
                tokens=line.split(' ',2)
                if len(tokens)>=2 and tokens[0]=='RC3REQ' and ID.fullmatch(tokens[1]):write(fd,'\nRC3END '+tokens[1]+' 2\n')
                else:write(fd,'RC3LAB_SERIAL_REJECT\n')
                continue
            if marker in seen or cut_active:
                write(fd,'\nRC3END '+marker+' 2\n');continue
            seen.add(marker)
            # Avoid unbounded state allocation in an unattended lab.
            if len(seen)>4096:raise RuntimeError('request limit exceeded')
            write(fd,'\nRC3BEGIN '+marker+'\n')
            try: rc=dispatch(fd,desktop,op,phase)
            except (RuntimeError,ValueError,OSError,sp.SubprocessError) as err:
                # Do not echo request/exception values that might contain credentials.
                write(fd,'RC3LAB guarded operation failed: '+type(err).__name__+'\n');rc=1
            if rc<0:rc=128-rc
            write(fd,'\nRC3END '+marker+' '+str(rc)+'\n')
            if op=='cut' and rc==0:cut_active=True
            if op=='shutdown' and rc==0:
                time.sleep(1)
                sp.run(['systemctl','poweroff'],timeout=30,check=False,stdin=sp.DEVNULL,stdout=fd,stderr=fd)
                return
    finally:
        termios.tcsetattr(fd,termios.TCSANOW,old)
        os.close(fd)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('desktop',choices=('kde','xfce'))
    args=parser.parse_args();serve(args.desktop)
