"""Read-only diagnostics for a disposable guest. Never authorizes input."""
import os,pwd,re,subprocess,sys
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
