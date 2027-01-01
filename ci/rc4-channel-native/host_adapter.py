"""Private host adapter for one installed RC4 LAB disk, not a released tool."""
import json
import os
from pathlib import Path
import socket
import subprocess
import uuid

def installed_adapter(qa):
    """Reuse the reviewed QMP/serial QA protocol without its ISO/login path."""
    class InstalledLab(qa.Lab):
        def __init__(self, base_image, image_sha, work, tools_iso, tools_sha, memory=4096):
            if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
                raise RuntimeError("Only ephemeral hosted runner")
            qa.check_kvm_access()
            self.desktop="xfce";self.memory=int(memory);self.layout="es"
            self.base=Path(base_image).resolve(strict=True)
            self.tools_iso=Path(tools_iso).resolve(strict=True)
            self.work=Path(work).absolute()
            parent=Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
            if self.work.is_symlink() or self.work.resolve()!=self.work or parent not in self.work.parents:
                raise RuntimeError("Unsafe disposable work path")
            if len(str(self.work/"control.sock").encode())>100 or self.work.exists():
                raise RuntimeError("Ambiguous disposable VM work path")
            if not self.base.is_file() or not self.tools_iso.is_file():
                raise RuntimeError("Missing fixture")
            if qa.digest(self.base)!=image_sha or qa.digest(self.tools_iso)!=tools_sha:
                raise RuntimeError("Fixture hashes diverged")
            info=json.loads(subprocess.check_output(["qemu-img","info","--output=json",str(self.base)]))
            if info.get("format")!="qcow2" or info.get("backing-filename"):
                raise RuntimeError("Base image is not standalone qcow2")
            self.work.mkdir(mode=0o700);self.evidence=self.work/"evidence";self.evidence.mkdir()
            self.main=self.work/"main.qcow2";self.backup=self.work/"other.qcow2"
            subprocess.run(["qemu-img","create","-f","qcow2","-F","qcow2","-b",str(self.base),str(self.main)],check=True)
            subprocess.run(["qemu-img","create","-f","qcow2",str(self.backup),"4G"],check=True)
            self.proc=None;self.qmp=None;self.serial=None;self.control=None;self.root_tty=False
            self.mode=None;self.boot_no=0;self.snap_no=0
            (self.evidence/"secondary-before.sha256").write_text(self.disk_sha(self.backup)+"\n")
            (self.evidence/"base-image.sha256").write_text(image_sha+"\n")

        def start(self, mode="installed", online=True, recovery=False, resume_uuid=None):
            if mode!="installed" or recovery or resume_uuid or self.proc is not None:
                raise RuntimeError("Only normal installed fixture boot")
            qa.check_kvm_access()
            self.mode=mode;self.root_tty=False;self.boot_no+=1
            qmp=self.work/"qmp.sock";control=self.work/"control.sock"
            if qmp.exists() or control.exists():
                raise RuntimeError("Unexpected stale VM socket")
            self.serial=self.evidence/f"{self.boot_no:02d}-installed-serial.log"
            self.serial.touch()
            qlog=self.evidence/f"{self.boot_no:02d}-installed-qemu.log"
            # BIOS GRUB from real persisted qcow2. No -kernel/-initrd/ISO.
            cmd=["qemu-system-x86_64","-S","-enable-kvm","-machine","q35","-cpu","host",
                 "-smp","2","-m",str(self.memory),
                 "-drive",f"file={self.main},format=qcow2,if=none,id=main",
                 "-device","virtio-blk-pci,drive=main,serial=ayusos-rc3-xfce-main",
                 "-drive",f"file={self.backup},format=qcow2,if=none,id=backup",
                 "-device","virtio-blk-pci,drive=backup,serial=ayusos-rc3-xfce-bak",
                 "-netdev","user,id=net0","-device","virtio-net-pci,id=ethernet0,netdev=net0",
                 "-device","virtio-vga","-device","qemu-xhci","-device","usb-tablet",
                 "-display","none","-qmp",f"unix:{qmp},server=on,wait=off",
                 "-serial",f"file:{self.serial}","-chardev",f"socket,id=control,path={control},server=on,wait=off",
                 "-device","isa-serial,chardev=control,index=1",
                 "-drive",f"file={self.tools_iso},media=cdrom,format=raw,readonly=on,if=ide,index=3",
                 "-boot","order=c,menu=on"]
            with qlog.open("wb") as stream:
                self.proc=subprocess.Popen(cmd,stdout=stream,stderr=subprocess.STDOUT,start_new_session=True)
            try:
                self.qmp=qa.QMP(qmp)
                self.set_network(online)
                # Connect before allowing guest boot, avoiding serial loss or
                # carrier-dependent open. No password typing/TTY OCR.
                sock=socket.socket(socket.AF_UNIX)
                sock.settimeout(15);sock.connect(str(control));self.control=sock
                self.qmp.cmd("cont")
                self.wait_serial(b"RC4_AGENT_READY",timeout=240)
                self.root_tty=True
                nonce=uuid.uuid4().hex
                guard='test "$(id -u)" = 0 && case "$(systemd-detect-virt)" in kvm|qemu) true;; *) false;; esac && '
                guard+='test "$(cat /sys/class/block/vda/serial 2>/dev/null || cat /sys/class/block/vda/device/serial)" = ayusos-rc3-xfce-main && '
                guard+='test "$(cat /sys/class/block/vdb/serial 2>/dev/null || cat /sys/class/block/vdb/device/serial)" = ayusos-rc3-xfce-bak && '
                guard+='findmnt -no OPTIONS /mnt/guest | grep -qw ro && echo LAB_AUTH_'+nonce
                self.run_guest(guard,timeout=30,marker="LAB_AUTH_"+nonce,mount_tools=False)
                print("INSTALLED_FIXTURE_ROOT_SERIAL_NONCE_PASS",self.boot_no,flush=True)
            except BaseException:
                # Match original QA cleanup, never touch host/user PC.
                self.stop(force=True);raise
            return self

        def enter_root_tty(self, installed=True, timeout=120):
            if self.control is None:
                raise RuntimeError("No authenticated lab control; no blind login")
            self.root_tty=True
            return

        def gui(self):
            # The serial service never switches VTs. Current visible session
            # is Xfce/SDDM; prove session exists through actual loginctl first.
            if self.control is None:raise RuntimeError("No authenticated lab control")
            self.run_guest("for i in $(seq 1 60); do loginctl --no-legend list-sessions | grep -F rc4lab && exit 0; sleep 2; done; exit 1",timeout=130,mount_tools=False)
            self.root_tty=False
    return InstalledLab
