"""Native UI confirmation independent of title recognition; no ISO writing."""
import re,time,unicodedata,json
from pathlib import Path
from rc3_vm import TOOLS_MOUNT,norm
GROUPS={
 'qbit':(r'filtrar\s+torrents|filter\s+torrents|crear\s+torrent|create\s+torrent',r'tama[ñn]o\s+progreso|size\s+progress',r'semillas|seeds',r'trackers|rastreadores'),
 'writer':(r'imagen\s+iso|iso\s+image',r'memoria\s+usb|unidad\s+usb|usb\s+drive',r'\bcrear\b|\bcreate\b')
}
def matches(app,text):
    n=' '.join(''.join(c for c in unicodedata.normalize('NFKD',text.casefold()) if not unicodedata.combining(c)).split())
    return all(re.search(group,n) for group in GROUPS[app])
def offline_apps(qa):
    lab=qa.lab
    qa.app('flatpak-offline','RC3_FLATPAK_PREINSTALLED_OFFLINE_PASS')
    selector=r"""p=$(nix-store -qR /run/current-system | grep -E '/[^/]+-python3-[0-9]+\.[0-9]+\.[0-9]+$' | while read -r p; do if test -x "$p/bin/python3"; then echo "$p/bin/python3"; cat >/dev/null; break; fi; done); test -x "$p"; """
    def runtime(app,phase,marker=None,instance=None):
        if instance is not None and not re.fullmatch(r'[0-9]+',instance):raise ValueError('invalid observed instance')
        return lab.run_guest(selector+f'"$p" {TOOLS_MOUNT}/flatpak-runtime.py {lab.desktop} {app} {phase}'+(' '+instance if instance is not None else ''),timeout=45,marker=marker)
    for app in ('qbit','writer'):
        runtime(app,'absent','NATIVE_OFFLINE_FLATPAK_ABSENT')
        qa.app('start-'+app);lab.gui()
        end=time.monotonic()+120;accepted=False
        while time.monotonic()<end:
            text=lab.fulltext()
            if matches(app,text):break
            if app=='qbit' and not accepted and re.search(r'aviso legal|legal notice',norm(text)):
                lab.click_text(r'^aceptar$|^ok$',region=(.25,.25,.90,.90),timeout=30,tag='offline-qbit-accept-local-notice')
                accepted=True
            time.sleep(2)
        else:
            lab.fulltext('offline-'+app+'-ui-unrecognized')
            raise TimeoutError('Actual characteristic '+app+' user interface not observed: '+text[-1500:])
        # Verify the same exact rendered application controls in an evidence
        # screenshot, not title, app launcher, or legal notice alone.
        shown=lab.fulltext('offline-'+app+'-characteristic-ui')
        if not matches(app,shown):raise ValueError('characteristic UI no longer visible')
        proof=runtime(app,'running','NATIVE_OFFLINE_FLATPAK_RUNNING_IDENTITY')
        print('NATIVE_OFFLINE_FLATPAK_CHARACTERISTIC_UI_PASS',app,flush=True)
        receipt=[x.split('NATIVE_OFFLINE_FLATPAK_RUNNING_IDENTITY ',1)[1] for x in proof.splitlines() if x.startswith('NATIVE_OFFLINE_FLATPAK_RUNNING_IDENTITY ')]
        if len(receipt)!=1:raise ValueError('missing exact running instance receipt')
        instance=json.loads(receipt[0])['instance']
        qa.cleanup_app()
        runtime(app,'close-exact',instance=instance)
        end=time.monotonic()+30
        while True:
            try:runtime(app,'absent','NATIVE_OFFLINE_FLATPAK_ABSENT');break
            except Exception:
                if time.monotonic()>=end:raise
                time.sleep(2)
    return 'Both verified signed Flatpaks preinstalled, exact running IDs/commit prefixes, characteristic actual GUI and closed on disconnected boot'
