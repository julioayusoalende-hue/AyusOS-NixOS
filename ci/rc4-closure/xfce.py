# Real native Xfce closure; test user's autologin is not Calamares.
import csv, datetime, pathlib, re, shlex, struct, subprocess, time, unicodedata
failures=[]
uid=1000
client.start()
client.wait_for_x()
client.wait_until_succeeds("test -S /run/user/1000/bus")
client.succeed("grep -qx 'AYUSOS_RELEASE=RC4-DEVELOPMENT' /etc/os-release || grep -qx 'AYUSOS_RELEASE=\"RC4-DEVELOPMENT\"' /etc/os-release")
# Find actual UID-owned executable, not process-name truncation or arbitrary env.
probe="""import os
for p in os.listdir('/proc'):
 if not p.isdigit(): continue
 try:
  if os.stat('/proc/'+p).st_uid != 1000: continue
  exe=os.readlink('/proc/'+p+'/exe')
  if not exe.startswith('/nix/store/') or 'xfce4-panel' not in exe: continue
  ev=dict(x.split(b'=',1) for x in open('/proc/'+p+'/environ','rb').read().split(b'\\0') if b'=' in x)
  if b'DISPLAY' not in ev: continue
  import shlex
  print(' '.join(shlex.quote(x.decode()) for k,v in ev.items() if k in (b'DISPLAY',b'XAUTHORITY',b'XDG_SESSION_TYPE') for x in [k+b'='+v]))
  break
 except (OSError,ValueError): continue
else: raise SystemExit('No UID-owned real xfce4-panel executable with display')
"""
env=client.succeed("python3 -c "+shlex.quote(probe)).strip()
print("RC4_XFCE_REAL_UID_DISPLAY_PROCESS_PASS")
def user(cmd):
    return client.succeed("runuser -u rc3test -- env HOME=/home/rc3test XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus "+env+" bash -c "+shlex.quote(cmd))
def norm(s):return "".join(c for c in unicodedata.normalize("NFKD",s.lower()) if not unicodedata.combining(c))
def click_label(label,tag,region=(0,0,1,1),seconds=60):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        client.screenshot(tag)
        p=pathlib.Path(client.out_dir)/(tag+".png")
        w,h=struct.unpack(">II",p.read_bytes()[16:24])
        o=subprocess.check_output(["tesseract",str(p),"-","--psm","11","tsv"],text=True)
        for r in csv.DictReader(o.splitlines(),delimiter="\t"):
            if not re.fullmatch(label,norm(r["text"]),re.I):continue
            x=int(r["left"])+int(r["width"])//2;y=int(r["top"])+int(r["height"])//2
            if region[0]*w<=x<=region[2]*w and region[1]*h<=y<=region[3]*h:
                user(f"xdotool mousemove {x} {y} click 1");time.sleep(1);return
        time.sleep(2)
    raise RuntimeError("No exact verified GUI target: "+label)
def wait(pattern,tag,seconds=60):
    try:client.wait_for_text(pattern,timeout=datetime.timedelta(seconds=seconds))
    finally:client.screenshot(tag)
def gate(name,fn):
    try:fn();print("RC4_CLOSURE_PASS",name)
    except Exception as e: print("RC4_CLOSURE_FAIL",name,str(e));failures.append(name);client.screenshot("failure-"+name)
def avatar():
    root="/run/current-system/sw/share/plasma/avatars"
    service="org.freedesktop.Accounts";path="/org/freedesktop/Accounts/User1000"
    prop=f"busctl --json=short get-property {service} {path} {service}.User IconFile | python3 -c 'import json,sys;d=json.load(sys.stdin)[\"data\"];print(d[0] if isinstance(d,list) else d)'"
    client.wait_until_succeeds("test -f /home/rc3test/.local/state/ayusos/avatar-initial-v1")
    client.succeed(f"cmp \"$({prop})\" '{root}/AyusOS Rolling.png'; cmp /etc/skel/.face '{root}/AyusOS Rolling.png'")
    client.succeed(f"printf '%s  %s\\n' 6dc510fb95a2e9ced4d7985ffb01c9e000f3434e689b84fc023fbefabb2d6c3c '{root}/AyusOS Rolling.png' 2f761bfd2d141725d160c658a0d2d2f8d6e0ca1bd3afa0b8f26fd7d629366fb3 '{root}/AyusOS Hacker.png' 1debabc2f1a974d66cb229430118036c46ac640de131d5811c65b45f61ecc709 '{root}/AyusOS Blason.png' | sha256sum -c")
    client.succeed(f"busctl call {service} /org/freedesktop/Accounts {service} CreateUser ssi rc4new 'RC4 New' 0; cmp /home/rc4new/.face /etc/skel/.face")
    user(f"busctl call {service} {path} {service}.User SetIconFile s '{root}/AyusOS Hacker.png'")
    client.succeed(f"cmp \"$({prop})\" '{root}/AyusOS Hacker.png'")
    user("ayusos-register-avatar")
    client.succeed(f"cmp \"$({prop})\" '{root}/AyusOS Hacker.png'")
    print("RC4_CLOSURE_AVATAR_DEFAULT_CREATEUSER_HACKER_PRESERVED_PASS")
def hp():
    entry=client.succeed("grep -l '^Exec=.*hp-toolbox' /run/current-system/sw/share/applications/*.desktop").strip()
    assert len(entry.splitlines())==1 and entry.endswith(".desktop")
    client.succeed("entry=$(readlink -f "+shlex.quote(entry)+"); hp=$(dirname \"$(dirname \"$(dirname \"$entry\")\")\"); test -x \"$hp/bin/hp-toolbox\"; test -x \"$hp/lib/cups/backend/hp\"; test -n \"$(find \"$hp/lib/sane\" -name 'libsane-hpaio.so*' -print -quit)\"; test ! -f \"$hp/share/hplip/plugin.spec\"")
    user("gio launch "+shlex.quote(entry))
    wait(r"(?i)hp device manager|hp device|no installed|setup device|dispositivos hp","hp-native",100)
    client.succeed("pgrep -u rc3test -f hp-toolbox")
    user("xdotool key alt+F4")
gate("avatar",avatar)
gate("hp",hp)
def provision():
    client.wait_until_succeeds("ip route show default | grep -q 'dev qa0'",timeout=datetime.timedelta(seconds=60))
    client.wait_until_succeeds("curl -fsI --max-time 10 https://dl.flathub.org/repo/summary >/dev/null",timeout=datetime.timedelta(seconds=60))
    client.succeed("systemctl start --no-block ayusos-bazaar.service ayusos-default-flatpaks.service")
    client.wait_until_succeeds("test -f /var/lib/ayusos/bazaar-installed && test -f /var/lib/ayusos/default-flatpaks-installed",timeout=datetime.timedelta(minutes=20))
    for app in ("io.github.kolunmi.Bazaar","org.qbittorrent.qBittorrent","org.kde.isoimagewriter"):
        client.succeed("test \"$(flatpak info --system --show-origin "+app+")\" = flathub")
    client.succeed("flatpak remotes --system --columns=name,url,options | awk '$1==\"flathub\" && $0 !~ /no-gpg-verify/{ok=1} END{exit !ok}'")
def launch(app):
    user("systemctl --user stop qa-app.service 2>/dev/null || true; systemd-run --user --collect --unit qa-app flatpak run --system "+app)
def close():
    user("systemctl --user stop qa-app.service")
def flatpaks():
    launch("org.qbittorrent.qBittorrent")
    wait(r"(?i)aviso legal|legal notice","qbittorrent-real-first-notice",100)
    click_label(r"aceptar|ok","qbittorrent-accept-notice",(.40,.35,.85,.85))
    wait(r"(?i)qbittorrent|q bittorrent|transferencias","qbittorrent-main",100);close()
    launch("org.kde.isoimagewriter")
    wait(r"(?i)iso image writer|escritor de imagen|imagen iso|image writer","iso-image-writer-main",120);close()
def bazaar():
    launch("io.github.kolunmi.Bazaar")
    # Wait for actual controls, not just splash window title.
    wait(r"(?i)explorar.*biblioteca|biblioteca|buscar","bazaar-ready",120)
    click_label(r"buscar|search","bazaar-search-tab",(0,0,1,.15),60)
    wait(r"(?i)buscar aplicaciones|search applications","bazaar-search-field",60)
    user("xdotool type --clearmodifiers 'GNOME Calculator'")
    user("xdotool key Return")
    wait(r"(?i)calculadora|calculator","bazaar-real-search",100)
    click_label(r"calculadora|calculator","bazaar-calculator-verified",(0,.15,1,.95),60)
    wait(r"(?i)gnome","bazaar-calculator-detail",60)
    click_label(r"instalar|install","bazaar-exact-install",(.60,.05,.96,.30),60)
    client.wait_until_succeeds("flatpak info --system org.gnome.Calculator || runuser -u rc3test -- flatpak info --user org.gnome.Calculator",timeout=datetime.timedelta(minutes=10))
    client.succeed("test \"$(flatpak info --system --show-origin org.gnome.Calculator 2>/dev/null || runuser -u rc3test -- flatpak info --user --show-origin org.gnome.Calculator)\" = flathub")
    wait(r"(?i)abrir|open","bazaar-calculator-installed",60)
    print("RC4_CLOSURE_BAZAAR_GUI_INSTALL_PASS")
    # Actual dropdown adjacent to observed Abrir; use exact Uninstall action.
    # Search for visible Desinstalar first; if only dropdown, screenshot and verify geometry.
    client.screenshot("bazaar-installed-control")
    p=pathlib.Path(client.out_dir)/"bazaar-installed-control.png"
    w,h=struct.unpack(">II",p.read_bytes()[16:24]);o=subprocess.check_output(["tesseract",str(p),"-","--psm","11","tsv"],text=True)
    words=list(csv.DictReader(o.splitlines(),delimiter="\t"))
    opens=[r for r in words if norm(r["text"]) in ("abrir","open") and int(r["left"])>.6*w and int(r["top"])<.3*h]
    assert len(opens)==1, "Unique native Abrir label absent"
    r=opens[0];x=int(r["left"])+int(r["width"])+55;y=int(r["top"])+int(r["height"])//2
    assert x < w*.98
    user(f"xdotool mousemove {x} {y} click 1")
    click_label(r"desinstalar|uninstall|eliminar|remove","bazaar-exact-uninstall",(.50,.03,1,.8),40)
    wait(r"(?i)(eliminar|desinstalar|quitar|remove|uninstall).*calculadora|(eliminar|desinstalar|quitar|remove|uninstall).*calculator","bazaar-confirm-remove",40)
    click_label(r"eliminar|desinstalar|quitar|remove|uninstall","bazaar-confirm-action",(.25,.25,.85,.85),40)
    client.wait_until_succeeds("! flatpak info --system org.gnome.Calculator >/dev/null 2>&1 && ! runuser -u rc3test -- flatpak info --user org.gnome.Calculator >/dev/null 2>&1",timeout=datetime.timedelta(minutes=5))
    print("RC4_CLOSURE_BAZAAR_GUI_REMOVE_PASS");close()
gate("signed-provisioning",provision)
if "signed-provisioning" not in failures:
    gate("actual-flatpak-gui",flatpaks);gate("bazaar-gui-install-remove",bazaar)
else:failures.extend(["actual-flatpak-gui","bazaar-gui-install-remove"])
print("RC4_CLOSURE_FAILURES",failures)
assert not failures,failures
