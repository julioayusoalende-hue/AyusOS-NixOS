#!/usr/bin/env python3
"""Exact-image RC3 hosted lab orchestration; only synthetic disposable guests."""
import argparse, json, os, re, shlex, subprocess, sys, time
from pathlib import Path
from rc3_vm import Lab, Calamares, TOOLS_MOUNT, DISK_PASSWORD, PASSWORD, norm
from PIL import ImageOps

COMMIT="ffbd2a7b0ec6a59d000a76e220884c0c3fe43f43"
TREE="c09c146e26f827acadc6ebbd91766c417108c756"
COMMON=("uefi","luks2","rollback","two-disks","recovery-keep","recovery-erase",
        "resume","offline","bazaar","office","chromium-theme","auto-update",
        "notification","external-backup","printing","scanner","thunderbird-es",
        "smb","flatpak-default-apps")
KDE=("plasma-panel","plasma-animations","dolphin-defaults")
XFCE=("xfce-panel",)
FIXTURE_SHA="d3623042a2a40a84bc0f14ff00c6b6713b8846460d4e00b6b90147d8af3034f4"

class QA:
    def __init__(self,lab,ui,report,manual_profile=False,install_only=False,focus_missing=False,recovery_only=False,gui_only=False,erase_only=False,bazaar_only=False,bazaar_panel_only=False):
        self.lab,self.ui,self.report=lab,ui,Path(report)
        self.de=lab.desktop
        self.manual_profile=manual_profile
        self.install_only=install_only
        self.focus_missing=focus_missing
        self.recovery_only=recovery_only
        self.gui_only=gui_only
        self.erase_only=erase_only
        self.bazaar_only=bazaar_only
        self.bazaar_panel_only=bazaar_panel_only
        self.result=dict(commit=COMMIT,tree=TREE,edition=self.de,
                         isoSha256=lab.iso_sha,isoBytes=lab.iso.stat().st_size,
                         status="UNSIGNED LAB REPORT; NOT RELEASE APPROVAL",
                         gates={name:dict(status="pending") for name in COMMON+(KDE if self.de=="kde" else XFCE)},
                         stages={})
        if self.manual_profile:
            self.result["installMode"]="manual exact embedded profile; NOT Calamares"
            self.result["status"]="UNSIGNED COMPONENT LAB; NO RELEASE GATES APPROVED"
            self.result["componentEvidence"]={name:dict(status="pending") for name in self.result["gates"]}
        self.save()
    def save(self):
        self.report.parent.mkdir(parents=True,exist_ok=True)
        self.report.write_text(json.dumps(self.result,indent=2,ensure_ascii=False)+"\n")
    def marks(self,names,status,detail):
        if isinstance(names,str): names=[names]
        for name in names:
            if self.manual_profile:
                self.result["componentEvidence"][name]=dict(status="component-"+status,detail=detail)
            else:
                self.result["gates"][name]=dict(status=status,detail=detail)
        self.save()
    def step(self,name,func,gates=(),fatal=False):
        print(f"RC3_GATE_STAGE_BEGIN {name}",flush=True)
        before=self.lab.snap_no
        try:
            result=func()
            self.result["stages"][name]=dict(status="pass",screensAfter=before,
                                             serial=str(self.lab.serial.name) if self.lab.serial else None)
            if gates:self.marks(gates,"pass",name)
            self.save()
            print(f"RC3_GATE_STAGE_PASS {name}",flush=True)
            return True
        except BaseException as e:
            # Preserve actual failure evidence, never turn a harness failure into PASS.
            self.result["stages"][name]=dict(status="failed",error=str(e)[:1600])
            if gates:self.marks(gates,"failed",name+": "+str(e)[:400])
            self.save()
            print(f"RC3_GATE_STAGE_FAILED {name}: {e}",flush=True)
            if self.lab.qmp:
                try:self.lab.fulltext("failure-"+re.sub(r"[^a-z0-9-]","-",name.lower())[:60])
                except Exception:pass
            if fatal or isinstance(e,(KeyboardInterrupt,SystemExit)):raise
            return False
    def app(self,phase,marker=None,timeout=300,check=True):
        return self.lab.run_guest("apps",phase,
                                  timeout=timeout,marker=marker,check=check)
    def security(self,phase,marker=None,timeout=300,check=True):
        return self.lab.run_guest("security",phase,
                                  timeout=timeout,marker=marker,check=check)
    def show(self,command,pattern,tag,timeout=120):
        self.wake_gui()
        self.lab.launch_gui(command)
        self.lab.wait_text(pattern,tag=tag,timeout=timeout)
    def gui_started(self,phase,pattern,tag):
        self.lab.gui()
        self.wake_gui()
        self.app(phase)
        self.wake_gui()
        self.lab.wait_text(pattern,tag=tag,timeout=120)
    def close(self):
        self.lab.close_gui_window()
        time.sleep(2)
    def boot_installed(self,online):
        self.lab.start("installed",online=online)
        self.ui.unlock_and_login()
        self.lab.enter_root_tty(installed=True)
    def shutdown(self):
        self.lab.shutdown_guest(timeout=150)
    def install(self):
        self.lab.start("live",online=True)
        if self.manual_profile:
            self.lab.wait_text(r'bienvenid[ao]|welcome',timeout=200,tag="manual-live-desktop")
            self.lab.enter_root_tty(installed=False)
            self.lab.run_guest("manual-install",
                               marker="RC3_MANUAL_INSTALL_COMPLETE",timeout=7000)
        else:
            self.ui.install()
            self.ui.wait_finished()
        self.shutdown()
        self.lab.verify_secondary()
        self.boot_installed(False)
        text=self.lab.run_guest("validate",timeout=300,check=False)
        if "UEFI_LUKS2_BTRFS_FACTORY_PASS" not in text or "GRAPHICAL_RC3TEST_LOGIN_PASS" not in text:
            raise RuntimeError("UEFI/LUKS/Btrfs/real graphical login not all established")
        self.marks(("uefi","luks2"),"pass","manual exact embedded profile and actual encrypted boot" if self.manual_profile else "exact ISO Calamares install and actual encrypted boot")
        if "FIRST_BOOT_OFFLINE_PASS" in text and "RC3_PRODUCTION_CHANNEL_FAIL_CLOSED_PASS" in text:
            self.marks("offline","pass","first installed boot disconnected; native GUI and no trust")
        if "BOTH_FLATPAKS_PREINSTALLED_OFFLINE_PASS" not in text:
            self.marks("flatpak-default-apps","failed","not both installed at first disconnected boot")
        self.app("core","RC3_UEFI_LUKS2_BTRFS_IDENTITY_PASS")
    def flatpak_offline(self):
        self.app("flatpak-offline","RC3_FLATPAK_PREINSTALLED_OFFLINE_PASS")
        try:
            self.gui_started("start-qbit",r"aviso legal|qbittorrent|q bittorrent","offline-qbittorrent")
            observed=norm(self.lab.fulltext("qbittorrent-first-window"))
            if 'aviso legal' in observed:
                if 'bittorrent es un programa' not in observed or 'aceptar' not in observed:
                    raise RuntimeError('Unrecognized qBittorrent disclosure')
                self.lab.click_text(r'^aceptar$',region=(.30,.30,.70,.61),timeout=30)
            self.lab.wait_text(r'qbittorrent|q bittorrent',tag='qbittorrent-main-window')
            self.lab.wait_text(r'transferencias|anadir torrent|estado|filtros|torrents',tag='qbittorrent-main-controls')
        finally:self.app("stop-app")
        try:
            self.gui_started("start-writer",r"iso image writer|escritor de imagen|imagen iso|image writer","offline-iso-writer")
            self.lab.wait_text(r'imagen|image',tag='iso-writer-image-field')
            self.lab.wait_text(r'dispositivo|usb|device',tag='iso-writer-device-field')
            # Never initiate a write, attach media or select a device.
        finally:self.app("stop-app")
    def iso_writer_only(self):
        self.app('flatpak-offline','RC3_FLATPAK_PREINSTALLED_OFFLINE_PASS')
        try:
            self.gui_started('start-writer',r'grabador de imagenes iso|iso image writer|escritor de imagen', 'offline-iso-writer-exact')
            self.lab.wait_text(r'imagen iso|iso image',tag='iso-writer-image-field')
            self.lab.wait_text(r'memoria usb|dispositivo|device',tag='iso-writer-usb-field')
        finally:self.app('stop-app')
    def thunderbird(self):
        self.gui_started("start-thunderbird",r"bienvenido a thunderbird|direcci.n de correo|correo electr.nico","thunderbird-first-spanish")
        # Require actual language pack and visible Spanish UI, before closing profile.
        self.app("thunderbird-check","RC3_THUNDERBIRD_LANGPACK_ACTIVE_PASS")
        self.app("stop-app")
    def chromium(self):
        self.gui_started("start-chromium",r"apariencia|configuraci.n|chromium","chromium-initial-theme")
        self.app("stop-app")
        self.app("chromium-check","RC3_CHROMIUM_AGUAMARINA_PREFS_PASS")
        self.app("chromium-customize","RC3_SYNTHETIC_CHROMIUM_USER_PREF_SET")
        self.gui_started("start-chromium",r"apariencia|configuraci.n|chromium","chromium-custom-user-theme")
        self.app("stop-app")
        self.app("chromium-check-custom","RC3_CHROMIUM_CUSTOM_PREF_PERSIST_PASS")
    def office(self):
        self.app("office","RC3_OFFICE_PDF_PASS")
        self.show("libreoffice --writer",r"libreoffice|writer|documento","office-writer")
        self.close()
    def scanner(self):
        try:
            self.app("scanner","RC3_SCANNER_EXPLICIT_TEST_DEVICE_LAUNCHED")
            self.lab.gui()
            self.wake_gui()
            self.lab.wait_text(r'test scanner|test:0|sane test|dispositivo de prueba|frontend.?tester|listo para escanear|listo para digitalizar',tag='scanner-explicit-virtual-device',timeout=90)
            observed=norm(self.lab.fulltext('scanner-before-scan'))
            if re.search(r'no se detecto ningun escaner|no scanners detected|no devices',observed):
                raise RuntimeError('GUI does not detect actual synthetic device')
            if 'dispositivos encontrados' in observed:
                self.lab.click_text(r'^test:0$',timeout=45,tag='scanner-select-exact-device')
                self.lab.click_text(r'^aceptar$',timeout=30)
            self.lab.click_text(r'^escanear$|^digitalizar$|^scan$',timeout=45)
            self.lab.wait_text(r'guardar|save' if self.de=='kde' else r'documento nuevo|new document',tag='scanner-scan-completed',timeout=120)
            # Only save synthetic scan to designated exact home path. No
            # programmatic fake image; verify format, owner and freshness.
            if self.de=='kde':
                self.lab.click_text(r'^guardar$|^save$',timeout=45,tag='scanner-preview-save-button')
            else:
                # Actual Xfce native scan screenshot confirms rendered page,
                # save toolbar icon has no label. Use standard Ctrl+S.
                self.lab.key('ctrl-s')
            self.lab.wait_text(r'guardar como|save as|nombre|name',tag='scanner-save-dialog',timeout=45)
            if self.de=='kde':
                self.lab.click_text(r'^nombre:$|^name:$',timeout=30)
            self.lab.key('ctrl-a');self.lab.type_text('/home/rc3test/rc3-scanner-gui.png');self.lab.key('ret')
            time.sleep(4)
            self.app('scanner-saved','RC3_SCANNER_GUI_SAVED_PASS')
        finally:self.app('stop-app')
    def desktop(self):
        self.lab.gui()
        self.wake_gui()
        self.app("desktop","RC3_PLASMA_DOLPHIN_NATIVE_DEFAULTS_PASS" if self.de=="kde" else "RC3_XFCE_NATIVE_PANEL_DEFAULTS_PASS")
        self.lab.gui()
        image=self.lab.screen("installed-native-panel")
        if image.width<800 or image.height<600:raise RuntimeError("Unexpected desktop resolution")
        # For this gate native config + actual visible desktop evidence are retained.
        if self.de=="kde":
            self.show("dolphin",r"carpeta personal|dolphin","dolphin-home")
            self.close()
        self.app("desktop-customize","RC3_SYNTHETIC_USER_DESKTOP_PREFERENCES_SET")
    def bazaar_top_action(self,label,tag):
        # Actual exact Bazar 0.10.2 Calculator screenshots: Install is the
        # top-right filled action, Descargar is merely the download-size
        # informational tile. Never click the latter as an install action.
        self.lab.wait_text(r'^calculadora$|^calculator$',region=(.23,.06,.65,.16),timeout=45)
        self.lab.wait_text(r'gnome',region=(.23,.12,.65,.22),timeout=45)
        shot=self.lab.screen(tag)
        hit=self.lab.find_text(r'^'+label+r'$',shot,region=(.68,.09,.85,.21))
        if hit:
            if label=='instalar':self.lab.click(*hit[0].center)
            return hit[0].center
        if shot.size!=(1280,800):raise RuntimeError('Unknown Bazar header geometry; refusing action')
        if label=='instalar':box=(945,112,1021,138) if self.de=='kde' else (915,112,991,138)
        elif label=='abrir':box=(925,112,986,138) if self.de=='kde' else (895,112,956,138)
        else:raise ValueError('Unknown Bazar action')
        crop=ImageOps.autocontrast(shot.crop(box).convert('L')).resize(((box[2]-box[0])*4,(box[3]-box[1])*4))
        path=self.lab.work/'bazaar-header-label.png';crop.save(path)
        observed=subprocess.run(['tesseract',str(path),'stdout','-l','spa+eng','--psm','7'],capture_output=True,text=True,check=True).stdout
        if norm(observed).strip('| ')!=label:raise RuntimeError('Exact top-right Bazar label not individually verified: '+norm(observed))
        xy=((box[0]+box[2])//2,(box[1]+box[3])//2)
        # Opening app is not needed for removal. Caller uses verified Abrir
        # center only to locate adjacent known trash affordance, not click it.
        if label=='instalar':self.lab.click(*xy)
        return xy
    def bazaar(self):
        self.lab.run_guest("bazaar-wait",timeout=1560)
        self.app("bazaar-check","RC3_BAZAAR_INSTALLED_PASS")
        self.lab.gui();self.wake_gui()
        self.lab.keepalive=True
        self.gui_started("start-bazaar",r"bazar|bazaar|buscar|aplicaciones|explorar","bazaar-catalog")
        # Actual Bazar GUI transaction on one known harmless synthetic test app.
        self.lab.wait_text(r"buscar|explorar|aplicaciones|destacad",tag="bazaar-catalog-loaded",timeout=120)
        if self.lab.find_text(r"^buscar$",region=(0,0,1,.4)):
            self.lab.click_text(r"^buscar$",region=(0,0,1,.4))
        else:
            self.lab.key("ctrl-f")
        self.lab.type_text("GNOME Calculator")
        self.lab.key("ret")
        self.lab.wait_text(r"calculadora|calculator",tag="bazaar-calculator-search",timeout=90)
        self.lab.click_text(r"^calculadora$|^calculator$",region=(.13,.37,.31,.47))
        self.lab.wait_text(r"^calculadora$|^calculator$",region=(.23,.06,.65,.16),tag="bazaar-calculator-details",timeout=90)
        self.lab.wait_text(r"gnome",region=(.23,.12,.65,.22),timeout=45)
        if self.lab.find_text(r"contrasena",region=(.23,.06,.65,.16)):
            raise RuntimeError("Wrong Bazar app details; installation refused")
        self.bazaar_top_action("instalar","bazaar-exact-install-button")
        time.sleep(8)
        text=self.lab.fulltext("bazaar-install-action").lower()
        if re.search(r"autenti|contrase|password",text):
            self.lab.type_text(PASSWORD)
            self.lab.key("ret")
        # Wait for exact installed Flatpak after actual GUI click and optional
        # authentication, not an OCR string. Never send another install action.
        for _ in range(40):
            self.wake_gui()
            result=self.app("bazaar-calc-installed",check=False,timeout=30)
            if "RC3_BAZAAR_GUI_CALCULATOR_INSTALLED_PASS" in result and self.lab.last_guest_rc==0:break
            time.sleep(8)
        else:raise RuntimeError("Exact Calculator did not become installed after visible GUI action")
        self.app("bazaar-calc-installed","RC3_BAZAAR_GUI_CALCULATOR_INSTALLED_PASS")
        self.lab.gui()
        # This native Bazar version places a red trash icon 83px right of
        # Abrir in app details (public RC2 synthetic screenshot reference).
        # Only click it after seeing the exact app; require its specific
        # confirmation before selecting Quitar.
        self.lab.wait_text(r"calculadora|calculator",timeout=30)
        if self.lab.find_text(r"^desinstalar$|^uninstall$"):
            self.lab.click_text(r"^desinstalar$|^uninstall$",timeout=30)
        else:
            xy=self.bazaar_top_action("abrir","bazaar-exact-installed-open-label")
            self.lab.click(xy[0]+83,xy[1])
        self.lab.wait_text(r"eliminar calculadora|desinstalar calculadora|quitar calculadora|remove calculator|uninstall calculator",tag="bazaar-remove-exact-app-confirmation",timeout=45)
        self.lab.click_text(r"^quitar$|^eliminar$|^desinstalar$|^remove$|^uninstall$",timeout=30)
        for _ in range(20):
            self.wake_gui()
            result=self.app("bazaar-calc-removed",check=False,timeout=30)
            if "RC3_BAZAAR_GUI_CALCULATOR_REMOVED_PASS" in result and self.lab.last_guest_rc==0:break
            time.sleep(5)
        else:raise RuntimeError("Exact Calculator still installed after visible remove confirmation")
        self.app("bazaar-calc-removed","RC3_BAZAAR_GUI_CALCULATOR_REMOVED_PASS")
        self.app("stop-app")
    def smb(self):
        if os.environ.get("RC3_SMB_READY") != "1":
            raise RuntimeError("Synthetic hosted Samba fixture unavailable; other gates continue")
        self.app("smb-start")
        self.lab.gui()
        if self.de=="xfce":
            self.lab.wait_text(r"autenticaci.n requerida|introduzca la contrase",tag="smb-authentication",timeout=90)
            self.lab.key("ctrl-a");self.lab.type_text("WORKGROUP");self.lab.key("tab")
            self.lab.type_text("rc3-share-only");self.lab.key("ret")
        self.lab.wait_text(r"rc3.?smb",tag="smb-protected-file",timeout=120)
        self.lab.key("esc");self.lab.key("ctrl-a");self.lab.key("ctrl-c")
        self.lab.key("ctrl-l");self.lab.type_text("/home/rc3test");self.lab.key("ret")
        time.sleep(3);self.lab.key("esc");self.lab.key("ctrl-v");time.sleep(3)
        self.lab.screen("smb-copy")
        self.app("smb-check","RC3_AUTHENTICATED_SMB_COPY_SHA256_PASS "+FIXTURE_SHA)
        self.lab.gui();self.close();self.app("stop-app")
    def flatpak_retry(self):
        self.app("voluntary-remove","RC3_VOLUNTARY_REMOVAL_PERSISTENCE_PASS",timeout=300)
        self.app("simulate-pending","RC3_SIMULATED_PARTIAL_INSTALL_STATE_READY",timeout=500)
        self.lab.set_network(False);time.sleep(10)
        self.app("retry-offline","RC3_OFFLINE_PENDING_RETRY_PASS",timeout=420)
        self.lab.set_network(True)
        self.app("retry-online","RC3_AUTOMATIC_RECONNECT_RETRY_PASS",timeout=1000)
    def wake_gui(self):
        self.lab.gui()
        self.app("activate-gui","RC3_ACTUAL_LOCAL_GRAPHICAL_SESSION_ACTIVE")
        for i in range(5):
            self.lab.qmp.cmd('input-send-event',events=[{'type':'abs','data':{'axis':'x','value':300 if i%2 else 600}},{'type':'abs','data':{'axis':'y','value':300}}])
            self.lab.key('shift');time.sleep(2)
            observed=norm(self.lab.fulltext('kde-display-wake'))
            if not observed or 'display output is not active' in observed:continue
            if re.search(r'desbloquear|unlock',observed) and 'rc3test' in observed:
                self.lab.type_text(PASSWORD);self.lab.key('ret');time.sleep(3)
                continue
            return
        raise RuntimeError('Graphical output did not become active')
    def click_notice(self,label,tag):
        # Xfce real screenshot has low-contrast buttons. Crop and enhance
        # precisely; no coordinate click unless OCR verifies exact label.
        if self.de!='xfce':
            self.lab.click_text(r'^'+label+r'$',timeout=45,tag=tag)
            return
        self.lab.wait_text(r'reinicio pendiente',region=(.66,0,.99,.20),timeout=45)
        shot=self.lab.screen(tag)
        if shot.size!=(1280,800):
            self.lab.click_text(r'^'+label+r'$',region=(.79,.15,.99,.24),timeout=45,tag=tag)
            return
        box=(1148,142,1251,171) if label=='mas tarde' else (1039,142,1144,171)
        crop=ImageOps.autocontrast(shot.crop(box).convert('L')).resize(((box[2]-box[0])*3,(box[3]-box[1])*3))
        crop=crop.point(lambda v:255 if v>128 else 0)
        path=self.lab.work/'notice-crop.png';crop.save(path)
        observed=subprocess.run(['tesseract',str(path),'stdout','-l','spa+eng','--psm','7'],capture_output=True,text=True,check=True).stdout
        if norm(observed).strip('| ')!=label:raise RuntimeError('Notification label not individually verified: '+norm(observed))
        self.lab.click((box[0]+box[2])//2,(box[1]+box[3])//2)
    def click_reboot_dialog(self,label,tag):
        # Require ACTUAL Zenity confirmation, not auto notification banner.
        self.lab.wait_text(r'quieres reiniciar|quieres reiniciar el equipo',tag=tag,timeout=60)
        if self.de!='kde':
            self.lab.click_text(r'^'+label+r'$',region=(.20,.35,.80,.75),timeout=45,tag=tag)
            return
        shot=self.lab.screen(tag)
        if shot.size!=(1280,800):
            self.lab.click_text(r'^'+label+r'$',region=(.20,.45,.80,.68),timeout=45,tag=tag)
            return
        # Actual KDE screenshot030: centered Zenity dialog at 352..928,
        # buttons x376..634 and x646..904. Verify crop text exactly; avoid
        # selecting same wording on desktop notification below the modal.
        box=(376,438,634,482) if label=='mas tarde' else (646,438,904,482)
        crop=ImageOps.autocontrast(shot.crop(box).convert('L')).resize(((box[2]-box[0])*3,(box[3]-box[1])*3))
        path=self.lab.work/'reboot-dialog-label.png';crop.save(path)
        observed=subprocess.run(['tesseract',str(path),'stdout','-l','spa+eng','--psm','7'],capture_output=True,text=True,check=True).stdout
        if norm(observed).strip('| ')!=label:raise RuntimeError('Centered dialog label not individually verified: '+norm(observed))
        self.lab.click((box[0]+box[2])//2,(box[1]+box[3])//2)
    def notification_and_boot(self):
        before=self.lab.run_guest("boot-id",timeout=30).strip().splitlines()[-1]
        self.wake_gui()
        self.app("notice-start","RC3_PACKAGED_NOTIFICATION_STATUS_STARTED")
        self.lab.wait_text(r"quieres reiniciar|quieres reiniciar el equipo",tag="update-status-confirmation",timeout=90)
        self.click_reboot_dialog("mas tarde",tag="update-defer")
        after=self.lab.run_guest("boot-id",timeout=30).strip().splitlines()[-1]
        assert before==after,"Defer unexpectedly rebooted"
        # Second actual GUI action asks for optional restart, never force reboot.
        self.wake_gui()
        self.app("notice-start","RC3_PACKAGED_NOTIFICATION_STATUS_STARTED")
        self.lab.wait_text(r"quieres reiniciar|quieres reiniciar el equipo",tag="update-confirm-reboot",timeout=90)
        self.click_reboot_dialog("reiniciar ahora",tag="update-user-accept-reboot")
        time.sleep(15)
        self.lab.root_tty=False
        self.lab.serial_ready=False
        self.ui.unlock_and_login()
        self.lab.enter_root_tty(installed=True)
        self.security("boot-verify","RC3_APPROVED_OPTIONAL_REBOOT_PASS",timeout=300)
        after=self.lab.run_guest("boot-id",timeout=30).strip().splitlines()[-1]
        assert before!=after,"Accepted action did not reboot"
    def cut(self,phase,marker,timeout):
        # The guest pauses itself only after an exact transaction transition
        # and os.sync(); host power-cut is then deliberately scoped to this VM.
        start=self.lab.serial.stat().st_size
        self.lab.run_guest("cut",phase,timeout=60)
        self.lab.wait_serial(marker,timeout=timeout,start=start)
        self.lab.powercut()
    def live_recovery(self):
        self.lab.start("live",online=False,recovery=True)
        self.lab.wait_text(r"bienvenid[ao]|welcome|instalador de ayusos",timeout=200,tag="exact-live-recovery-desktop")
        time.sleep(5)
        self.lab.enter_root_tty(installed=False)
        # Only the known primary synthetic disk; never unlock a host device.
        self.lab.run_guest('unlock-primary',marker="RC3_PRIMARY_UNLOCKED",timeout=90)
    def recovery_sequence(self,offapps=False,retry_ok=False):
        self.step("restic-external-secondary-backup-and-restore",lambda:self.security("backup","RC3_RESTIC_EXTERNAL_BACKUP_RESTORE_PASS",timeout=1800),"external-backup",fatal=True)
        self.security("markers","FACTORY_POSTINSTALL_MARKERS_READY",timeout=300)
        self.shutdown()
        secondary=self.lab.disk_sha(self.lab.backup)
        self.live_recovery()
        self.step("wrong-esp-rejected",lambda:self.security("wrong-esp","RC3_WRONG_ESP_SECONDARY_INTACT_PASS",timeout=500),fatal=True)
        self.step("factory-interruption-after-root-exchange",lambda:self.cut("cut-keep","READY_RC3_FACTORY_POWER_CUT_AFTER_ROOT_EXCHANGE",500),fatal=True)
        assert self.lab.disk_sha(self.lab.backup)==secondary,"Secondary changed during cut"
        self.live_recovery()
        self.step("factory-resume-normal-worker",lambda:self.security("resume-keep","RC3_FACTORY_RESUME_WORKER_PASS",timeout=1200),"resume",fatal=True)
        self.shutdown()
        assert self.lab.disk_sha(self.lab.backup)==secondary,"Secondary changed during resume"
        self.boot_installed(False)
        self.step("factory-keep-login-home-uid-and-state",lambda:self.security("verify-keep","RC3_FACTORY_KEEP_BOOT_PASS",timeout=500),"recovery-keep",fatal=True)
        self.shutdown();self.live_recovery()
        self.step("factory-erase-worker",lambda:self.security("live-erase","RC3_FACTORY_ERASE_WORKER_PASS",timeout=1200),fatal=True)
        self.shutdown()
        assert self.lab.disk_sha(self.lab.backup)==secondary,"Secondary changed during erase"
        self.marks("two-disks","pass","install unchanged secondary; explicit wrong ESP rejected; recovery byte-exact")
        self.boot_installed(False)
        self.step("factory-erase-login-and-default-baseline",lambda:self.security("verify-erase","RC3_FACTORY_ERASE_BOOT_PASS",timeout=500),"recovery-erase",fatal=True)
        factory_apps=self.step("factory-default-flatpak-baseline",lambda:self.app("factory-default-apps","RC3_FACTORY_DEFAULT_FLATPAKS_PASS"))
        if offapps and retry_ok and factory_apps:
            self.marks("flatpak-default-apps","pass","offline first boot and both GUIs, deliberate removal, simulated partial failure with automatic retry, explicit factory defaults")
        self.shutdown()
    def run(self):
        self.step("manual-profile-uefi-luks2-and-first-offline-boot" if self.manual_profile else "calamares-uefi-luks2-and-first-offline-boot",self.install,fatal=True)
        if self.erase_only:
            # Keep/resume already verified in separate exact-image lab. This
            # fresh disposable guest tests ONLY factory erase with real data
            # and second-disk markers, not another interrupted transaction.
            self.lab.set_network(True)
            self.app("voluntary-remove","RC3_VOLUNTARY_REMOVAL_PERSISTENCE_PASS",timeout=300)
            self.security("backup","RC3_RESTIC_EXTERNAL_BACKUP_RESTORE_PASS",timeout=1800)
            self.security("markers","FACTORY_POSTINSTALL_MARKERS_READY",timeout=300)
            self.shutdown();secondary=self.lab.disk_sha(self.lab.backup)
            self.live_recovery()
            self.step("factory-erase-worker",lambda:self.security("live-erase","RC3_FACTORY_ERASE_WORKER_PASS",timeout=1200),fatal=True)
            self.shutdown()
            assert self.lab.disk_sha(self.lab.backup)==secondary,"Secondary changed during erase"
            self.boot_installed(False)
            self.step("factory-erase-login-and-default-baseline",lambda:self.security("verify-erase","RC3_FACTORY_ERASE_BOOT_PASS",timeout=500),"recovery-erase",fatal=True)
            self.step("factory-default-flatpak-baseline",lambda:self.app("factory-default-apps","RC3_FACTORY_DEFAULT_FLATPAKS_PASS"),fatal=True)
            self.shutdown();self.save()
            print("RC3_ERASE_ONLY_SECONDARY_EXACT_PASS",secondary,flush=True)
            return
        if self.bazaar_panel_only:
            if self.de!='kde':raise ValueError('KDE-only preference persistence')
            desktop_ok=self.step('native-desktop-settings-and-user-customization',self.desktop)
            self.lab.set_network(True);time.sleep(10)
            bazaar_ok=self.step('bazaar-download-visible-catalog-and-gui-app-transaction',self.bazaar,'bazaar')
            # Native user customization is the only missing part of the panel
            # proof; ordinary clean reboot, no additional signed update test.
            self.shutdown();self.boot_installed(True)
            self.lab.gui();self.wake_gui()
            persisted=self.step('desktop-user-preferences-after-reboot',lambda:self.app('desktop-persist','RC3_DESKTOP_USER_PREFERENCES_PERSIST_PASS'))
            if desktop_ok and persisted:self.marks(KDE,'pass','actual native defaults, GUI controls and synthetic user preferences persisted after clean reboot')
            self.shutdown();self.save()
            if not (desktop_ok and persisted and bazaar_ok):raise RuntimeError('KDE Bazar/persistence component proof incomplete')
            return
        if self.bazaar_only:
            self.lab.set_network(True);time.sleep(10)
            self.step("bazaar-download-visible-catalog-and-gui-app-transaction",self.bazaar,"bazaar",fatal=True)
            self.shutdown();self.save()
            return
        if self.recovery_only:
            # Existing real preinstall/removal proofs precede this lab. A
            # synthetic app removal produces meaningful factory-state delta;
            # no repeated downloads/GUI/update transaction tests.
            self.lab.set_network(True)
            self.app("voluntary-remove","RC3_VOLUNTARY_REMOVAL_PERSISTENCE_PASS",timeout=300)
            self.recovery_sequence()
            self.save()
            print('RC3_COMPONENT_RECOVERY_ONLY_NOT_RELEASE',json.dumps(self.result['componentEvidence']),flush=True)
            required=('two-disks','resume','recovery-keep','recovery-erase')
            if any(self.result['componentEvidence'][n]['status']!='component-pass' for n in required):raise RuntimeError('Recovery components incomplete')
            return
        if self.install_only:
            self.result["status"]="UNSIGNED EXACT INSTALLATION LAB; REMAINING RELEASE GATES PENDING"
            self.step("calamares-flatpak-first-offline-guis",self.flatpak_offline,fatal=True)
            self.lab.set_network(True);time.sleep(10)
            self.step("calamares-flatpak-removal-and-reconnect",self.flatpak_retry)
            self.shutdown()
            self.save()
            print("RC3_EXACT_CALAMARES_INSTALL_COMPONENTS",json.dumps(self.result["gates"]),flush=True)
            return
        desktop_ok=(not self.focus_missing or self.de=="kde") and self.step("native-desktop-settings-and-user-customization",self.desktop)
        offapps=False
        if not self.gui_only and not (self.focus_missing and self.de=="kde"):offapps=self.step("flatpak-offline-preinstall-and-gui",self.flatpak_offline)
        if not self.focus_missing:self.step("printing",lambda:self.app("printing","RC3_CUPS_LOCAL_ONLY_PASS"),"printing")
        if not (self.gui_only and self.de=="kde"):self.step("scanner-virtual-and-gui",self.scanner,"scanner")
        if not self.focus_missing:self.step("thunderbird-first-run-spanish",self.thunderbird,"thunderbird-es")
        if not self.focus_missing:self.step("office-native-writer-and-pdf",self.office,"office")
        if not self.focus_missing:self.step("chromium-real-first-profile",self.chromium,"chromium-theme")
        self.lab.set_network(True);time.sleep(10)
        self.step("bazaar-download-visible-catalog-and-gui-app-transaction",self.bazaar,"bazaar")
        if not self.focus_missing:self.step("smb-authenticated-native-manager-and-copy",self.smb,"smb")
        retry_ok=self.step("flatpak-voluntary-remove-offline-failure-and-auto-reconnect",self.flatpak_retry) if not (self.gui_only or self.focus_missing and self.de=="kde") else False
        if self.focus_missing and self.de=="kde" and not self.gui_only:
            self.app("voluntary-remove","RC3_VOLUNTARY_REMOVAL_PERSISTENCE_PASS",timeout=300)
        self.step("signed-update-real-boot-only",lambda:self.security("signed-update","RC3_SIGNED_BOOT_ONLY_STAGE_PASS",timeout=2400),fatal=True)
        # If graphical confirmation fails, do not claim notification gate, but
        # ordinary VM reboot still allows independent transaction tests.
        notification_ok=self.step("native-notification-defer-and-opt-in-reboot",self.notification_and_boot,"notification")
        if not notification_ok:
            self.shutdown()
            self.boot_installed(True)
            self.security("boot-verify","RC3_APPROVED_OPTIONAL_REBOOT_PASS",timeout=300)
        if desktop_ok:
            persisted=self.step("desktop-user-preferences-after-reboot",lambda:self.app("desktop-persist","RC3_DESKTOP_USER_PREFERENCES_PERSIST_PASS"))
            if persisted:
                if self.de=="xfce":self.marks("xfce-panel","pass","native panel screenshot, configured defaults and changed preferences persisted")
                else:
                    self.marks(("plasma-animations","dolphin-defaults"),"pass","actual native defaults, Dolphin GUI, mutable preferences persisted")
                    self.marks("plasma-panel","pass","actual native panel layout and D-Bus user height change persisted")
        if not self.focus_missing:
            self.step("update-interruption",lambda:self.cut("cut-update","READY_RC3_UPDATE_POWER_CUT",2400),fatal=True)
            self.boot_installed(True)
            self.step("update-recovery",lambda:self.security("recover-update","RC3_UPDATE_INTERRUPTED_TRANSACTION_RECOVERED",timeout=500),fatal=True)
            self.shutdown();self.boot_installed(True)
            self.step("rollback-actual-prior-generation-boot",lambda:self.security("rollback-verify","RC3_ROLLBACK_BOOT_PASS",timeout=300),"rollback",fatal=True)
            self.marks("auto-update","pass","real signed invalid/pending/unreachable refusals, approved boot generation, cut recovery")
        if self.gui_only:
            self.shutdown();self.save()
            required=("bazaar","notification")+(KDE if self.de=="kde" else ("scanner",))
            if any(self.result["componentEvidence"][n]["status"]!="component-pass" for n in required):raise RuntimeError('Outstanding GUI component gates; no release approval')
            return
        self.recovery_sequence(offapps,retry_ok)
        self.save()
        if self.manual_profile:
            print("RC3_COMPONENT_MATRIX_NOT_RELEASE",json.dumps(self.result["componentEvidence"]),flush=True)
            required=("uefi","luks2","offline","scanner","bazaar","notification","external-backup","two-disks","resume","recovery-keep","recovery-erase") + (("flatpak-default-apps",) if self.de=="xfce" else KDE) if self.focus_missing else tuple(self.result["componentEvidence"])
            if any(self.result["componentEvidence"][name]["status"]!="component-pass" for name in required):
                raise RuntimeError("Some component checks incomplete; Calamares and release gates are not approved")
            return
        print("RC3_TEST_MATRIX",json.dumps(self.result["gates"]),flush=True)
        if any(v["status"]!="pass" for v in self.result["gates"].values()):
            raise RuntimeError("Not every release gate passed; no release approval")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--iso",required=True);parser.add_argument("--sha256",required=True)
    parser.add_argument("--desktop",choices=("kde","xfce"),required=True)
    parser.add_argument("--tools-iso",required=True);parser.add_argument("--work",required=True)
    parser.add_argument("--report",required=True);parser.add_argument("--layout-json");parser.add_argument("--manual-profile",action="store_true");parser.add_argument("--install-only",action="store_true");parser.add_argument("--focus-missing",action="store_true");parser.add_argument("--recovery-only",action="store_true");parser.add_argument("--gui-only",action="store_true");parser.add_argument("--erase-only",action="store_true");parser.add_argument("--bazaar-only",action="store_true");parser.add_argument("--bazaar-panel-only",action="store_true")
    args=parser.parse_args()
    anchors=json.loads(Path(args.layout_json).read_text()) if args.layout_json else {}
    lab=Lab(args.iso,args.desktop,args.work,args.tools_iso,args.sha256,memory=6144)
    ui=Calamares(lab,anchors)
    if args.manual_profile and args.install_only:parser.error("Choose one distinct lab mode")
    if (args.focus_missing or args.recovery_only or args.gui_only or args.erase_only or args.bazaar_only or args.bazaar_panel_only) and not args.manual_profile:parser.error("Focus requires manual component mode")
    if sum((args.recovery_only,args.gui_only,args.erase_only,args.bazaar_only,args.bazaar_panel_only))>1:parser.error("Choose one focused lab")
    qa=QA(lab,ui,args.report,manual_profile=args.manual_profile,install_only=args.install_only,focus_missing=args.focus_missing or args.gui_only,recovery_only=args.recovery_only,gui_only=args.gui_only,erase_only=args.erase_only,bazaar_only=args.bazaar_only,bazaar_panel_only=args.bazaar_panel_only)
    try:qa.run()
    finally:
        if lab.proc:
            try:lab.stop(force=True)
            except Exception:pass
        qa.save()
if __name__=="__main__":main()
