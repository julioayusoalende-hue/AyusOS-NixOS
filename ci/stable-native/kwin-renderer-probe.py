#!/usr/bin/env python3
"""Read-only actual Plasma user probe; never alter compositor settings."""
import json,subprocess,re,sys,time,shutil,os,pathlib,pwd
E=('/Effects','org.kde.kwin.Effects')
C=('/Compositor','org.kde.kwin.Compositing')
KWIN='/nix/store/hc234cc5x9n3njyn84vwm194wa2ygasx-kwin-6.8.4'
# The disposable guest's root can attest /proc/exe and flag presence;
# only actual local-user D-Bus/config reads run under the session UID.
def as_user(argv):
    user=pwd.getpwnam('rc3test');assert os.geteuid()==0 and user.pw_uid!=0 and user.pw_dir=='/home/rc3test'
    os.chdir(user.pw_dir)
    runtime=f'/run/user/{user.pw_uid}'
    return ['runuser','-u',user.pw_name,'--','env','HOME='+user.pw_dir,'XDG_RUNTIME_DIR='+runtime,'DBUS_SESSION_BUS_ADDRESS=unix:path='+runtime+'/bus',*argv]
def query(kind,obj,name,typ,*rest):
    raw=subprocess.check_output(as_user(['busctl','--user','--auto-start=no','--json=short',kind,'org.kde.KWin',*obj,name,*rest]),timeout=8,text=True,stderr=subprocess.DEVNULL)
    obj=json.loads(raw)
    if obj['type']!=typ:raise ValueError(name)
    val=obj['data']
    if kind=='call':
        if type(val) is not list or len(val)!=1:raise ValueError(name)
        val=val[0]
    if type(val)!={'b':bool,'s':str,'as':list}[typ]:raise ValueError(name)
    if typ=='as' and not all(type(x) is str for x in val):raise ValueError(name)
    return val
def actual_owner():
    owner=subprocess.check_output(as_user(['busctl','--user','--auto-start=no','--json=short','call','org.freedesktop.DBus','/org/freedesktop/DBus','org.freedesktop.DBus','GetConnectionUnixProcessID','s','org.kde.KWin']),text=True,timeout=8)
    obj=json.loads(owner);assert obj['type']=='u' and len(obj['data'])==1 and type(obj['data'][0]) is int
    proc=pathlib.Path('/proc')/str(obj['data'][0])
    assert proc.stat().st_uid==pwd.getpwnam('rc3test').pw_uid!=0
    exe=proc.joinpath('exe').resolve(strict=True)
    assert exe.is_relative_to(KWIN+'/bin') and exe.name in ('kwin_wayland','.kwin_wayland-wrapped')
    # Inspect ONLY presence of the force-animations flag; never emit env.
    keys={x.split(b'=',1)[0] for x in proc.joinpath('environ').read_bytes().split(b'\0') if b'=' in x}
    assert b'KWIN_EFFECTS_FORCE_ANIMATIONS' not in keys
    return str(exe)
def collect():
    exe=actual_owner()
    info=query('call',('/KWin','org.kde.KWin'),'supportInformation','s')
    rows=[l.partition(':')[2].strip() for l in info.splitlines() if l.startswith('OpenGL renderer string:')]
    if len(rows)!=1 or not rows[0] or len(rows[0])>240 or not all(c.isprintable() for c in rows[0]):raise ValueError('renderer')
    known=query('get-property',E,'listOfEffects','as')
    out=dict(executable=exe,renderer=rows[0],active=query('get-property',C,'active','b'),backend=query('get-property',C,'compositingType','s'))
    out['effects']={k:dict(known=k in known,supported=query('call',E,'isEffectSupported','b','s',k),loaded=query('call',E,'isEffectLoaded','b','s',k)) for k in ('magiclamp','scale')}
    v=shutil.which('kreadconfig6')
    if not v:raise ValueError('kreadconfig6 unavailable')
    conf={}
    for group,key in [('Plugins','magiclampEnabled'),('Plugins','scaleEnabled'),('Plugins','squashEnabled'),('Effect-magiclamp','AnimationDuration')]:
        value=subprocess.check_output(as_user([v,'--file','kwinrc','--group',group,'--key',key]),text=True,timeout=5).strip()
        if not re.fullmatch(r'true|false|[0-9]+',value):raise ValueError(key)
        conf[key]=value
    out['config']=conf
    return out
def verdict(r):
    if r['config']!={'magiclampEnabled':'true','scaleEnabled':'true','squashEnabled':'false','AnimationDuration':'100'}:return 'CHECK_CONFIG'
    ev=list(r['effects'].values())
    if not r['active'] or r['backend']!='gl2':return 'CHECK_COMPOSITOR'
    if not all(e['known'] for e in ev):return 'CHECK_DISCOVERY'
    if any(e['loaded'] and not e['supported'] for e in ev):return 'INCONSISTENT'
    if any(e['supported'] and not e['loaded'] for e in ev):return 'CHECK_LOAD'
    if all(e['loaded'] for e in ev):return 'LOADED_NEEDS_VISUAL_CHECK'
    if not any(e['supported'] for e in ev) and re.search('llvmpipe|softpipe|software rasterizer|swrast',r['renderer'],re.I):return 'SOFTWARE_LIKELY'
    return 'CHECK_EGL_AND_OVERRIDES'
if __name__=='__main__':
    try:
        for i in range(2):
            if i:time.sleep(3)
            d=collect()
            print('NATIVE_KWIN_RENDERER_JSON '+json.dumps({'readback':d,'verdict':verdict(d)},sort_keys=True),flush=True)
    except (OSError,ValueError,KeyError,TypeError,AssertionError,subprocess.SubprocessError) as e:
        sys.exit('INCOMPLETE: '+type(e).__name__)
