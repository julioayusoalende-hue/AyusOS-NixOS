"""Private hosted disposable-VM bootstrap; prompt driven, no new boot flags."""
import os,re,socket,time,uuid,unicodedata

def state(text,user):
    lines=[x.strip() for x in text.splitlines() if x.strip()]
    if not lines:return None
    line=''.join(c for c in unicodedata.normalize("NFKD",lines[-1].lower()) if not unicodedata.combining(c))
    # Only current, last rendered line counts. Historic 'login' or log words
    # never trigger sending passwords. Tesseract often misreads @ as t.
    if re.fullmatch(r"[a-z0-9._-]+\s+login:\s*[_|]?",line):return 'login'
    if re.fullmatch(r"(?:\[sudo\]\s*)?(?:password|contrasena)(?:\s+(?:for|para)\s+"+re.escape(user)+r")?:\s*[_|]?",line):return 'password'
    if re.search(r"root[^$#\n]{0,100}#\s*[_|]?$",line):return 'root'
    if re.search(re.escape(user)+r"[^$#\n]{0,100}\$\s*[_|]?$",line):return 'user'
    return None

def await_state(read,user,allowed,seconds=75,clock=time.monotonic,pause=time.sleep):
    deadline=clock()+seconds
    while clock()<deadline:
        found=state(read(),user)
        if found in allowed:return found
        pause(1)
    raise TimeoutError("Current TTY prompt not verified: "+','.join(allowed))

def adapter(rc3_vm):
    class PromptLab(rc3_vm.Lab):
        def enter_root_tty(self, installed=True, timeout=120):
            if self.control is not None:
                self.key('ctrl-alt-f3');time.sleep(2);self.root_tty=True;return
            assert os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted'
            user=rc3_vm.USER if installed else 'nixos'
            previous=None
            def wait(*allowed):
                def fresh():
                    current=self.fulltext()
                    return '' if current==previous else current
                return await_state(fresh,user,allowed)
            def line(value):
                nonlocal previous
                previous=self.fulltext()
                self.type_text(value,layout='us');self.key('ret')
            self.key('ctrl-alt-f3')
            first=wait('login','user')
            if first=='login':
                line(user)
                next_state=wait('password','user')
                if next_state=='password':
                    if not installed: raise RuntimeError('Unexpected live password request')
                    line(rc3_vm.PASSWORD);wait('user')
                elif installed:raise RuntimeError('Installed login bypass')
            elif installed:
                # A pre-existing user shell after login is not fresh evidence.
                # Stop safely instead of assuming root.
                raise RuntimeError('Unexpected initial installed shell')
            line('sudo -i')
            next_state=wait('password','root')
            if next_state=='password':
                if not installed:raise RuntimeError('Unexpected live sudo password request')
                line(rc3_vm.PASSWORD);wait('root')
            line('loadkeys us');wait('root')
            control=socket.socket(socket.AF_UNIX)
            try:
                control.settimeout(15);control.connect(str(self.work/'control.sock'))
                start=self.serial.stat().st_size
                line('mkdir -p /mnt/guest');wait('root')
                line('mount -o ro -L RC3LAB /mnt/guest');wait('root')
                line('bash /mnt/guest/qa-agent.sh')
                self.wait_serial(b'RC4_AGENT_READY',timeout=45,start=start)
                self.control=control;self.root_tty=True
                nonce=uuid.uuid4().hex
                guard='test "$(id -u)" = 0 && case "$(systemd-detect-virt)" in kvm|qemu) true;; *) false;; esac && '
                guard+='test "$(cat /sys/class/block/vda/serial 2>/dev/null || cat /sys/class/block/vda/device/serial)" = ayusos-rc3-'+self.desktop+'-main && '
                guard+='test "$(cat /sys/class/block/vdb/serial 2>/dev/null || cat /sys/class/block/vdb/device/serial)" = ayusos-rc3-'+self.desktop+'-bak && '
                guard+='findmnt -no OPTIONS /mnt/guest | grep -qw ro && echo LAB_AUTH_'+nonce
                self.run_guest(guard,timeout=30,marker='LAB_AUTH_'+nonce,mount_tools=False)
                print('TTY_VERIFIED_ROOT_DISPOSABLE_AGENT_PASS',self.mode,flush=True)
            except BaseException:
                control.close();self.control=None;self.root_tty=False;raise
    return PromptLab
