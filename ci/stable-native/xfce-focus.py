"""Read-only XFCE/X11 authentication guard, disposable guest only."""
import ctypes as c
import hashlib,json,os,pathlib,pwd,re,subprocess,sys
P=pathlib.Path

def need(value,reason):
    if not value:raise SystemExit('AUTH_GUARD_'+reason)

def check_request(args,mode,notice):
    target=P('/run/current-system/sw/bin/ayusos-stable-update').resolve()
    need(str(target).startswith('/nix/store/') and args[1:2]==[os.fsencode(target)],'TARGET')
    if mode=='apply':
        digest=notice.get('manifestSha256','')
        need(notice.get('status')=='available' and notice.get('manualAllowed') is True and
             re.fullmatch('[0-9a-f]{64}',digest) and args[2:]==[b'--apply',digest.encode()],'APPLY')
    else:
        need(mode=='confirm' and notice.get('status')=='confirm-needed' and args[2:]==[b'--confirm-booted'],'CONFIRM')

def subject(mode,notice_path):
    user=pwd.getpwnam('rc3test')
    uid=user.pw_uid
    def login(*a):
        return subprocess.check_output(['loginctl',*a],text=True,stderr=subprocess.DEVNULL).strip()
    sid=login('show-user',str(uid),'-p','Display','--value')
    need(re.fullmatch('[A-Za-z0-9_]+',sid),'SESSION')
    state=set(login('show-session',sid,'-p','Active','-p','Remote','-p','Type','-p','User').splitlines())
    need({'Active=yes','Remote=no','Type=x11','User='+str(uid)}<=state,'SESSION')
    roles={'agent':[],'helper':[],'request':[]}
    for p in P('/proc').iterdir():
        if not p.name.isdigit():continue
        try:exe=os.readlink(p/'exe')
        except OSError:continue
        if not exe.startswith('/nix/store/'):continue
        name=P(exe).name
        if name=='polkit-gnome-authentication-agent-1':roles['agent'].append(p)
        if name=='polkit-agent-helper-1':roles['helper'].append(p)
        if name=='pkexec':roles['request'].append(p)
    for role,items in roles.items():need(len(items)==1,role.upper())
    agent,helper,request=(items[0] for items in roles.values())
    need(agent.stat().st_uid==uid and re.fullmatch('/nix/store/[a-z0-9]{32}-polkit-gnome-0.105/libexec/polkit-gnome-authentication-agent-1',os.readlink(agent/'exe')),'AGENT_UID')
    need(helper.stat().st_uid==0 and request.stat().st_uid==0,'PRIVILEGE')
    parent=P('/proc')/(request/'stat').read_text().rsplit(')',1)[1].split()[1]
    argv=(parent/'cmdline').read_bytes().split(b'\0')
    need(parent.stat().st_uid==uid and b'--status' in argv and any(b'ayusos-stable-gui-source' in a for a in argv),'CALLER')
    check_request((request/'cmdline').read_bytes().rstrip(b'\0').split(b'\0'),mode,json.loads(P(notice_path).read_text()))
    ident=[(p.name,(p/'stat').read_text().rsplit(')',1)[1].split()[19]) for p in (agent,helper,request)]
    display=dict(v.split(b'=',1) for v in (agent/'environ').read_bytes().split(b'\0') if v.startswith((b'DISPLAY=',b'XAUTHORITY=')))
    need(re.fullmatch(rb':[0-9]+(?:[.]0)?',display.get(b'DISPLAY',b'')),'DISPLAY')
    os.setgroups([]);os.setgid(user.pw_gid);os.setuid(uid)
    os.environ.clear();os.environb.update(display);os.environ['HOME']=user.pw_dir
    return int(agent.name),ident

def window(pid,xlib,reslib,diagnose=False):
    x=c.CDLL(xlib);res=c.CDLL(reslib)
    ptr=c.c_void_p;word=c.c_ulong;integer=c.c_int;ref=c.byref
    def fn(name,out,*types):
        f=getattr(res if name.startswith('XRes') else x,name)
        f.argtypes=types;f.restype=out;return f
    d=fn('XOpenDisplay',ptr,c.c_char_p)(None)
    need(d,'X11')
    atom=lambda name:fn('XInternAtom',word,ptr,c.c_char_p,integer)(d,name.encode(),1)
    root=fn('XDefaultRootWindow',word,ptr)(d)
    def prop(w,key,fmt):
        a=atom(key);need(a,'ATOM')
        t,n,left,data,bits=word(),word(),word(),ptr(),integer()
        rc=fn('XGetWindowProperty',integer,ptr,word,word,c.c_long,c.c_long,integer,word,ptr,ptr,ptr,ptr,ptr)(
            d,w,a,0,128,0,0,ref(t),ref(bits),ref(n),ref(left),ref(data))
        need(rc==0 and bits.value==fmt and n.value and not left.value and data.value,'PROPERTY')
        if key=='_NET_ACTIVE_WINDOW':
            # xfwm4 4.20.0 src/netwm.c:1411: WINDOW/32 = [XID, timestamp].
            # EWMH also permits the standard singleton. Never search the tail.
            need(t.value==atom('WINDOW') and n.value in (1,2),'ACTIVE_LAYOUT')
            if diagnose:print('AUTH_X11_ACTIVE_ITEMS',n.value,flush=True)
            return [word.from_address(data.value).value]
        if fmt==8:return c.string_at(data,n.value)
        return list((word*n.value).from_address(data.value))
    if diagnose:
        def optional(win,key,fmt):
            try:return prop(win,key,fmt)
            except SystemExit:return []
        active=optional(root,'_NET_ACTIVE_WINDOW',32)
        clients=optional(root,'_NET_CLIENT_LIST',32)
        focus=word();revert=integer()
        fn('XGetInputFocus',integer,ptr,ptr,ptr)(d,ref(focus),ref(revert))
        print('AUTH_X11','active='+('MISSING' if not active else 'MULTIPLE' if len(active)!=1 else 'NONE' if active[0]==0 else 'RESERVED' if active[0]==1 else 'PRESENT'),
              'focus='+('NONE' if not focus.value else 'POINTER_ROOT' if focus.value==1 else 'WINDOW'),
              'clients='+str(len(clients)),flush=True)
        for win in clients:
            if optional(win,'_NET_WM_PID',32)!=[pid]:continue
            states=optional(win,'_NET_WM_STATE',32)
            print('AUTH_X11_AGENT_HINT','active='+str(active==[win]),'direct_focus='+str(focus.value==win),
                  'hidden='+str(atom('_NET_WM_STATE_HIDDEN') in states),
                  'modal='+str(atom('_NET_WM_STATE_MODAL') in states),
                  'title_match='+str(optional(win,'_NET_WM_NAME',8) in (b'Autenticar',b'Authenticate')),flush=True)
    active=prop(root,'_NET_ACTIVE_WINDOW',32)
    need(len(active)==1 and active[0]>1,'ACTIVE')
    w=active[0]
    class Spec(c.Structure):_fields_=[('client',word),('mask',c.c_uint)]
    ids=ptr();count=c.c_long()
    rc=fn('XResQueryClientIds',integer,ptr,c.c_long,ptr,ptr,ptr)(d,1,ref(Spec(w,2)),ref(count),ref(ids))
    need(rc==0 and count.value==1 and ids.value and fn('XResGetClientPid',integer,ptr)(ids)==pid,'OWNER')
    need(prop(w,'_NET_WM_PID',32)==[pid],'PID')
    need(prop(w,'_NET_WM_NAME',8) in (b'Autenticar',b'Authenticate'),'TITLE')
    need(atom('_NET_WM_STATE_MODAL') in prop(w,'_NET_WM_STATE',32),'MODAL')
    need(atom('_NET_WM_WINDOW_TYPE_DIALOG') in prop(w,'_NET_WM_WINDOW_TYPE',32),'DIALOG')
    focus=word();revert=integer()
    fn('XGetInputFocus',integer,ptr,ptr,ptr)(d,ref(focus),ref(revert))
    current=focus.value
    for _ in range(6):
        if current==w:return w,focus.value
        need(current not in (0,1,root),'FOCUS')
        parent=word();top=word();children=ptr();size=c.c_uint()
        need(fn('XQueryTree',integer,ptr,word,ptr,ptr,ptr,ptr)(d,current,ref(top),ref(parent),ref(children),ref(size)),'TREE')
        current=parent.value
    need(False,'FOCUS')

if __name__=='__main__':
    try:
        mode,notice,xlib,reslib=sys.argv[1:5]
        diagnose=sys.argv[5:]==["diagnose"]
        pid,ident=subject(mode,notice)
        if diagnose:
            window(pid,xlib,reslib,True)
            sys.exit("AUTH_X11_GUARD_MATCH_NO_INPUT")
        token=hashlib.sha256(repr((ident,window(pid,xlib,reslib))).encode()).hexdigest()
        print('XFCE_AUTH_FOCUS',token)
    except Exception:
        sys.exit('AUTH_GUARD_INCOMPLETE')
