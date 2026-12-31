#!/usr/bin/env python3
"""Targeted exact-image RC4 DEVELOPMENT integrated validation; no approval."""
import argparse, base64, hashlib, io, json, os, re, subprocess, time
from pathlib import Path
from PIL import Image, ImageChops, ImageOps, ImageStat
import cv2
import numpy as np
from rc3_vm import Lab, Calamares, TOOLS_MOUNT, PASSWORD, norm

COMMIT='53ce7e0708052729b4689f26026750c5a652d9e9'
TREE='4d89607e50c7f4b23a685efd40ad3bdf6ce8e420'
COMMON=('calamares-uefi-luks2','offline-first-boot','flatpak-default-apps','avatar-new-account','avatar-selection','avatar-persistence','hplip-native','bazaar-install','bazaar-remove')
KDE=('plasma-panel','plasma-animations')


def find_image(shot, reference, region, minimum=64, maximum=144):
    """Find exact source artwork via central pattern, avoiding circular clipping.
    No click if uncertain; confirm selection through actual AccountsService.
    """
    w,h=shot.size; left,top,right,bottom=(int(region[0]*w),int(region[1]*h),int(region[2]*w),int(region[3]*h))
    screen=np.asarray(shot.crop((left,top,right,bottom)).convert('RGB'))
    best=None
    for n in range(minimum,maximum+1,3):
        resized=reference.convert('RGB').resize((n,n),Image.Resampling.LANCZOS)
        off=int(n*.21); end=n-off
        template=np.asarray(resized.crop((off,off,end,end)))
        if template.shape[0]>=screen.shape[0] or template.shape[1]>=screen.shape[1]:continue
        res=cv2.matchTemplate(screen,template,cv2.TM_CCOEFF_NORMED)
        _,score,_,xy=cv2.minMaxLoc(res)
        if best is None or score>best[0]: best=(score,(left+xy[0]+(end-off)//2,top+xy[1]+(end-off)//2),n)
    if best is None or best[0]<.86: return None
    print('RC4_OBSERVED_IMAGE_MATCH',best,flush=True)
    return best[1]


class QA:
    def __init__(self,lab,ui,report,assets):
        self.lab,self.ui,self.report,self.assets=lab,ui,Path(report),Path(assets)
        self.de=lab.desktop
        self.result=dict(commit=COMMIT,tree=TREE,edition=self.de,isoSha256=lab.iso_sha,
          isoBytes=lab.iso.stat().st_size,status='UNSIGNED LAB REPORT; NOT RELEASE APPROVAL',
          scope='Targeted RC4 DEVELOPMENT integration; other release gates not asserted',
          gates={n:dict(status='pending') for n in COMMON+(KDE if self.de=='kde' else ())},stages={})
        self.save()
    def save(self):
        self.report.parent.mkdir(parents=True,exist_ok=True)
        self.report.write_text(json.dumps(self.result,indent=2,ensure_ascii=False)+'\n')
    def mark(self,gate,status,detail):
        self.result['gates'][gate]=dict(status=status,detail=detail);self.save()
    def step(self,gate,fn,fatal=False):
        print('RC4_GATE_BEGIN',gate,flush=True)
        try:
            detail=fn() or gate;self.mark(gate,'pass',detail);print('RC4_GATE_PASS',gate,flush=True);return True
        except BaseException as e:
            self.mark(gate,'failed',str(e)[:800]);print('RC4_GATE_FAILED',gate,str(e),flush=True)
            if self.lab.qmp:
                try:self.lab.fulltext('failure-'+gate)
                except Exception:pass
            if fatal or isinstance(e,(KeyboardInterrupt,SystemExit)):raise
            # Independent read-only checks continue, but never declare all passed.
            return False
    def app(self,phase,marker=None,timeout=300,check=True):
        return self.lab.run_guest(f'bash {TOOLS_MOUNT}/apps/rc3_apps.sh {self.de} {phase}',timeout=timeout,marker=marker,check=check)
    def target(self,phase,marker=None,timeout=180,check=True):
        return self.lab.run_guest(f'bash {TOOLS_MOUNT}/rc4-targeted.sh {self.de} {phase}',timeout=timeout,marker=marker,check=check)
    def cleanup_app(self):
        self.lab.gui();self.lab.close_gui_window();self.app('stop-app',check=False)
    def boot(self,online):
        self.lab.start('installed',online=online);self.ui.unlock_and_login();self.lab.enter_root_tty(installed=True)
    def shutdown(self): self.lab.shutdown_guest(timeout=150)
    def install(self):
        self.lab.start('live',online=True);self.ui.install();self.ui.wait_finished();self.shutdown();self.lab.verify_secondary();self.boot(False)
        text=self.lab.run_guest(f'bash {TOOLS_MOUNT}/guest-validate.sh {self.de}',timeout=300,check=False)
        if 'UEFI_LUKS2_BTRFS_FACTORY_PASS' not in text or 'GRAPHICAL_RC3TEST_LOGIN_PASS' not in text:
            raise RuntimeError('Actual encrypted UEFI installation or real graphical login absent')
        self.app('core','RC3_UEFI_LUKS2_BTRFS_IDENTITY_PASS')
        if 'FIRST_BOOT_OFFLINE_PASS' in text and 'RC3_PRODUCTION_CHANNEL_FAIL_CLOSED_PASS' in text:
            self.mark('offline-first-boot','pass','Actual NIC down before boot, authentic installed identity and no channel')
        else:self.mark('offline-first-boot','failed','Missing offline or trust marker')
        if 'BOTH_FLATPAKS_PREINSTALLED_OFFLINE_PASS' not in text:
            self.mark('flatpak-default-apps','failed','Both signed apps not independently present at first disconnected boot')
        return 'Actual Calamares, encrypted Btrfs, UEFI, untouched secondary disk, real graphical login'
    def offline_apps(self):
        self.app('flatpak-offline','RC3_FLATPAK_PREINSTALLED_OFFLINE_PASS')
        for phase,pattern in (('start-qbit',r'qbittorrent|q bittorrent'),('start-writer',r'iso image writer|escritor de imagen|imagen iso|image writer')):
            self.app(phase);self.lab.gui()
            if phase=='start-qbit':
                self.lab.wait_text(r'aviso legal|legal notice|qbittorrent|q bittorrent',tag='offline-qbit-first-window',timeout=120)
                if self.lab.find_text(r'aviso legal|legal notice'):
                    self.lab.click_text(r'^aceptar$|^ok$',region=(.25,.25,.90,.90),timeout=45,tag='offline-qbit-accept-local-notice')
            self.lab.wait_text(pattern,tag='offline-'+phase,timeout=120);self.cleanup_app()
        return 'Both actual signed Flatpaks present and opened on first disconnected installed boot'
    def initial_avatar(self):
        self.target('avatar-initial','RC4_ACTUAL_CALAMARES_NEW_ACCOUNT_AND_ACCOUNTSERVICE_DEFAULT_PASS')
        return 'Exact Rolling initial via real installed login and actual AccountsService CreateUser inherits skeleton; all original images hash-checked'
    def icon_data(self):
        text=self.target('avatar-current',timeout=120)
        m=re.search(r'^RC4_ICON_SHA ([0-9a-f]{64})$',text,re.M);b=re.search(r'^RC4_ICON_BASE64 ([A-Za-z0-9+/=]+)$',text,re.M)
        if not m or not b:raise RuntimeError('Missing actual AccountsService icon evidence')
        data=base64.b64decode(b.group(1),validate=True)
        if hashlib.sha256(data).hexdigest()!=m.group(1):raise RuntimeError('Icon bytes/hash mismatch')
        return m.group(1),data
    def avatar_selection(self):
        logo=Image.open(self.assets/'AyusOS Rolling.png')
        hacker=Image.open(self.assets/'AyusOS Hacker.png')
        if self.de=='kde':
            self.target('avatar-kcm');self.lab.gui()
            self.lab.wait_text(r'usuarios|users',tag='native-users-entrypoint',timeout=90)
            self.lab.wait_text(r'rc3\s*test',timeout=60)
            self.lab.wait_text(r'nombre|usuario|username|name',timeout=60)
            shot=self.lab.screen('native-current-avatar')
            pos=find_image(shot,logo,(.36,.09,.88,.55),64,170)
            if not pos:raise RuntimeError('Original Rolling avatar not observed in native user details; no guessed click')
            self.lab.click(*pos)
            self.lab.wait_text(r'cambiar avatar|change avatar|cambiar imagen|change picture',tag='native-gallery-open',timeout=30)
            pos=None
            for _ in range(5):
                shot=self.lab.screen('native-hacker-gallery-search')
                pos=find_image(shot,hacker,(.08,.06,.94,.92),56,130)
                if pos:break
                # Native gallery scroll; no selection until actual exact image match.
                w,h=shot.size;self.lab.qmp.cmd('input-send-event',events=[{'type':'abs','data':{'axis':'x','value':int(.65*32767)}},{'type':'abs','data':{'axis':'y','value':int(.65*32767)}}])
                for _ in range(5):
                    for down in (True,False):self.lab.qmp.cmd('input-send-event',events=[{'type':'btn','data':{'button':'wheel-down','down':down}}])
                time.sleep(2)
            if not pos:raise RuntimeError('Hacker image not identified in native gallery; no guessed click')
            self.lab.click(*pos);self.lab.screen('native-hacker-selected')
            self.lab.click_text(r'^(aplicar|apply)$',region=(.48,.65,1,1),timeout=30,tag='native-hacker-apply')
            time.sleep(2)
            text=norm(self.lab.fulltext('native-hacker-apply-result'))
            if re.search(r'autenticacion requerida|authentication required|se necesita autenticacion|authenticate',text) and re.search(r'contrasena|password',text):self.lab.type_text(PASSWORD);self.lab.key('ret');time.sleep(3)
        else:
            # Xfce has no Plasma gallery KCM; use the actual logged-in account's service.
            self.target('avatar-select-xfce')
        sha,data=self.icon_data()
        actual=Image.open(io.BytesIO(data)).convert('RGBA');ref=hacker.convert('RGBA').resize(actual.size,Image.Resampling.LANCZOS)
        if actual.width>926 or actual.height>917 or min(actual.size)<200:raise RuntimeError('Unexpected stored icon size')
        means=ImageStat.Stat(ImageChops.difference(actual,ref)).mean
        if max(means)>8:raise RuntimeError('Actual account image not matching Hacker pixels: '+repr(means))
        self.avatar_sha=sha
        self.target('avatar-reregister');assert self.icon_data()[0]==sha,'Re-registration replaced custom avatar'
        if self.de=='kde':self.lab.gui();self.lab.close_gui_window()
        return ('Actual native KDE avatar gallery click + Apply, image matches original after Qt scaling' if self.de=='kde' else 'Actual Xfce account service selection (no Plasma gallery)')+'; user choice survives re-registration'
    def avatar_persist(self):
        if not hasattr(self,'avatar_sha'):raise RuntimeError('Selection was not proved')
        assert self.icon_data()[0]==self.avatar_sha,'Custom avatar changed on reboot'
        return 'Exact selected account image remains byte-identical after real clean reboot/login'
    def hp(self):
        self.target('hplip-entry','RC4_HP_REAL_ENTRY_PACKAGE_PASS');self.lab.gui()
        self.lab.key('alt-f2' if self.de=='kde' else 'alt-f3');time.sleep(2)
        self.lab.type_text('HP')
        # Prior exact KDE result: HP Device Manager is a real registered entry
        # beneath hp-uiscan. Crop search-results region below the input, where
        # the full-text OCR previously succeeded but no coordinate was returned.
        try:found=self.lab.wait_text(r'hp device manager|gestor de dispositivos hp',region=(.28,.045,.78,.40),tag='hp-native-launcher-result',timeout=35)
        except TimeoutError:
            # The prior real KRunner screenshot shows hp-uiscan selected as
            # first result and exact HP Device Manager second. If this list
            # is observed again at its real geometry, navigate one row down.
            shot=self.lab.screen('hp-native-fallback-result-order')
            observed=norm(self.lab.fulltext())
            first=self.lab.find_text(r'hp-uiscan',shot,region=(.30,.025,.78,.085))
            if self.de=='kde' and shot.size==(1280,800) and first and re.search(r'hp-uiscan.*hp device manager',observed,re.S):
                self.lab.key('down');self.lab.screen('hp-native-second-result-focused');self.lab.key('ret');found=None
            else:
                self.lab.key('ctrl-a');self.lab.type_text('HP Device Manager');time.sleep(2)
                found=self.lab.wait_text(r'hp device manager|gestor de dispositivos hp',region=(.28,.045,.78,.40),tag='hp-native-exact-launcher-result',timeout=35)
        if found is not None:
            if not found.w:raise RuntimeError('No click target for actual HP application finder result')
            self.lab.click(*found.center)
        time.sleep(2)
        self.lab.wait_text(r'no installed|no hp devices|setup device|no hay dispositivos hp|configurar dispositivo|dispositivos hp',tag='hp-native-window',timeout=120)
        self.lab.screen('hp-native-real-gui-before-process-check')
        self.target('hplip-running','RC4_HP_NATIVE_ENTRY_OPEN_PASS');self.lab.screen('hp-native-observed-process-window')
        self.lab.close_gui_window()
        return 'Actual native graphical HP application finder entry opens and remains running; no proprietary plugin, CUPS/SANE payload; no physical HP device tested'
    def panel(self):
        self.app('desktop','RC3_PLASMA_DOLPHIN_NATIVE_DEFAULTS_PASS');self.lab.gui();self.lab.screen('kde-native-panel-default')
        try:
            self.target('plasma-panel-dialog');self.lab.wait_text(r'solo mini(?:.*aplicaciones)?|applets only',tag='native-panel-applets-only-ui',timeout=45)
        finally:
            self.lab.key('esc');self.target('plasma-panel-close',check=False)
        # Real panel scripting API also verifies the native default state, not config text alone.
        return 'Actual Plasma panel state 44px fill, nonfloating panel/floating applets; native screenshot'
    def animations(self):
        self.target('animations-kcm');self.lab.gui()
        self.lab.wait_text(r'animaciones|animations',tag='native-animation-settings',timeout=90)
        lamp=self.lab.wait_text(r'l.mpara m.gica|magic lamp',region=(.20,.12,.98,.90),tag='native-magiclamp-row',timeout=45)
        shot=self.lab.screen('native-magiclamp-gear')
        if not lamp.w:raise RuntimeError('No verified Magic Lamp row coordinates')
        # Same proven native control sequence used by the earlier exact KWin
        # desktop test: focus observed combo then its Configure button.
        self.lab.click(*lamp.center);self.lab.key('esc');self.lab.key('tab');self.lab.key('spc')
        try:self.lab.wait_text(r'100\s+milisegundos|100\s+milliseconds',tag='native-magiclamp-100ms-dialog',timeout=25)
        except TimeoutError:
            # Unmaximized earlier exact 1280x800 window, verified observed row;
            # no changes on this read-only settings dialog.
            if shot.size!=(1280,800) or not 320<=lamp.center[1]<=500:raise
            self.lab.click(1069,lamp.center[1]);self.lab.wait_text(r'100\s+milisegundos|100\s+milliseconds',tag='native-magiclamp-100ms-dialog',timeout=40)
        self.lab.key('esc');self.lab.close_gui_window()
        # The VM may have software rendering. No forcing environment or fake
        # runtime: report active runtime failure separately from visible prefs.
        text=self.target('kwin-effects',check=False)
        runtime='actual KWin Magic Lamp/Scale loaded' if self.lab.last_guest_rc==0 and 'RC4_ACTIVE_KWIN_EFFECTS_PASS' in text else 'native 100 ms GUI verified; active compositor effects unavailable/unverified in VM'
        if self.lab.last_guest_rc!=0:raise RuntimeError(runtime)
        return 'Actual native 100 ms dialog and '+runtime+'; default Scale 150/0.8 and global 0.5x checked by desktop probe'
    def bazaar_label(self,label,tag):
        self.lab.wait_text(r'^calculadora$|^calculator$',region=(.18,.05,.70,.23),timeout=45)
        self.lab.wait_text(r'gnome',region=(.18,.10,.72,.28),timeout=45)
        shot=self.lab.screen(tag)
        matches=self.lab.find_text(r'^'+label+r'$',shot,region=(.65,.07,.87,.24))
        if matches:return matches[0].center
        if shot.size!=(1280,800):raise RuntimeError('Unknown Bazaar action geometry')
        box=((945,112,1021,138) if self.de=='kde' else (915,112,991,138)) if label=='instalar' else ((925,112,986,138) if self.de=='kde' else (895,112,956,138))
        crop=ImageOps.autocontrast(shot.crop(box).convert('L')).resize(((box[2]-box[0])*4,(box[3]-box[1])*4))
        path=self.lab.work/'bazaar-header-label.png';crop.save(path)
        observed=subprocess.run(['tesseract',str(path),'stdout','-l','spa+eng','--psm','7'],capture_output=True,text=True,check=True).stdout
        if norm(observed).strip('| ')!=label:raise RuntimeError('Exact top-right Bazaar action not verified: '+norm(observed))
        return ((box[0]+box[2])//2,(box[1]+box[3])//2)
    def wait_bazaar_action(self,pattern,tag,timeout):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            if self.lab.find_text(pattern,region=(.65,.07,.92,.25)):
                self.lab.fulltext(tag);return
            # Tiny nonclick input prevents the synthetic guest's idle locker
            # while the genuine GUI installation is downloading.
            self.lab.qmp.cmd('input-send-event',events=[{'type':'abs','data':{'axis':'x','value':int(.95*32767)}},{'type':'abs','data':{'axis':'y','value':int((.92+.001*(int(time.monotonic())%2))*32767)}}])
            time.sleep(5)
        self.lab.fulltext(tag+'-timeout')
        raise RuntimeError('Actual Bazaar action not observed within bounded wait')
    def wake_gui(self):
        self.lab.gui()
        # Keep actual session active using harmless physical mouse movements
        # and Shift. If the desktop locker is visibly present, unlock only the
        # known synthetic account. Do not change the OS idle policy.
        for i in range(6):
            self.lab.qmp.cmd('input-send-event',events=[{'type':'abs','data':{'axis':'x','value':300 if i%2 else 600}},{'type':'abs','data':{'axis':'y','value':300}}])
            self.lab.key('shift');time.sleep(2)
            observed=norm(self.lab.fulltext('native-desktop-wake'))
            if not observed or 'display output is not active' in observed:continue
            if re.search(r'desbloquear|unlock|contrasena|password',observed) and re.search(r'rc3\s*test',observed):
                self.lab.type_text(PASSWORD);self.lab.key('ret');time.sleep(3);continue
            return
        raise RuntimeError('Graphical output did not become active; no GUI action assumed')

    def await_bazaar_service(self):
        # A previous Xfce attempt allowed DPMS to black out during a 5-minute
        # wait. Poll the genuine provisioning marker without abandoning GUI.
        for _ in range(150):
            probe=self.lab.run_guest('test -f /var/lib/ayusos/bazaar-installed',timeout=30,check=False)
            if self.lab.last_guest_rc==0:return
            self.lab.qmp.cmd('input-send-event',events=[{'type':'abs','data':{'axis':'x','value':300 if _%2 else 600}},{'type':'abs','data':{'axis':'y','value':300}}])
            self.lab.key('shift');time.sleep(10)
        raise RuntimeError('Signed Bazaar provisioning marker not present within bound')

    def bazaar_open_calculator(self):
        self.await_bazaar_service()
        self.app('bazaar-check','RC3_BAZAAR_INSTALLED_PASS')
        self.wake_gui();self.app('start-bazaar');self.lab.gui();self.wake_gui()
        # Catalog content is dynamic (trending cards instead of categories).
        # Wait for the observed navigation controls, not changing page copy.
        self.lab.wait_text(r'biblioteca|library',tag='bazaar-library-navigation-visible',timeout=180)
        self.lab.click_text(r'^buscar$|^search$',region=(0,0,1,.25),timeout=60,tag='bazaar-real-search-tab')
        time.sleep(2);self.lab.fulltext('bazaar-search-tab-opened')
        # After clicking Search, focus the actual placeholder if visible. A
        # desktop shortcut serves only to focus Search, not to submit anything.
        hits=self.lab.find_text(r'buscar aplicaciones|search applications|buscar en|search for',region=(.10,.02,.99,.55))
        if hits:self.lab.click(*hits[0].center)
        else:self.lab.key('ctrl-f')
        time.sleep(.5);self.lab.key('ctrl-a');self.lab.type_text('GNOME Calculator');self.lab.key('ret')
        time.sleep(3);self.lab.fulltext('bazaar-query-submitted')
        self.lab.wait_text(r'calculadora|calculator',tag='bazaar-calculator-search',timeout=100)
        exact=self.lab.find_text(r'^calculadora$|^calculator$',region=(.13,.37,.31,.47))
        if not exact:exact=self.lab.find_text(r'^calculadora$|^calculator$',region=(.10,.17,.98,.95))
        if not exact:raise RuntimeError('No verified exact Calculator result')
        self.lab.click(*exact[0].center)
        return 'Exact Calculator details observed in native Bazar'

    def bazaar_install(self):
        self.app('bazaar-calc-removed','RC3_BAZAAR_GUI_CALCULATOR_REMOVED_PASS')
        self.bazaar_open_calculator()
        xy=self.bazaar_label('instalar','bazaar-exact-install-button');self.lab.click(*xy);time.sleep(8)
        text=norm(self.lab.fulltext('bazaar-install-action'))
        if re.search(r'autenticacion requerida|authentication required|se necesita autenticacion|authenticate',text) and re.search(r'contrasena|password',text):self.lab.type_text(PASSWORD);self.lab.key('ret')
        # Poll the actual app state on the still-active graphical session;
        # no VT switch or alternate install path. Verify visible Open too.
        for _ in range(75):
            probe=self.app('bazaar-calc-installed',check=False,timeout=30)
            if self.lab.last_guest_rc==0 and 'RC3_BAZAAR_GUI_CALCULATOR_INSTALLED_PASS' in probe:break
            time.sleep(8)
        else:raise RuntimeError('Actual Calculator not installed after visible Bazar action')
        self.wait_bazaar_action(r'^abrir$|^open$|desinstalar','bazaar-installed-visible',90)
        self.app('bazaar-calc-installed','RC3_BAZAAR_GUI_CALCULATOR_INSTALLED_PASS')
        self.lab.gui()
        return 'Actual Bazar exact Calculator GUI installation, Flatpak installed from Flathub; not CLI install'
    def bazaar_remove(self):
        self.lab.wait_text(r'^calculadora$|^calculator$',region=(.18,.05,.70,.23),timeout=30)
        if self.lab.find_text(r'^desinstalar$|^uninstall$'):
            self.lab.click_text(r'^desinstalar$|^uninstall$',timeout=30,tag='bazaar-visible-uninstall-label')
        else:
            # Exact installed detail in prior real KDE screenshot: red trash
            # 83 px right of the individually verified Open label. This UI
            # version removes directly without a confirmation dialog.
            xy=self.bazaar_label('abrir','bazaar-installed-open-label');self.lab.click(xy[0]+83,xy[1])
        self.lab.screen('bazaar-after-real-remove-action')
        confirmation=r'eliminar calculadora|desinstalar calculadora|quitar calculadora|remove calculator|uninstall calculator'
        for i in range(45):
            # Explicit checks both scopes; GUI can remove directly. Do not
            # assume a confirmation dialog that is absent from the actual UI.
            probe=self.app('bazaar-calc-removed',timeout=30,check=False)
            if self.lab.last_guest_rc==0 and 'RC3_BAZAAR_GUI_CALCULATOR_REMOVED_PASS' in probe:break
            shot=self.lab.screen()
            if self.lab.find_text(confirmation,shot):
                self.lab.click_text(r'^quitar$|^eliminar$|^desinstalar$|^remove$|^uninstall$',timeout=25,tag='bazaar-actual-exact-remove-confirmation')
            elif i==0 and self.lab.find_text(r'^desinstalar$|^uninstall$',shot,region=(.45,.02,.98,.85)):
                self.lab.click_text(r'^desinstalar$|^uninstall$',region=(.45,.02,.98,.85),timeout=25,tag='bazaar-native-uninstall-menu')
            self.lab.key('shift');time.sleep(5)
        else:raise RuntimeError('Calculator remains installed after real Bazar removal action')
        self.bazaar_label('instalar','bazaar-calculator-removed')
        self.app('bazaar-calc-removed','RC3_BAZAAR_GUI_CALCULATOR_REMOVED_PASS');self.app('stop-app')
        return 'Actual Bazar GUI removal of exact Calculator; verified absent both scopes with successful lists and explicit info rc; native Install visible again'

    def bazaar_remove_only(self):
        # Prior exact KDE GUI installation already verified in run53021184136.
        # Prepare fresh disposable guest with signed Flatpak solely as test
        # fixture, not as evidence of user-facing install. No unrelated packages.
        self.await_bazaar_service()
        self.app('bazaar-calc-removed','RC3_BAZAAR_GUI_CALCULATOR_REMOVED_PASS')
        self.lab.run_guest('flatpak install --system --noninteractive --assumeyes flathub org.gnome.Calculator',timeout=300)
        self.app('bazaar-calc-installed','RC3_BAZAAR_GUI_CALCULATOR_INSTALLED_PASS')
        print('RC4_REMOVAL_FIXTURE_ONLY_PREPARED_SIGNED_CALCULATOR',flush=True)
        self.bazaar_open_calculator()
        return self.bazaar_remove()

    def run_all(self):
        self.step('calamares-uefi-luks2',self.install,fatal=True)
        self.step('flatpak-default-apps',self.offline_apps)
        self.lab.gui()
        self.step('avatar-new-account',self.initial_avatar)
        self.step('avatar-selection',self.avatar_selection)
        self.step('hplip-native',self.hp)
        if self.de=='kde':
            self.step('plasma-panel',self.panel)
            self.step('plasma-animations',self.animations)
            # Modify synthetic user preferences only after default animation GUI is checked.
            try:self.app('desktop-customize','RC3_SYNTHETIC_USER_DESKTOP_PREFERENCES_SET')
            except Exception as e:self.mark('plasma-panel','failed','Could not apply native customization: '+str(e)[:400])
        self.shutdown();self.boot(True);self.lab.gui()
        self.step('avatar-persistence',self.avatar_persist)
        if self.de=='kde':
            # Part of panel gate, overwrites PASS only on actual persistence failure.
            self.app('desktop-persist','RC3_DESKTOP_USER_PREFERENCES_PERSIST_PASS',check=False)
            if self.lab.last_guest_rc!=0:self.mark('plasma-panel','failed','Native user panel customization did not survive reboot')
            elif self.result['gates']['plasma-panel']['status']=='pass':self.mark('plasma-panel','pass','Native default state, customized user preference survived real reboot')
        if self.step('bazaar-install',self.bazaar_install):self.step('bazaar-remove',self.bazaar_remove)
        self.shutdown();self.lab.verify_secondary();self.save()
        print('RC4_TARGETED_MATRIX',json.dumps(self.result['gates']),flush=True)
        if any(v['status']!='pass' for v in self.result['gates'].values()):raise RuntimeError('Targeted integrated QA has failed/pending gates; no release approval')

    def run(self):
        targets=('hplip-native','bazaar-remove') if self.de=='kde' else ('bazaar-install','bazaar-remove')
        self.result['scope']='Final remaining gates only; previous exact evidence covers all other requested UI/configuration/boot checks, except GPU-active KWin effect unverified'
        for gate in self.result['gates']:
            if gate not in targets:self.mark(gate,'not-targeted','Not repeated in final narrow follow-up')
        print('RC4_TARGET_SETUP_BEGIN',flush=True)
        # Supported online installation of same exact ISO, solely to construct
        # a disposable guest. Previous CI disks are gone. No rebuild or policy change.
        self.lab.start('live',online=True);self.ui.install();self.ui.wait_finished();self.shutdown();self.lab.verify_secondary()
        self.boot(True);self.lab.gui();self.app('core','RC3_UEFI_LUKS2_BTRFS_IDENTITY_PASS')
        print('RC4_TARGET_SETUP_DONE',flush=True)
        if self.de=='kde':
            self.step('hplip-native',self.hp)
            self.lab.key('esc')  # dismiss any remaining synthetic app finder
            self.step('bazaar-remove',self.bazaar_remove_only)
        else:
            if self.step('bazaar-install',self.bazaar_install):self.step('bazaar-remove',self.bazaar_remove)
        self.shutdown();self.lab.verify_secondary();self.save()
        print('RC4_TARGETED_MATRIX',json.dumps(self.result['gates']),flush=True)
        if any(self.result['gates'][g]['status']!='pass' for g in targets):raise RuntimeError('Final focused RC4 gate failed/unverified; no release approval')


def main():
    p=argparse.ArgumentParser();p.add_argument('--iso',required=True);p.add_argument('--sha256',required=True);p.add_argument('--desktop',choices=('kde','xfce'),required=True);p.add_argument('--tools-iso',required=True);p.add_argument('--work',required=True);p.add_argument('--report',required=True);p.add_argument('--assets',required=True);a=p.parse_args()
    lab=Lab(a.iso,a.desktop,a.work,a.tools_iso,a.sha256,memory=6144)
    qa=QA(lab,Calamares(lab),a.report,a.assets)
    try:qa.run()
    finally:
        if lab.proc:
            try:lab.stop(force=True)
            except Exception:pass
        qa.save()
if __name__=='__main__':main()

