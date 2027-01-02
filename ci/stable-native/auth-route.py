"""Read-only diagnostics for a disposable guest. Never authorizes input."""
import json,os,pwd,re,subprocess,sys
from pathlib import Path as P

def peers(helper):
    ids=[]
    for info in (helper/'fdinfo').iterdir():
        try:
            if os.readlink(helper/'fd'/info.name)!='anon_inode:[pidfd]':continue
            m=re.search(r'^Pid:\s*(-?\d+)$',info.read_text(),re.M)
            if m:ids.append(int(m[1]))
        except FileNotFoundError:continue
    return ids

def classify(ids,agent,request):
    if not ids:return 'NO_PIDFD'
    if len(ids)!=1:return 'AMBIGUOUS'
    if ids[0]<=0:return 'EXITED'
    if ids[0]==request:return 'PKEXEC_INTERNAL'
    if ids[0]==agent:return 'DESKTOP_AGENT'
    return 'OTHER'

def session(p,sid):
    m=re.search(r'/session-([a-zA-Z0-9_]+)\.scope(?:/|$)',(p/'cgroup').read_text(),re.M)
    return ('DISPLAY' if m[1]==sid else 'OTHER') if m else 'NO_SCOPE'

def request_exact(args, target, mode, notice):
    if not str(target).startswith('/nix/store/') or args[1:2]!=[os.fsencode(target)]:return False
    if mode=='apply':
        digest=notice.get('manifestSha256','')
        return (notice.get('status')=='available' and notice.get('manualAllowed') is True
                and bool(re.fullmatch('[a-f0-9]{64}',digest))
                and args[2:]==[b'--apply',digest.encode()])
    return mode=='confirm' and notice.get('status')=='confirm-needed' and args[2:]==[b'--confirm-booted']

def inspect():
    if os.getuid()!=0 or (P('/etc/ayusos/live')).exists():raise SystemExit('ROUTE_NOT_INSTALLED')
    def output(*args):
        return subprocess.check_output(args,text=True,stderr=subprocess.DEVNULL,timeout=3).strip()
    if output('systemd-detect-virt') not in ('kvm','qemu'):raise SystemExit('ROUTE_NOT_VM')
    uid=pwd.getpwnam('rc3test').pw_uid
    sid=output('loginctl','show-user',str(uid),'-p','Display','--value')
    if not re.fullmatch('[a-zA-Z0-9_]+',sid):raise SystemExit('ROUTE_NO_SESSION')
    data=dict(line.split('=',1) for line in output('loginctl','show-session',sid,'-p','Active','-p','User','-p','Remote','-p','VTNr','-p','Type').splitlines())
    if data.get('User')!=str(uid) or data.get('Remote')!='no':raise SystemExit('ROUTE_WRONG_USER')
    vt=P('/sys/class/tty/tty0/active')
    print('AUTH_SESSION','active='+str(data.get('Active')=='yes'),'vt_match='+str(vt.exists() and vt.read_text().strip()=='tty'+data.get('VTNr','?')),'x11='+str(data.get('Type')=='x11'),flush=True)
    agents=[];helpers=[];requests=[]
    for p in P('/proc').iterdir():
        if not p.name.isdigit():continue
        try:
            exe=os.readlink(p/'exe')
            if not exe.startswith('/nix/store/'):continue
            name=P(exe).name
            if name=='polkit-agent-helper-1' and p.stat().st_uid==0:helpers.append(p)
            if name=='pkexec':requests.append(p)
            if re.fullmatch(r'\.?polkit-(gnome|kde)-authentication-agent-1(-wrapped)?',name) and p.stat().st_uid==uid:agents.append(p)
        except OSError:continue
    print('AUTH_COUNTS',len(agents),len(helpers),len(requests),flush=True)
    if len(requests)!=1:return
    req=requests[0];stat=(req/'stat').read_text().rsplit(')',1)[1].split()
    parent=P('/proc')/stat[1]
    if len(sys.argv)!=3:raise SystemExit('ROUTE_MODE_REQUIRED')
    mode,notice_path=sys.argv[1:]
    argv=(parent/'cmdline').read_bytes().split(b'\0')
    actual=(parent.stat().st_uid==uid and req.stat().st_uid==0 and b'--status' in argv and
            any(b'ayusos-stable-gui-source' in a for a in argv) and
            request_exact((req/'cmdline').read_bytes().rstrip(b'\0').split(b'\0'),
                          P('/run/current-system/sw/bin/ayusos-stable-update').resolve(),
                          mode,json.loads(P(notice_path).read_text())))
    print('AUTH_REQUEST_EXACT',bool(actual),flush=True)
    if len(helpers)==1 and len(agents)==1:
        print('AUTH_PEER',classify(peers(helpers[0]),int(agents[0].name),int(req.name)),flush=True)
    has_tty=False
    for f in (req/'fd').iterdir():
        try:has_tty |= os.readlink(f)=='/dev/tty'
        except FileNotFoundError:continue
    print('AUTH_CONTEXT','parent='+session(parent,sid),'request='+session(req,sid),'ctty='+str(stat[4]!='0'),'devtty_open='+str(has_tty),flush=True)

if __name__=='__main__':
    try:inspect()
    except Exception as exc:print('AUTH_OBSERVATION_FAILED',type(exc).__name__)
