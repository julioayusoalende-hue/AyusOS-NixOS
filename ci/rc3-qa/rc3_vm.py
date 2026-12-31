#!/usr/bin/env python3
"""Runner-only QMP lab for a real Calamares install. Never expose a host disk.

This harness fails rather than clicking an unverified destructive confirmation.
It is intentionally separate from release code and has no access to signing keys.
"""
from __future__ import annotations
import argparse
import base64
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import subprocess
import time
import threading
import unicodedata
import uuid
from dataclasses import dataclass
from PIL import Image,ImageOps

DESKTOPS = ('kde', 'xfce')
USER = 'rc3test'
PASSWORD = 'Rc3LabOnly4v7'
DISK_PASSWORD = 'Rc3DiskOnly8w9'
TOOLS_LABEL = 'RC3LAB'
TOOLS_MOUNT = '/mnt/guest'


def norm(text):
    text = ''.join(c for c in unicodedata.normalize('NFKD', text.lower())
                   if not unicodedata.combining(c))
    return ' '.join(text.split())


def digest(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


@dataclass
class Hit:
    text: str
    x: int
    y: int
    w: int
    h: int
    @property
    def center(self):
        return self.x + self.w // 2, self.y + self.h // 2


class QMP:
    def __init__(self, path, timeout=30):
        self.socket = socket.socket(socket.AF_UNIX)
        self.socket.settimeout(timeout)
        deadline = time.monotonic() + timeout
        while True:
            try:
                self.socket.connect(str(path))
                break
            except (FileNotFoundError, ConnectionRefusedError):
                if time.monotonic() >= deadline:
                    raise
                time.sleep(.2)
        self.reader = self.socket.makefile('rb')
        greeting = self._read()
        if 'QMP' not in greeting:
            raise RuntimeError('No QMP greeting')
        self.counter = 0
        self.cmd('qmp_capabilities')

    def _read(self):
        line = self.reader.readline()
        if not line:
            raise EOFError('QMP disconnected')
        return json.loads(line)

    def cmd(self, command, **args):
        self.counter += 1
        identifier = self.counter
        self.socket.sendall((json.dumps(dict(execute=command, arguments=args, id=identifier))
                             + '\n').encode())
        while True:
            response = self._read()
            if response.get('id') != identifier:
                continue
            if 'error' in response:
                raise RuntimeError(f'QMP {command}: {response["error"]}')
            return response.get('return')

    def hmp(self, command):
        return self.cmd('human-monitor-command', **{'command-line': command})

    def key(self, key, hold=35):
        if not re.fullmatch(r'[a-zA-Z0-9_-]+', key):
            raise ValueError(f'Invalid QMP key: {key!r}')
        self.hmp(f'sendkey {key} {hold}')
        time.sleep(.07)

    def mouse(self, x, y, width, height, button='left', double=False):
        if button not in ('left', 'right') or not (0 <= x < width and 0 <= y < height):
            raise ValueError('Mouse target outside screen')
        self.cmd('input-send-event', events=[
            {'type':'abs','data':{'axis':'x','value':int(x*32767/max(1,width-1))}},
            {'type':'abs','data':{'axis':'y','value':int(y*32767/max(1,height-1))}}])
        time.sleep(.09)
        for _ in range(2 if double else 1):
            for state in (True, False):
                self.cmd('input-send-event', events=[
                    {'type':'btn','data':{'button':button,'down':state}}])
                time.sleep(.08)

    def close(self):
        self.reader.close()
        self.socket.close()


# Physical QEMU keycodes, not Unicode clipboard. Spanish mapping from prior
# synthetic guest test; installed console uses US unless loadkeys configured.
US = {' ':'spc','/':'slash','-':'minus','_':'shift-minus','.':'dot',
      ':':'shift-semicolon',',':'comma',';':'semicolon','=':'equal',
      '+':'shift-equal','(':'shift-9',')':'shift-0','"':'shift-apostrophe',
      "'":'apostrophe','!':'shift-1','?':'shift-slash','<':'shift-comma',
      '>':'shift-dot','|':'shift-backslash','&':'shift-7','%':'shift-5',
      '*':'shift-8','$':'shift-4','@':'shift-2','#':'shift-3',
      '[':'bracket_left',']':'bracket_right','{':'shift-bracket_left',
      '}':'shift-bracket_right','\\':'backslash','~':'shift-grave'}
ES = dict(US, **{'/':'shift-7','-':'slash','_':'shift-slash',
                 ':':'shift-dot',';':'shift-comma','=':'shift-0',
                 '+':'bracket_right','(':'shift-8',')':'shift-9',
                 '"':'shift-2',"'":'minus','?':'shift-minus',
                 '<':'less','>':'shift-less','|':'alt_r-1','&':'shift-6',
                 '*':'shift-bracket_right'})


def keycodes(text, layout='es'):
    mapping = ES if layout == 'es' else US if layout == 'us' else None
    if mapping is None:
        raise ValueError('Unknown keyboard layout')
    for ch in text:
        if ch in mapping:
            yield mapping[ch]
        elif 'a' <= ch <= 'z' or '0' <= ch <= '9':
            yield ch
        elif 'A' <= ch <= 'Z':
            yield 'shift-' + ch.lower()
        else:
            raise ValueError(f'Unsupported synthetic input {ch!r}')


class GuestCommandError(RuntimeError):
    def __init__(self, code, output):
        self.returncode, self.output = code, output
        super().__init__(f'Guest command returned {code}: {output[-1800:]}')


class Lab:
    def __init__(self, iso, desktop, work, tools_iso, expected_sha=None, memory=4096,
                 existing=False, allow_local_lab=False, layout='es'):
        if desktop not in DESKTOPS:
            raise ValueError('Unknown edition')
        if not allow_local_lab and (os.environ.get('GITHUB_ACTIONS') != 'true'
                or os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted'):
            raise RuntimeError('Only a declared GitHub-hosted disposable runner may execute this harness')
        if not os.access('/dev/kvm', os.R_OK | os.W_OK):
            raise RuntimeError('KVM unavailable or inaccessible; no slow fallback')
        self.desktop = desktop
        self.iso = Path(iso).resolve(strict=True)
        self.tools_iso = Path(tools_iso).resolve(strict=True)
        if not self.iso.is_file() or not self.tools_iso.is_file():
            raise ValueError('ISO paths must be regular files')
        if self.iso.name != f'AyusOS-NixOS-RC3-TESTING-{desktop}.iso':
            raise ValueError('Unexpected ISO name')
        if self.iso == self.tools_iso:
            raise ValueError('Tools ISO must not be installation medium')
        self.iso_sha = digest(self.iso)
        if expected_sha and self.iso_sha != expected_sha.lower():
            raise ValueError('Wrong installation ISO SHA-256')
        self.tools_sha = digest(self.tools_iso)
        self.work = Path(work).absolute()
        if max(len(str(self.work / name).encode()) for name in ('qmp.sock','serial.sock')) > 100:
            raise ValueError('Work path too long for UNIX QMP socket')
        if self.work.is_symlink() or self.work.resolve() != self.work:
            raise ValueError('Workdir must be a non-symlink absolute path')
        self.work.mkdir(mode=0o700, parents=True, exist_ok=existing)
        self.evidence = self.work / 'evidence'
        self.evidence.mkdir(exist_ok=True)
        self.ident = self.work / 'lab.json'
        identity = dict(desktop=desktop, isoSha256=self.iso_sha, toolsSha256=self.tools_sha,
                        mainSerial=f'ayusos-rc3-{desktop}-main',
                        backupSerial=f'ayusos-rc3-{desktop}-bak', vmdisk='disposable')
        if existing:
            if json.loads(self.ident.read_text()) != identity:
                raise ValueError('Existing workdir belongs to another lab')
        else:
            self.ident.write_text(json.dumps(identity,indent=2)+'\n')
        self.main, self.backup = self.work / 'main.qcow2', self.work / 'other.qcow2'
        for path, size in ((self.main,'64G'),(self.backup,'4G')):
            if path.exists():
                if not existing or path.is_symlink() or not path.is_file():
                    raise ValueError('Refusing existing ambiguous VM disk')
            else:
                subprocess.run(['qemu-img','create','-f','qcow2',str(path),size],check=True)
            data = json.loads(subprocess.check_output(['qemu-img','info','--output=json',str(path)]))
            if data['format'] != 'qcow2' or 'backing-filename' in data:
                raise ValueError('Disk is not a standalone disposable qcow2')
        self.code, self.vars_template = self.find_ovmf()
        self.vars = self.work / 'OVMF_VARS.fd'
        if not self.vars.exists():
            shutil.copyfile(self.vars_template,self.vars)
        elif not existing or self.vars.is_symlink():
            raise ValueError('Unexpected existing OVMF variable file')
        self.memory = int(memory)
        self.layout = layout
        self.proc = None
        self.serial_socket=None
        self.serial_reader=None
        self.serial_ready=False
        self.qmp = None
        self.mode = None
        self.serial = None
        self.root_tty = False
        self.snap_no = 0
        self.boot_no = 0
        if not existing:
            (self.evidence/'secondary-before.sha256').write_text(self.disk_sha(self.backup)+'\n')
        print('RC3_LAB_IDENTITY',json.dumps(identity),flush=True)

    @staticmethod
    def find_ovmf():
        # Ubuntu 24.04 runner uses 4 MiB split OVMF firmware. Non-secure-boot
        # only; pair CODE/VARS exact same packaging.
        pairs = [
            ('/usr/share/OVMF/OVMF_CODE_4M.fd','/usr/share/OVMF/OVMF_VARS_4M.fd'),
            ('/usr/share/OVMF/OVMF_CODE.fd','/usr/share/OVMF/OVMF_VARS.fd'),
            ('/usr/share/edk2/x64/OVMF_CODE.4m.fd','/usr/share/edk2/x64/OVMF_VARS.4m.fd'),
        ]
        for c,v in pairs:
            if Path(c).is_file() and Path(v).is_file():
                return Path(c),Path(v)
        raise FileNotFoundError('Matching OVMF CODE/VARS firmware pair not found')

    def disk_sha(self,path):
        if self.proc is not None and self.proc.poll() is None:
            raise RuntimeError('Hash a logical guest disk only while VM stopped')
        if path not in (self.main,self.backup):
            raise ValueError('Disk outside declared lab')
        raw = self.work / f'logical-{uuid.uuid4().hex}.raw'
        try:
            subprocess.run(['qemu-img','convert','-f','qcow2','-O','raw','-S','4096',
                            str(path),str(raw)],check=True)
            return digest(raw)
        finally:
            raw.unlink(missing_ok=True)

    def verify_secondary(self, tag='after-install'):
        result=self.disk_sha(self.backup)
        (self.evidence/f'secondary-{tag}.sha256').write_text(result+'\n')
        before=(self.evidence/'secondary-before.sha256').read_text().strip()
        if result!=before:
            raise AssertionError('Calamares modified the unrelated backup disk')
        print('SECOND_DISK_BYTE_EXACT_PASS',result,flush=True)
        return result

    def _open_serial(self, path):
        # Only the private Unix socket owned by this disposable VM. QEMU is
        # paused while connecting, so the complete boot output is retained.
        self.serial_socket=socket.socket(socket.AF_UNIX)
        self.serial_socket.settimeout(.5)
        deadline=time.monotonic()+15
        while True:
            try: self.serial_socket.connect(str(path));break
            except (FileNotFoundError,ConnectionRefusedError):
                if time.monotonic()>deadline or self.proc.poll() is not None:raise
                time.sleep(.15)
        serial=self.serial_socket
        logfile=self.serial
        proc=self.proc
        def drain():
            with logfile.open('ab',buffering=0) as out:
                while True:
                    try:
                        data=serial.recv(65536)
                        if not data:break
                        out.write(data)
                    except socket.timeout:
                        if proc.poll() is not None:break
                    except OSError:
                        break
        self.serial_reader=threading.Thread(target=drain,daemon=True,name='rc3-private-serial')
        self.serial_reader.start()

    def _close_serial(self):
        self.serial_ready=False
        if self.serial_reader:
            self.serial_reader.join(timeout=2)
        if self.serial_socket:
            self.serial_socket.close()
        if self.serial_reader:
            self.serial_reader.join(timeout=2)
        self.serial_socket=None
        self.serial_reader=None

    def ensure_kvm(self):
        # The ephemeral runner reset its /dev/kvm access between actual guest
        # shutdown and the second start. Recheck the device, and if necessary
        # reapply only the already authorized ACL for this exact runner uid.
        if not stat.S_ISCHR(os.stat('/dev/kvm').st_mode):
            raise RuntimeError('KVM device is not a character device')
        try:
            fd=os.open('/dev/kvm',os.O_RDWR|os.O_CLOEXEC)
        except PermissionError:
            if os.environ.get('GITHUB_ACTIONS')!='true' or os.environ.get('RUNNER_ENVIRONMENT')!='github-hosted':
                raise RuntimeError('KVM denied outside dedicated hosted lab')
            subprocess.run(['sudo','setfacl','-m',f'u:{os.getuid()}:rw','/dev/kvm'],check=True)
            fd=os.open('/dev/kvm',os.O_RDWR|os.O_CLOEXEC)
        try:
            print('KVM_EXACT_DEVICE_OPEN_PASS',flush=True)
        finally:
            os.close(fd)

    def start(self, mode='live', online=True, recovery=False, resume_uuid=None):
        if mode not in ('live','installed') or (recovery or resume_uuid) and mode!='live':
            raise ValueError('Invalid VM boot mode')
        if self.proc is not None:
            raise RuntimeError('Previous VM process not cleaned up')
        if resume_uuid and not re.fullmatch(r'[a-fA-F0-9-]{36}',resume_uuid):
            raise ValueError('Invalid synthetic Btrfs UUID')
        self.ensure_kvm()
        self.mode = mode
        self.root_tty = False
        self.boot_no += 1
        sock=self.work/'qmp.sock'
        sock.unlink(missing_ok=True)
        serialsock=self.work/'serial.sock'
        serialsock.unlink(missing_ok=True)
        self.serial_ready=False
        self.serial=self.evidence/f'{self.boot_no:02d}-{mode}-serial.log'
        self.serial.touch()
        qlog=open(self.evidence/f'{self.boot_no:02d}-{mode}-qemu.log','wb')
        variables=self.vars
        if recovery or resume_uuid:
            variables=self.work/f'OVMF_VARS-recovery-{self.boot_no:02d}.fd'
            if variables.exists():raise ValueError('Refusing to overwrite recovery OVMF state')
            shutil.copyfile(self.vars_template,variables)
        cmd=['qemu-system-x86_64','-S','-enable-kvm','-machine','q35',
             '-cpu','host','-smp','2','-m',str(self.memory),
             '-drive',f'if=pflash,format=raw,unit=0,readonly=on,file={self.code}',
             '-drive',f'if=pflash,format=raw,unit=1,file={variables}',
             '-drive',f'file={self.main},format=qcow2,if=none,id=main',
             '-device',f'virtio-blk-pci,drive=main,serial=ayusos-rc3-{self.desktop}-main',
             '-drive',f'file={self.backup},format=qcow2,if=none,id=backup',
             '-device',f'virtio-blk-pci,drive=backup,serial=ayusos-rc3-{self.desktop}-bak',
             '-netdev','user,id=net0',
             '-device','virtio-net-pci,id=ethernet0,netdev=net0',
             '-device','virtio-vga','-device','qemu-xhci','-device','usb-tablet',
             '-display','none','-qmp',f'unix:{sock},server=on,wait=off',
             '-chardev',f'socket,id=serial0,path={serialsock},server=on,wait=off',
             '-serial','chardev:serial0']
        if mode=='live':
            if recovery or resume_uuid:
                cmd += ['-drive',f'file={self.iso},media=cdrom,format=raw,readonly=on,if=none,id=installiso',
                        '-device','ide-cd,drive=installiso,bus=ide.2,bootindex=1','-boot','strict=on,menu=on']
            else:
                cmd += ['-drive',f'file={self.iso},media=cdrom,format=raw,readonly=on,if=ide,index=2',
                        '-boot','order=d,menu=on']
        else:
            cmd += ['-boot','order=c,menu=on']
        cmd += ['-drive',f'file={self.tools_iso},media=cdrom,format=raw,readonly=on,if=ide,index=3']
        self.proc=subprocess.Popen(cmd,stdout=qlog,stderr=subprocess.STDOUT,start_new_session=True)
        qlog.close()
        try:
            time.sleep(.25)
            if self.proc.poll() is not None:
                raise RuntimeError('QEMU startup failed: '+(self.evidence/f'{self.boot_no:02d}-{mode}-qemu.log').read_text()[-800:])
            self.qmp=QMP(sock,timeout=90 if recovery else 30)
            self._open_serial(serialsock)
            self.set_network(online)
            self.qmp.cmd('cont')
            print(f'VM_BOOT mode={mode} online={online} recovery={recovery}',flush=True)
            if recovery or resume_uuid:
                flags=[]
                if recovery: flags.append('ayusos.recovery=1')
                if resume_uuid: flags.append('ayusos.resume='+resume_uuid)
                self.edit_grub(' '.join(flags))
        except BaseException:
            self.stop(force=True)
            raise
        return self

    def set_network(self, online):
        self.qmp.cmd('set_link',name='ethernet0',up=bool(online))
        print(f'GUEST_LINK_{"UP" if online else "DOWN"}',flush=True)

    def stop(self, force=False):
        if self.proc is None:
            return
        try:
            if self.proc.poll() is None and not force:
                try:
                    self.qmp.cmd('system_powerdown')
                    self.proc.wait(timeout=45)
                except (TimeoutError, subprocess.TimeoutExpired, EOFError, OSError):
                    raise RuntimeError('Guest did not shut down cleanly; explicitly call stop(force=True)')
            if self.proc.poll() is None and force:
                try:
                    self.qmp.cmd('quit')
                    self.proc.wait(timeout=10)
                except Exception:
                    self.proc.kill()
                    self.proc.wait(timeout=10)
        finally:
            if self.proc.poll() is not None:
                if self.qmp:
                    self.qmp.close()
                self._close_serial()
                self.qmp=None
                self.proc=None
                self.root_tty=False
                (self.work/'qmp.sock').unlink(missing_ok=True)
                (self.work/'serial.sock').unlink(missing_ok=True)

    def powercut(self):
        """Deliberate simulated power cut, only on VM after guest lab marker sync."""
        if self.proc is None or self.proc.poll() is not None:
            raise RuntimeError('VM not running')
        self.proc.kill()
        self.proc.wait(timeout=10)
        self.stop(force=True)
        print('DISPOSABLE_VM_POWER_CUT',flush=True)

    def key(self,key):
        self.qmp.key(key)

    def type_text(self,text,layout=None):
        for key in keycodes(text,layout or self.layout):
            self.key(key)

    def screen(self, tag=None):
        ppm=self.work/'screen.ppm'
        self.qmp.cmd('screendump',filename=str(ppm))
        with Image.open(ppm) as image:
            shot=image.convert('RGB')
        if tag:
            if not re.fullmatch('[a-zA-Z0-9_-]+',tag):
                raise ValueError('Invalid evidence tag')
            self.snap_no+=1
            shot.save(self.evidence/f'{self.snap_no:03d}-{tag}.png')
        return shot

    def ocr(self, image=None, psm=11):
        image=image if image is not None else self.screen()
        path=self.work/'ocr.png'
        image.save(path)
        # Sparse UI text, in English/Spanish. Avoid requiring both language
        # packs, but workflow provides them. Group text by OCR line.
        result=subprocess.run(['tesseract',str(path),'stdout','-l','spa+eng',
                               '--psm',str(psm),'tsv'],text=True,capture_output=True,check=True)
        words={}
        for d in csv.DictReader(io.StringIO(result.stdout),delimiter='\t'):
            if d.get('level')!='5' or not d.get('text','').strip():
                continue
            try:
                x,y,w,h=map(int,(d['left'],d['top'],d['width'],d['height']))
                ident=tuple(d[k] for k in ('block_num','par_num','line_num'))
                words.setdefault(ident,[]).append((d['text'],x,y,w,h))
            except (KeyError,ValueError):
                continue
        hits=[]
        for row in words.values():
            row.sort(key=lambda i:i[1])
            x=min(i[1] for i in row); y=min(i[2] for i in row)
            endx=max(i[1]+i[3] for i in row); endy=max(i[2]+i[4] for i in row)
            hits.append(Hit(' '.join(i[0] for i in row),x,y,endx-x,endy-y))
            hits.extend(Hit(t,xx,yy,ww,hh) for t,xx,yy,ww,hh in row)
        return hits

    def fulltext(self, tag=None):
        image=self.screen(tag)
        # OCR only evidence of words actually rendered, not process names.
        path=self.work/'ocr.png'; image.save(path)
        result=subprocess.run(['tesseract',str(path),'stdout','-l','spa+eng',
                               '--psm','11'],text=True,capture_output=True,check=True)
        if tag:
            (self.evidence/f'{self.snap_no:03d}-{tag}.txt').write_text(result.stdout)
        return result.stdout

    def find_text(self, pattern, image=None, region=None):
        image=image if image is not None else self.screen()
        hits=self.ocr(image)
        w,h=image.size
        matches=[]
        for v in hits:
            cx,cy=v.center
            if region:
                x1,y1,x2,y2=region
                if not (x1*w<=cx<=x2*w and y1*h<=cy<=y2*h):
                    continue
            if re.search(pattern,norm(v.text),re.I):
                matches.append(v)
        if not matches and region:
            # Small Qt buttons can be split by sparse OCR at native scale.
            # Re-read only the caller's allowed region at 3x, then translate
            # actual text hit coordinates back to the original screenshot.
            x1,y1,x2,y2=region
            left,top,right,bottom=map(int,(x1*w,y1*h,x2*w,y2*h))
            crop=image.crop((left,top,right,bottom))
            enlarged=crop.resize((crop.width*3,crop.height*3),Image.Resampling.LANCZOS)
            for hit in self.ocr(enlarged,psm=11):
                if re.search(pattern,norm(hit.text),re.I):
                    matches.append(Hit(hit.text,left+hit.x//3,top+hit.y//3,
                                       max(1,hit.w//3),max(1,hit.h//3)))
        # Prefer narrow exact words and lower button over sidebar text.
        return sorted(matches,key=lambda v:(v.w*v.h,-v.y))

    def wait_text(self, pattern, timeout=90, region=None, tag=None):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            if getattr(self,'keepalive',False) and time.monotonic()-getattr(self,'last_keepalive',0)>10:
                self.keepalive_alt=not getattr(self,'keepalive_alt',False)
                self.qmp.cmd('input-send-event',events=[{'type':'abs','data':{'axis':'x','value':300 if self.keepalive_alt else 600}},{'type':'abs','data':{'axis':'y','value':300}}])
                self.last_keepalive=time.monotonic()
            image=self.screen()
            candidates=self.find_text(pattern,image,region)
            if candidates:
                if tag:
                    self.fulltext(tag)
                return candidates[0]
            text=norm(self.fulltext())
            if not region and re.search(pattern,text,re.I):
                # Full multiline text proves state but is not a click target.
                if tag:
                    self.fulltext(tag)
                return Hit(text,0,0,0,0)
            time.sleep(2)
        text=self.fulltext(tag or 'timeout')
        raise TimeoutError(f'OCR state {pattern!r} timed out: {text[-1600:]}')

    def click(self,x,y,double=False):
        w,h=self.screen().size
        self.qmp.mouse(int(x),int(y),w,h,double=double)

    def click_text(self,pattern,timeout=60,region=None,tag=None,double=False):
        hit=self.wait_text(pattern,timeout,region,tag)
        if not hit.w:
            raise RuntimeError('Text observed but no click target')
        self.click(*hit.center,double=double)
        time.sleep(.35)
        return hit

    def edit_grub(self, flags):
        # Recovery-only config was derived from the exact tested ISO before
        # creating the synthetic read-only tools medium. No installed GRUB
        # editing, no copy of an earlier image's kernel and no writes to disk.
        if flags != 'ayusos.recovery=1':
            raise ValueError('Only exact recovery flag supported in this lab')
        # The original Live menu autostarts after five seconds. Pause the
        # verified disposable VM while OCR examines each actual frame, then
        # resume for one second of boot progress (no firmware guessing).
        for attempt in range(45):
            self.qmp.cmd('stop')
            try:
                image=self.screen()
                found=self.find_text(r'iniciar ayusos',image)
                if found:
                    self.snap_no+=1
                    image.save(self.evidence/f'{self.snap_no:03d}-exact-live-grub-menu.png')
            finally:self.qmp.cmd('cont')
            if found:
                self.key('c')
                break
            time.sleep(1)
        else:raise RuntimeError('Original optical Live menu not observed')
        self.wait_text(r'grub\s*>|grub>',timeout=20,tag='live-grub-command')
        # GRUB firmware may not expose the nonbootable auxiliary medium.
        # Read the exact precomputed commands FROM that verified ISO on the
        # host, then type only these literal kernel/initrd commands into the
        # actual Live GRUB. This does not depend on firmware seeing tools CD.
        config=self.work/f'grub-recovery-exact-{self.boot_no:02d}.cfg'
        if config.exists():raise ValueError('Refusing to overwrite derived config')
        subprocess.run(['xorriso','-osirrox','on','-indev',str(self.tools_iso),'-extract','/rc3-recovery.cfg',str(config)],
                       check=True,capture_output=True,text=True)
        content=config.read_text()
        lines=content.splitlines()
        kernel=[x.strip()[3:-6].strip() for x in lines if x.strip().startswith('if linux ') and x.strip().endswith('; then')]
        initrd=[x.strip()[3:-6].strip() for x in lines if x.strip().startswith('if initrd ') and x.strip().endswith('; then')]
        if len(kernel)!=1 or len(initrd)!=1 or not kernel[0].endswith(' ayusos.recovery=1'):
            raise ValueError('Invalid exact optical kernel/initrd commands')
        # Do not type arbitrary commands or control operators. The generated
        # file must still describe the pinned actual Live init, not host/root.
        if not re.fullmatch(r'linux /boot/[a-zA-Z0-9._+/-]+ init=/nix/store/[0-9a-df-np-sv-z]{32}-nixos-system-ayusos-live-26\.11\.20261228\.c0e0185/init nohibernate root=fstab splash loglevel=4 lsm=landlock,yama,bpf ayusos\.recovery=1',kernel[0]):
            raise ValueError('Unexpected recovery kernel literal')
        if not re.fullmatch(r'initrd /boot/[a-zA-Z0-9._+/-]+',initrd[0]):
            raise ValueError('Unexpected recovery initrd literal')
        # Search the unique marker on the ACTUAL original Live ISO. Actual
        # runtime Live marker and kernel flag are additionally required by
        # independent guest serial guards before opening any synthetic disk.
        for command,tag in [('search --file --set=root /EFI/nixos-installer-image','grub-live-root'),(kernel[0],'grub-live-linux'),(initrd[0],'grub-live-initrd')]:
            for code in keycodes(command,'us'):
                self.qmp.key(code,hold=65);time.sleep(.06)
            self.key('ret');time.sleep(2)
            seen=norm(self.fulltext(tag))
            if 'error:' in seen or not re.search(r'grub\s*>|grub>',seen):
                raise RuntimeError('Actual GRUB command failed: '+tag+' '+seen[-700:])
        self.type_text('boot',layout='us');self.key('ret');time.sleep(2)

    def wait_serial(self, marker, timeout=180, start=0):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            raw=self.serial.read_bytes()[start:]
            if isinstance(marker,bytes):
                if marker in raw:return raw.decode(errors='replace')
            elif re.search(marker,raw.decode(errors='replace')):
                return raw.decode(errors='replace')
            if self.proc.poll() is not None:
                raise RuntimeError('VM exited while awaiting serial evidence')
            time.sleep(.5)
        raise TimeoutError(f'No expected guest serial marker {marker!r}')

    def enter_root_tty(self, installed=True, timeout=120):
        if self.serial_ready:return
        # Never type sudo into an unverified graphical desktop or early boot
        # splash. Live recovery boots slowly from encrypted-system media.
        t=''
        for attempt in range(6):
            self.key('ctrl-alt-f3')
            time.sleep(3)
            t=norm(self.fulltext('tty-before-login'))
            if 'tty3' in t and re.search(r'login|nixos@ayusos|root@|rc3test@',t):break
        else:raise RuntimeError('No verified tty3 login or shell; refuse typing commands')
        if re.search(r'login|inicio de sesion',t) and not re.search(r'automatic login|inicio de sesion automatico|nixos@ayusos-live',t):
            self.type_text(USER if installed else 'nixos',layout='us');self.key('ret')
            time.sleep(1)
            if installed:
                self.type_text(PASSWORD,layout='us');self.key('ret');time.sleep(2)
        # The installed manual profile has a Spanish console; the US
        # physical '-' made "sudo -i" become "sudo 'i" in real evidence.
        # Use alphanumeric sudo bash, wait for the real password prompt
        # or root shell, then set US layout only on this disposable VT.
        prompt_re=r'root@|bash-[0-9.]+\s*#'
        text=norm(self.fulltext())
        if not re.search(prompt_re,text):
            self.type_text('sudo bash',layout='us');self.key('ret')
            self.wait_text(r'contrasena para|password for|root@|bash-[0-9.]+\s*#',
                           timeout=45,tag='tty-sudo-prompt')
            prompt=norm(self.fulltext())
            if not re.search(prompt_re,prompt):
                if not re.search(r'contrasena para|password for',prompt):
                    raise RuntimeError('No verified sudo password prompt')
                for code in keycodes(PASSWORD,'us'):
                    self.qmp.key(code,hold=65);time.sleep(.17)
                self.key('ret')
            time.sleep(2)
        self.type_text('id',layout='us');self.key('ret')
        self.wait_text(r'(?:uid|wid|gid)\s*=\s*0\s*\(root\)',timeout=45,tag='tty-root-id')
        self.type_text('loadkeys us',layout='us');self.key('ret')
        time.sleep(1)
        self.root_tty=True
        try:
            # Three short fixed shell commands, never arbitrary external
            # input. The read-only tools medium has the unique RC3LAB label.
            # The serial-control helper repeats UID/virt/serial/RO guards.
            serial_start=self.serial.stat().st_size
            for command in ('mkdir -p /mnt/guest','mount -o ro -L RC3LAB /mnt/guest',
                            'sh /mnt/guest/serial-control.sh '+self.desktop):
                for code in keycodes(command,'us'):
                    self.qmp.key(code,hold=65);time.sleep(.12)
                self.key('ret');time.sleep(.6)
            self.wait_serial(r'(?m)^RC3SERIAL_READY '+self.desktop+r' uid=0\r?$',timeout,serial_start)
            self.serial_ready=True
            self.run_guest('root-proof',timeout=30,marker='ROOT_IN_DISPOSABLE_GUEST')
            self.run_guest('tools-proof',timeout=30,marker='RC3LAB_TOOLS_RO_PASS')
        except BaseException:
            self.root_tty=False
            self.serial_ready=False
            raise

    def run_guest(self, opcode, phase=None, timeout=180, marker=None, check=True):
        """One deterministic allowlisted operation via private serial socket.

        No arbitrary host-supplied shell command or external input crosses
        this channel. The guest independently verifies the same allowlist.
        """
        operations={'root-proof','tools-proof','boot-id','gui-vt','bazaar-wait',
                    'unlock-primary','validate','manual-install','apps','security',
                    'cut','shutdown'}
        if opcode not in operations:
            raise ValueError('Unknown lab opcode')
        if opcode in {'apps','security','cut'}:
            if not isinstance(phase,str) or not re.fullmatch(r'[a-z0-9-]{1,48}',phase):
                raise ValueError('Invalid synthetic phase')
        elif phase is not None:
            raise ValueError('Unexpected phase')
        if not self.serial_ready:
            self.enter_root_tty(installed=self.mode=='installed')
        if self.serial_socket is None:
            raise RuntimeError('Private guest serial socket unavailable')
        token=uuid.uuid4().hex
        start=self.serial.stat().st_size
        wire='RC3REQ '+token+' '+opcode+(' '+phase if phase else '')+'\n'
        self.serial_socket.sendall(wire.encode('ascii'))
        out=self.wait_serial(r'(?m)^RC3END '+token+r' \d+\r?$',timeout,start)
        match=re.search(r'(?m)^RC3END '+token+r' (\d+)\r?$',out)
        began=re.search(r'(?m)^RC3BEGIN '+token+r'\r?$',out[:match.start()])
        if not began:
            raise RuntimeError('No matching exact serial command begin marker')
        code=int(match.group(1))
        self.last_guest_rc=code
        output=out[began.end():match.start()].replace('\r','').lstrip('\n')
        self.last_guest_output=output
        print(output,flush=True)
        if check and (code!=0 or marker and marker not in output):
            raise GuestCommandError(code,output)
        return output

    def gui(self):
        if not self.root_tty:
            return
        result=self.run_guest('gui-vt',timeout=30)
        vt=re.search(r'RC3GUIVT=(\d+)',result)
        if not vt or not 1<=int(vt.group(1))<=12:
            raise RuntimeError('No actual graphical session observed')
        self.key('ctrl-alt-f'+vt.group(1))
        time.sleep(2)
        self.root_tty=False
        self.fulltext('gui-return')

    def launch_gui(self, command):
        self.gui()
        self.key('alt-f2');time.sleep(1)
        self.type_text(command,layout=self.layout)
        self.key('ret');time.sleep(2)

    def close_gui_window(self):
        self.key('alt-f4');time.sleep(1)

    def shutdown_guest(self, timeout=90):
        # QEMU ACPI clean shutdown does not require OCR or user input. This
        # only addresses the verified disposable process and never a host.
        if self.proc is None or self.proc.poll() is not None:
            raise RuntimeError('No verified running lab guest to shut down')
        self.qmp.cmd('system_powerdown')
        try:
            self.proc.wait(timeout=min(timeout,60))
        except subprocess.TimeoutExpired:
            self.run_guest('shutdown',timeout=45)
            self.proc.wait(timeout=timeout)
        if self.proc.returncode!=0:
            raise RuntimeError('Guest did not exit cleanly; no shutdown proof')
        print('DISPOSABLE_GUEST_CLEAN_SHUTDOWN_PASS',flush=True)
        self.stop(force=True)


class Calamares:
    """OCR-driven UI automation; stop at any unrecognized/unsafe screen.

    Optional normalized field anchors permit adjusting a UI layout after a failed
    evidence capture. Destructive disk/summary checks are never overridable.
    """
    def __init__(self,lab,anchors=None):
        self.lab=lab
        self.anchors=anchors or {}

    def screenshot(self, tag):
        return norm(self.lab.fulltext(tag))

    def next(self, tag):
        self.lab.click_text(r'^(siguiente|next)(\s*[>»])?$',timeout=45,
                            region=(.38,.55,1,1),tag=tag)

    def anchor(self,name):
        pair=self.anchors.get(name)
        if pair:
            if len(pair)!=2 or not all(0<=v<=1 for v in pair):
                raise ValueError(f'Bad normalized anchor: {name}')
            w,h=self.lab.screen().size
            return int(w*pair[0]),int(h*pair[1])
        return None

    def text_entry(self,name,label,value,verify=None):
        """Locate label and try normal Qt field placement; verify visible input."""
        lab=self.lab
        anchor=self.anchor(name)
        img=lab.screen()
        if anchor:
            candidates=[anchor]
        else:
            labels=lab.find_text(label,img,region=(.2,.1,.98,.85))
            if not labels:
                raise RuntimeError(f'No input label for {name}; see evidence for anchor')
            hit=max(labels,key=lambda x:x.w)
            # Calamares uses label above/beside text box depending on theme.
            candidates=[(min(img.width-30,hit.x+max(80,hit.w//2)),min(img.height-70,hit.y+hit.h+18)),
                        (min(img.width-30,hit.x+hit.w+100),hit.center[1])]
        for (x,y) in candidates:
            lab.click(x,y)
            lab.key('ctrl-a')
            lab.type_text(value)
            time.sleep(.5)
            if verify is None or re.search(verify,norm(lab.fulltext())):
                return
        raise RuntimeError(f'Input {name} not verified, no further click')

    def install(self):
        lab=self.lab
        # Desktop boots from exact read-only ISO. The official live launcher
        # may already be visible or installer may autostart; use actual app.
        lab.wait_text(r'instalar|install|bienvenid[ao]|welcome',timeout=200)
        time.sleep(8)
        text=norm(lab.fulltext('live-desktop'))
        if not re.search(r'bienvenid[ao]|welcome',text):
            launch=lab.find_text(r'instalar (ayusos|nixos)|install (ayusos|nixos)',region=(0,0,1,.92))
            if launch:
                lab.click(*launch[0].center,double=True)
            else:
                lab.launch_gui('sudo -E calamares')
        lab.wait_text(r'bienvenid[ao]|welcome',timeout=120,tag='calamares-welcome')
        # Maximize active installer only after observing welcome page.
        lab.key('alt-f10');time.sleep(1)
        self.next('welcome-to-locale')
        lab.wait_text(r'huso horario|zona horaria|time zone',tag='locale',timeout=45)
        self.next('locale-to-keyboard')
        lab.wait_text(r'tipo de teclad|keyboard model|keyboard layout|modelo del teclado',tag='keyboard',timeout=45)
        # Online lab geolocation selected English (US) on the actual V4
        # installer. Deliberately test the shown keyboard instead of assuming
        # Spanish punctuation after installation; alphanumeric passwords work
        # identically. The locale is Spanish in the observed location page.
        keyboard=self.screenshot('keyboard-selected')
        if re.search(r'english \(us\)',keyboard):
            lab.layout='us'
        self.next('keyboard-to-users')
        lab.wait_text(r'como te llamas|who are you',tag='users-page',timeout=45,
                      region=(.125,.025,.98,.85))
        # Actual RC3 Calamares users page: full name, username, two
        # passwords and the administrator-password checkbox. There is NO
        # hostname input. Click the exact placeholder in the visible field.
        label=lab.wait_text(r'como te llamas|who are you',region=(.125,.025,.85,.35))
        if not label.w: raise RuntimeError('No verified synthetic name label')
        lab.click(label.center[0],label.y+label.h+17)
        lab.key('ctrl-a');lab.type_text('RC3 Test')
        lab.key('tab');time.sleep(.4);lab.key('ctrl-a');lab.type_text(USER)
        password_label=lab.wait_text(r'elige una contrasena para proteger tu cuenta|choose a password to protect your account',timeout=30,region=(.125,.04,.98,.7))
        if not password_label.w: raise RuntimeError('No verified account password controls')
        # Both horizontally adjacent 200px fields sit immediately below this
        # exact label, as observed in the real 1280x800 Calamares screenshot.
        # Enter slowly and explicitly clear both, with one bounded retry if
        # a loaded guest drops QMP key events. Never bypass Qt validation.
        def fill_passwords():
            for offset in (50,255):
                lab.click(password_label.x+offset,password_label.y+password_label.h+17)
                time.sleep(.5);lab.key('ctrl-a');time.sleep(.2);lab.key('backspace')
                for code in keycodes(PASSWORD,lab.layout):
                    lab.qmp.key(code,hold=65);time.sleep(.17)
                time.sleep(.5)
        fill_passwords()
        lab.click_text(r'utilizar la misma contrase.a para la cuenta de administrador|use the same password for the administrator',region=(.125,.04,.98,.80))
        user_page=self.screenshot('users-populated')
        if re.search(r'no coinciden|do not match|demasiado corta|too short',user_page):
            fill_passwords()
            user_page=self.screenshot('users-populated-retry')
        if not lab.find_text(r'^rc3\s+test$',region=(.125,.025,.85,.35)) or not lab.find_text(r'^rc3test$',region=(.125,.04,.85,.44)):
            raise RuntimeError('Synthetic full name and username not visibly established')
        if re.search(r'contrasena es demasiado corta|no coinciden|password is too short|passwords do not match|nombres de usuario empiezan',user_page):
            raise RuntimeError('Synthetic account validation did not pass')
        self.next('users-to-edition')
        edition_text=r'kde plasma' if lab.desktop=='kde' else r'xfce'
        # The edition list has both the sidebar and card text; only card area.
        lab.wait_text(r'kde plasma|xfce',tag='edition-page',timeout=45)
        a=self.anchor('edition')
        if a: lab.click(*a)
        else:
            # The actual list is on the left of the preview, not a card.
            # Xfce maximized list starts x177/y33; KDE centered x327/y117.
            lab.click_text(edition_text,region=(.135,.025,.40,.25))
        lab.wait_text(r'dolphin' if lab.desktop=='kde' else r'thunar',
                      tag='edition-selected',timeout=30)
        self.next('edition-to-partition')
        lab.wait_text(r'particiones|partition|borrar (el )?disco|erase disk',tag='partition-page',timeout=60)
        # First disk (64 GiB) only; backup disk never selected. Unique vda
        # or size, not "QEMU HDD" ambiguous label.
        page=self.screenshot('partition-device')
        if not re.search(r'/dev/vda\b|\bvda\b|64[.,]?0*\s*(gib|gb)',page):
            # Select exact device through visible combo only if needed.
            lab.click_text(r'dispositivo de almacenamiento|storage device|/dev/vdb',region=(.15,.04,.99,.45))
            lab.click_text(r'/dev/vda\b|\bvda\b|64[.,]?0*\s*(gib|gb)',region=(.15,.02,.99,.65))
        page=self.screenshot('partition-vda')
        if not re.search(r'/dev/vda\b|\bvda\b|64[.,]?0*\s*(gib|gb)',page):
            raise RuntimeError('Cannot identify the 64 GiB vda target')
        if re.search(r'/dev/vdb\b',page) and not re.search(r'/dev/vda\b',page):
            raise RuntimeError('Backup disk selected; refusing erase')
        erase=lab.wait_text(r'borrar (el )?disco|erase disk',region=(.125,.04,.95,.8))
        if not erase.w: raise RuntimeError('No verified erase-radio label')
        # Actual KDE screenshot shows the radio 80 pixels left of its label.
        # This only chooses a mode on the already identified disposable vda;
        # the summary check and separate final confirmation still must pass.
        img=lab.screen()
        if img.size==(1280,800):
            lab.click(334,179) if lab.desktop=='kde' else lab.click(183,86)
        else:
            raise RuntimeError('Unexpected partition screen geometry; refusing unverified radio click')
        page=self.screenshot('partition-erase')
        if 'btrfs' not in page:
            # Actual selected-radio screenshot has Btrfs in tiny gray text
            # beneath the root partition legend. Read narrow strips at 4x
            # with contrast correction, then require the independent full
            # summary to name Btrfs before any install action.
            img=lab.screen('partition-filesystem-legend')
            w,h=img.size
            found=False
            for top in (.80,.84,.86,.88,.90):
                crop=img.crop((int(.125*w),int(top*h),int(.85*w),int((top+.045)*h)))
                crop=ImageOps.autocontrast(crop.convert('L').resize((crop.width*4,crop.height*4),Image.Resampling.LANCZOS),cutoff=1)
                if any('btrfs' in norm(hit.text) for hit in lab.ocr(crop,psm=6)):
                    found=True;break
            if not found:
                print('Low-contrast filesystem legend not OCR-readable; final summary must explicitly confirm Btrfs before installation',flush=True)
        cipher=lab.wait_text(r'cifrar (el )?sistema|encrypt (the )?system|cifrar disco|encrypt disk',
                             timeout=30,region=(.125,.10,.98,.93))
        if not cipher.w: raise RuntimeError('No verified encryption checkbox label')
        lab.click(cipher.x-12,cipher.center[1])
        time.sleep(1)
        img=lab.screen('encryption-fields')
        # Real KDE screenshot: checkbox checked, gray placeholder labels
        # on adjacent fields. OCR their narrow row in 4x contrast, with
        # translated coordinates, before entering any synthetic credential.
        left=max(0,cipher.x+cipher.w+4)
        top=max(0,cipher.center[1]-18)
        right=img.width-50;bottom=min(img.height,cipher.center[1]+18)
        crop=img.crop((left,top,right,bottom)).convert('L')
        crop=ImageOps.autocontrast(crop.resize((crop.width*4,crop.height*4),Image.Resampling.LANCZOS),cutoff=1)
        hits=lab.ocr(crop,psm=6)
        line=' '.join(norm(hit.text) for hit in hits)
        if not re.search(r'(contrasena|passphrase|password).*cifrado|encryption.*(password|passphrase)',line):
            raise RuntimeError('Encryption field labels not verified in actual contrast OCR')
        first=[h for h in hits if re.fullmatch(r'contrasena|passphrase|password',norm(h.text))]
        second=[h for h in hits if re.fullmatch(r'confirmar|confirm',norm(h.text))]
        if not first or not second: raise RuntimeError('Both encryption field positions not verified')
        positions=[(left+min(first,key=lambda x:x.x).center[0]//4,cipher.center[1]),
                   (left+min(second,key=lambda x:x.x).center[0]//4,cipher.center[1])]
        for x,y in positions:
            lab.click(x,y);time.sleep(.4);lab.key('ctrl-a');time.sleep(.2)
            for code in keycodes(DISK_PASSWORD,lab.layout):
                lab.qmp.key(code,hold=65);time.sleep(.17)
            time.sleep(.5)
        encrypted=self.screenshot('partition-encrypted')
        if re.search(r'no coinciden|do not match|passwords do not match|demasiado corta|too short',encrypted):
            raise RuntimeError('Encryption confirmation rejected')
        self.next('partition-to-summary')
        # The last confirmation is always OCR-gated: exact disposable target,
        # explicit Btrfs and encryption, no backup-device references.
        lab.wait_text(r'resumen|summary',tag='summary',timeout=45)
        summary=self.screenshot('summary-audit')
        # OCR may spell disk as /dev/vda2, so permit partition digits.
        if not re.search(r'\bvda(?:1|2)?\b',summary):
            raise RuntimeError('Summary lacks explicit vda; refusing install')
        if re.search(r'\bvdb\d*\b',summary):
            raise RuntimeError('Summary mentions backup disk; refusing install')
        # Exact public RC2 screenshot confirms this Calamares summary does
        # not repeat the encryption checkbox or edition card. Those controls
        # were explicitly selected and captured on preceding pages; actual
        # LUKS2 and desktop are independently required after boot.
        if 'btrfs' not in summary:
            raise RuntimeError('Summary lacks Btrfs; refusing install')
        lab.click_text(r'^(instalar|install)$',region=(.35,.55,1,1))
        time.sleep(1)
        img=lab.screen('install-confirmation')
        if img.size!=(1280,800):
            raise RuntimeError('Unexpected final modal geometry; no install confirmation')
        # Actual verified modal from exact KDE ISO: separate dialog title
        # and irreversible warning, plus two tiny buttons. Sparse whole
        # screen OCR misses these, but the exact crops at 4x read both.
        title_box=(379,303,881,403) if lab.desktop=='kde' else (379,267,881,367)
        title=img.crop(title_box).convert('L')
        title=ImageOps.autocontrast(title.resize((title.width*4,title.height*4),Image.Resampling.LANCZOS),cutoff=1)
        words=' '.join(norm(hit.text) for hit in lab.ocr(title,psm=6))
        if not re.search(r'instalador ayusos esta a punto de hacer cambios en el disco|installer is about to make changes',words) or not re.search(r'no se podran deshacer|cannot be undone',words):
            raise RuntimeError('Final confirmation/warning not recognized; no install')
        button_box=(661,402,872,436) if lab.desktop=='kde' else (653,367,872,400)
        buttons=img.crop(button_box).convert('L')
        buttons=ImageOps.autocontrast(buttons.resize((buttons.width*4,buttons.height*4),Image.Resampling.LANCZOS),cutoff=1)
        words=' '.join(norm(hit.text) for hit in lab.ocr(buttons,psm=6))
        if not re.search(r'instalar ahora|install now',words) or not re.search(r'regresar|go back',words):
            raise RuntimeError('Final distinct Install now and Back not recognized; no install')
        lab.click(721,419) if lab.desktop=='kde' else lab.click(716,383)
        print('CALAMARES_CONFIRMED_VDA_LUKS_BTRFS',flush=True)

    def wait_finished(self,timeout=4200):
        end=time.monotonic()+timeout
        last_save=0
        last_activity=0
        alternate=False
        while time.monotonic()<end:
            # KDE Live can lock and turn off its output after five minutes.
            # A real pointer motion (NO button/click) keeps the observational
            # lab active without changing any desktop settings or product.
            if time.monotonic()-last_activity>=20:
                alternate=not alternate
                self.lab.qmp.cmd('input-send-event',events=[
                    {'type':'abs','data':{'axis':'x','value':300 if alternate else 600}},
                    {'type':'abs','data':{'axis':'y','value':300}}])
                last_activity=time.monotonic()
            text=norm(self.lab.fulltext())
            if re.search(r'la instalacion ha fallado|installation failed|no se pudo instalar|error durante la instalacion',text):
                self.screenshot('install-error')
                raise RuntimeError('Calamares failure: '+text[-1800:])
            if re.search(r'hemos terminado|ahora ayusos.*esta instalado|todo listo|all done|instalacion (completa|finalizada|terminada)|installation complete',text):
                self.screenshot('install-finished')
                return
            if time.monotonic()-last_save>90:
                self.screenshot('install-progress')
                last_save=time.monotonic()
            time.sleep(10)
        self.screenshot('install-timeout')
        raise TimeoutError('Calamares did not finish in bound')

    def unlock_and_login(self):
        lab=self.lab
        # Initrd often US layout independently of the Spanish GUI. The
        # previous lab intentionally used --us for unlock.
        lab.wait_text(r'please enter passphrase|enter passphrase|introduzca.*contrasena|frase de paso|unlock disk|desbloquear disco',timeout=150,tag='luks-prompt')
        lab.type_text(DISK_PASSWORD,layout='us');lab.key('ret')
        time.sleep(12)
        screen=norm(lab.fulltext())
        if re.search(r'wrong passphrase|no key available|incorrect|try again',screen):
            # At most one deliberate retry for keymap difference, only on VM.
            lab.type_text(DISK_PASSWORD,layout='es');lab.key('ret')
        lab.wait_text(r'rc3test|rc3 test|password|contrasena|iniciar sesion|login',
                      timeout=180,tag='installed-login')
        # Login screen with the synthetic user chosen by Calamares. Do not
        # use auto-login or edit config. QMP records no password screenshots.
        screen=norm(lab.fulltext())
        if not re.search(r'rc3test|rc3 test',screen):
            anchor=self.anchor('login_user')
            if anchor:
                lab.click(*anchor)
            else:
                # Name field is typically first focused item on display mgr.
                lab.type_text(USER)
                lab.key('tab')
        else:
            hits=lab.find_text(r'contrasena|password',region=(.1,.1,.95,.9))
            if hits:
                lab.click(*hits[0].center)
            elif self.anchor('login_password'):
                lab.click(*self.anchor('login_password'))
        lab.type_text(PASSWORD)
        lab.key('ret')
        time.sleep(12)
        self.screenshot('installed-desktop')
        # An actual GUI process/loginctl audit via root guest TTY below is
        # required; this screenshot by itself is not a successful login gate.


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--iso',required=True)
    parser.add_argument('--sha256',required=True)
    parser.add_argument('--tools-iso',required=True)
    parser.add_argument('--desktop',choices=DESKTOPS,required=True)
    parser.add_argument('--work',required=True)
    parser.add_argument('--memory',type=int,default=4096)
    parser.add_argument('--layout-json')
    parser.add_argument('--layout',choices=('us','es'),default='es')
    parser.add_argument('--allow-local-lab',action='store_true')
    args=parser.parse_args()
    anchors=json.loads(Path(args.layout_json).read_text()) if args.layout_json else {}
    lab=Lab(args.iso,args.desktop,args.work,args.tools_iso,args.sha256,
            args.memory,allow_local_lab=args.allow_local_lab,layout=args.layout)
    ui=Calamares(lab,anchors)
    try:
        lab.start('live',online=True)
        ui.install()
        ui.wait_finished()
        lab.shutdown_guest()
        lab.verify_secondary()
        lab.start('installed',online=False)
        ui.unlock_and_login()
        lab.enter_root_tty(installed=True)
        lab.run_guest('validate',timeout=300,
                      marker='RC3_INSTALLED_OFFLINE_CORE_PASS')
        print('RC3_INSTALL_AND_OFFLINE_CORE_PASS',lab.iso_sha,flush=True)
        lab.shutdown_guest()
    except BaseException:
        if lab.qmp:
            try:lab.fulltext('failure-last-screen')
            except Exception:pass
        raise
    finally:
        if lab.proc:lab.stop(force=True)


if __name__=='__main__':
    main()
