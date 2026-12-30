#!/usr/bin/env python3
"""Exact-image RC3 hosted lab orchestration; only synthetic disposable guests."""
import argparse, json, os, re, shlex, subprocess, sys, time
from pathlib import Path
from rc3_vm import Lab, Calamares, TOOLS_MOUNT, DISK_PASSWORD, PASSWORD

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
    def __init__(self,lab,ui,report,manual_profile=False,install_only=False):
        self.lab,self.ui,self.report=lab,ui,Path(report)
        self.de=lab.desktop
        self.manual_profile=manual_profile
        self.install_only=install_only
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
        return self.lab.run_guest("bash "+TOOLS_MOUNT+"/apps/rc3_apps.sh "+self.de+" "+phase,
                                  timeout=timeout,marker=marker,check=check)
    def security(self,phase,marker=None,timeout=300,check=True):
        return self.lab.run_guest("sh "+TOOLS_MOUNT+"/security/run-security.sh "+self.de+" "+phase,
                                  timeout=timeout,marker=marker,check=check)
    def show(self,command,pattern,tag,timeout=120):
        self.lab.launch_gui(command)
        self.lab.wait_text(pattern,tag=tag,timeout=timeout)
    def gui_started(self,phase,pattern,tag):
        self.app(phase)
        self.lab.gui()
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
            self.lab.run_guest("bash "+TOOLS_MOUNT+"/manual-install/run-manual-install.sh "+self.de+" --confirm-fresh-disposable RC3-LAB-ONLY",
                               marker="RC3_MANUAL_INSTALL_COMPLETE",timeout=5400)
        else:
            self.ui.install()
            self.ui.wait_finished()
        self.shutdown()
        self.lab.verify_secondary()
        self.boot_installed(False)
        text=self.lab.run_guest("bash "+TOOLS_MOUNT+"/guest-validate.sh "+self.de,timeout=300,check=False)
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
        self.gui_started("start-qbit",r"qbittorrent|q bittorrent","offline-qbittorrent")
        self.close()
        self.app("stop-app")
        self.gui_started("start-writer",r"iso image writer|escritor de imagen|imagen iso|image writer","offline-iso-writer")
        self.close()
        self.app("stop-app")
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
        self.app("scanner","RC3_NATIVE_SANE_VIRTUAL_SCAN_PASS")
        self.lab.gui()
        self.lab.wait_text(r"skanlite|esc.ner de documentos|digitalizar|escanear",tag="scanner-gui")
        self.close()
        self.app("stop-app")
    def desktop(self):
        self.app("desktop","RC3_PLASMA_DOLPHIN_NATIVE_DEFAULTS_PASS" if self.de=="kde" else "RC3_XFCE_NATIVE_PANEL_DEFAULTS_PASS")
        self.lab.gui()
        image=self.lab.screen("installed-native-panel")
        if image.width<800 or image.height<600:raise RuntimeError("Unexpected desktop resolution")
        # For this gate native config + actual visible desktop evidence are retained.
        if self.de=="kde":
            self.show("dolphin",r"carpeta personal|dolphin","dolphin-home")
            self.close()
        self.app("desktop-customize","RC3_SYNTHETIC_USER_DESKTOP_PREFERENCES_SET")
    def bazaar(self):
        self.lab.run_guest("timeout 1500 bash -c 'until test -f /var/lib/ayusos/bazaar-installed; do sleep 15; done'",timeout=1560)
        self.app("bazaar-check","RC3_BAZAAR_INSTALLED_PASS")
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
        self.lab.click_text(r"calculadora|calculator",region=(.15,.12,.98,.85))
        self.lab.wait_text(r"proyecto gnome|gnome project|calculadora",tag="bazaar-calculator-details",timeout=90)
        self.lab.click_text(r"^(obtener|instalar|install|get)$",timeout=45)
        time.sleep(8)
        text=self.lab.fulltext("bazaar-install-action").lower()
        if re.search(r"autenti|contrase|password",text):
            self.lab.type_text(PASSWORD)
            self.lab.key("ret")
        self.lab.wait_text(r"abrir|desinstalar|open|uninstall",tag="bazaar-calculator-installed",timeout=600)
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
            hit=self.lab.wait_text(r"^abrir$|^open$",timeout=30,region=(.45,.02,.99,.6))
            self.lab.click(hit.center[0]+83,hit.center[1])
        self.lab.wait_text(r"eliminar calculadora|remove calculator",tag="bazaar-remove-exact-app-confirmation",timeout=45)
        self.lab.click_text(r"^quitar$|^remove$",timeout=30)
        self.lab.wait_text(r"obtener|instalar|install|^get$",tag="bazaar-calculator-removed",timeout=240)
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
    def notification_and_boot(self):
        before=self.lab.run_guest("cat /proc/sys/kernel/random/boot_id",timeout=30).strip().splitlines()[-1]
        self.show("ayusos-update-notifications --status",r"reiniciar|reinicio pendiente","update-status-confirmation")
        self.lab.click_text(r"mas tarde",timeout=45,tag="update-defer")
        after=self.lab.run_guest("cat /proc/sys/kernel/random/boot_id",timeout=30).strip().splitlines()[-1]
        assert before==after,"Defer unexpectedly rebooted"
        # Second actual GUI action asks for optional restart, never force reboot.
        self.show("ayusos-update-notifications --status",r"reiniciar|reinicio pendiente","update-confirm-reboot")
        self.lab.click_text(r"^reiniciar",timeout=45,tag="update-user-accept-reboot")
        time.sleep(15)
        self.lab.root_tty=False
        self.ui.unlock_and_login()
        self.lab.enter_root_tty(installed=True)
        self.security("boot-verify","RC3_APPROVED_OPTIONAL_REBOOT_PASS",timeout=300)
        after=self.lab.run_guest("cat /proc/sys/kernel/random/boot_id",timeout=30).strip().splitlines()[-1]
        assert before!=after,"Accepted action did not reboot"
    def cut(self,phase,marker,timeout):
        # The guest pauses itself only after an exact transaction transition
        # and os.sync(); host power-cut is then deliberately scoped to this VM.
        start=self.lab.serial.stat().st_size
        self.lab.run_guest("sh "+TOOLS_MOUNT+"/security/run-security.sh "+self.de+" "+phase+" >/dev/ttyS0 2>&1 &",timeout=60)
        self.lab.wait_serial(marker,timeout=timeout,start=start)
        self.lab.powercut()
    def live_recovery(self):
        self.lab.start("live",online=False,recovery=True)
        self.lab.wait_text(r"ayusos|nixos|instalar",timeout=180,tag="exact-live-recovery")
        self.lab.enter_root_tty(installed=False)
        # Only the known primary synthetic disk; never unlock a host device.
        command=("test \"$(lsblk -dn -o SERIAL /dev/vda)\" = ayusos-rc3-"+self.de+"-main; "
                 "test \"$(lsblk -dn -o SERIAL /dev/vdb)\" = ayusos-rc3-"+self.de+"-bak; "
                 "printf %s "+shlex.quote(DISK_PASSWORD)+" | cryptsetup open --key-file - /dev/vda2 rcvm; "
                 "test -b /dev/mapper/rcvm; echo RC3_PRIMARY_UNLOCKED")
        self.lab.run_guest(command,marker="RC3_PRIMARY_UNLOCKED",timeout=90)
    def run(self):
        self.step("manual-profile-uefi-luks2-and-first-offline-boot" if self.manual_profile else "calamares-uefi-luks2-and-first-offline-boot",self.install,fatal=True)
        if self.install_only:
            self.result["status"]="UNSIGNED EXACT INSTALLATION LAB; REMAINING RELEASE GATES PENDING"
            self.step("calamares-flatpak-first-offline-guis",self.flatpak_offline,fatal=True)
            self.lab.set_network(True);time.sleep(10)
            self.step("calamares-flatpak-removal-and-reconnect",self.flatpak_retry)
            self.shutdown()
            self.save()
            print("RC3_EXACT_CALAMARES_INSTALL_COMPONENTS",json.dumps(self.result["gates"]),flush=True)
            return
        desktop_ok=self.step("native-desktop-settings-and-user-customization",self.desktop)
        offapps=self.step("flatpak-offline-preinstall-and-gui",self.flatpak_offline)
        self.step("printing",lambda:self.app("printing","RC3_CUPS_LOCAL_ONLY_PASS"),"printing")
        self.step("scanner-virtual-and-gui",self.scanner,"scanner")
        self.step("thunderbird-first-run-spanish",self.thunderbird,"thunderbird-es")
        self.step("office-native-writer-and-pdf",self.office,"office")
        self.step("chromium-real-first-profile",self.chromium,"chromium-theme")
        self.lab.set_network(True);time.sleep(10)
        self.step("bazaar-download-visible-catalog-and-gui-app-transaction",self.bazaar,"bazaar")
        self.step("smb-authenticated-native-manager-and-copy",self.smb,"smb")
        retry_ok=self.step("flatpak-voluntary-remove-offline-failure-and-auto-reconnect",self.flatpak_retry) if offapps else False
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
        self.step("update-interruption",lambda:self.cut("cut-update","READY_RC3_UPDATE_POWER_CUT",2400),fatal=True)
        self.boot_installed(True)
        self.step("update-recovery",lambda:self.security("recover-update","RC3_UPDATE_INTERRUPTED_TRANSACTION_RECOVERED",timeout=500),fatal=True)
        self.shutdown();self.boot_installed(True)
        self.step("rollback-actual-prior-generation-boot",lambda:self.security("rollback-verify","RC3_ROLLBACK_BOOT_PASS",timeout=300),"rollback",fatal=True)
        self.marks("auto-update","pass","real signed invalid/pending/unreachable refusals, approved boot generation, cut recovery")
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
        self.save()
        if self.manual_profile:
            print("RC3_COMPONENT_MATRIX_NOT_RELEASE",json.dumps(self.result["componentEvidence"]),flush=True)
            if any(v["status"]!="component-pass" for v in self.result["componentEvidence"].values()):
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
    parser.add_argument("--report",required=True);parser.add_argument("--layout-json");parser.add_argument("--manual-profile",action="store_true");parser.add_argument("--install-only",action="store_true")
    args=parser.parse_args()
    anchors=json.loads(Path(args.layout_json).read_text()) if args.layout_json else {}
    lab=Lab(args.iso,args.desktop,args.work,args.tools_iso,args.sha256,memory=6144)
    ui=Calamares(lab,anchors)
    if args.manual_profile and args.install_only:parser.error("Choose one distinct lab mode")
    qa=QA(lab,ui,args.report,manual_profile=args.manual_profile,install_only=args.install_only)
    try:qa.run()
    finally:
        if lab.proc:
            try:lab.stop(force=True)
            except Exception:pass
        qa.save()
if __name__=="__main__":main()
