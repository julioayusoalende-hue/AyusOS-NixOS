"""Actual offline Flatpak identity, only exact disposable installed VM."""
import json,os,subprocess,re,sys,pwd
from pathlib import Path
ID={'qbit':'org.qbittorrent.qBittorrent','writer':'org.kde.isoimagewriter'}
def rows(raw):
    # Flatpak v1.18.6 prints no bytes when no instances. JSON schema in
    # flatpak-table-printer.c uses normalized English Column titles.
    if not raw.strip():return []
    data=json.loads(raw)
    if type(data) is not list or any(type(r) is not dict for r in data):
        raise ValueError('invalid flatpak ps')
    return data
def identity(data,app,commit,uid,process_uid):
    match=[r for r in data if r.get('application')==app]
    if len(match)!=1:raise ValueError('expected one actual app instance')
    r=match[0]
    for k in ('instance','pid','child-pid'):
        if type(r.get(k)) is not str or not re.fullmatch(r'[0-9]+',r[k]) or int(r[k])<=0:
            raise ValueError('invalid actual instance '+k)
    # v1.18.6 truncates commit column to 12 hex chars even in JSON. Compare
    # actual expected installed commit prefix; full installed commit remains
    # separately verified by verify_app, not claimed as runtime full hash.
    if not re.fullmatch(r'[0-9a-f]{64}',commit) or r.get('commit')!=commit[:12]:
        raise ValueError('running instance commit prefix differs')
    for k in ('pid','child-pid'):
        if process_uid(int(r[k]))!=uid:raise ValueError('unexpected process owner')
    return {k:r[k] for k in ('application','instance','pid','child-pid','commit')}
def run(*a,**kw):return subprocess.run(a,check=True,capture_output=True,text=True,**kw).stdout
def main():
    edition,appkey,phase,*extra=sys.argv[1:]
    if edition not in ('kde','xfce') or appkey not in ID or phase not in ('absent','running','close-exact'):
        raise ValueError('bad fixture command')
    if os.getuid()!=0 or Path('/etc/ayusos/live').exists() or run('systemd-detect-virt').strip() not in ('kvm','qemu'):
        raise ValueError('fixture guard')
    for disk,kind in [('vda','main'),('vdb','bak')]:
        p=Path('/dev/disk/by-id')/f'virtio-ayusos-rc3-{edition}-{kind}'
        if p.resolve(strict=True)!=Path('/dev')/disk:raise ValueError('fixture disks')
    if 'ro' not in run('findmnt','-no','OPTIONS','/mnt/guest').strip().split(','):
        raise ValueError('fixture tools mount')
    for v in ('-4','-6'):
        if run('ip',v,'route','show','default').strip():raise ValueError('offline route present')
    for nic in Path('/sys/class/net').iterdir():
        if nic.name=='lo':continue
        try:c=(nic/'carrier').read_text().strip()
        except OSError:
            if (nic/'operstate').read_text().strip() not in ('down','lowerlayerdown'):
                raise ValueError('offline link unavailable')
        else:
            if c!='0':raise ValueError('offline link up')
    user=pwd.getpwnam('rc3test');uid=user.pw_uid
    if user.pw_dir!='/home/rc3test':raise ValueError('fixture account')
    def as_user(*a):
        return run('runuser','-u',user.pw_name,'--','env','LC_ALL=C',f'HOME={user.pw_dir}',f'XDG_RUNTIME_DIR=/run/user/{uid}',f'DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{uid}/bus',*a)
    app=ID[appkey]
    if phase=='close-exact':
        if len(extra)!=1 or not re.fullmatch(r'[0-9]+',extra[0]):raise ValueError('bad exact instance')
    elif extra:raise ValueError('unexpected argument')
    data=rows(as_user('flatpak','ps','--json','--columns=application,instance,pid,child-pid,commit'))
    if phase=='close-exact':
        found=[r for r in data if r.get('application')==app]
        if not found:
            print('NATIVE_OFFLINE_FLATPAK_ALREADY_ABSENT',app)
            return
        if len(found)!=1 or found[0].get('instance')!=extra[0]:
            raise ValueError('refuse close of unexpected instance')
        # After graceful window and launcher stop, qBittorrent may remain
        # in tray. Only kill the exact previously observed instance through
        # Flatpak's own user harness. No broad pkill or other app intervention.
        as_user('flatpak','kill',extra[0])
        print('NATIVE_OFFLINE_FLATPAK_EXACT_INSTANCE_STOP_REQUESTED',app,extra[0])
        return
    if phase=='absent':
        if any(r.get('application')==app for r in data):raise ValueError('preexisting or unclosed exact app')
        print('NATIVE_OFFLINE_FLATPAK_ABSENT',app)
        return
    if as_user('systemctl','--user','is-active','rc3-app.service').strip()!='active':
        raise ValueError('launcher unit not active')
    commit=run('flatpak','info','--system','--show-commit',app).strip()
    def process_uid(pid):
        raw=Path(f'/proc/{pid}/status').read_text()
        match=re.search(r'^Uid:\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)$',raw,re.M)
        if not match or len(set(match.groups()[:2]))!=1:raise ValueError('bad actual uid')
        return int(match.group(1))
    proof=identity(data,app,commit,uid,process_uid)
    print('NATIVE_OFFLINE_FLATPAK_RUNNING_IDENTITY',json.dumps(proof,sort_keys=True))
if __name__=='__main__':main()
