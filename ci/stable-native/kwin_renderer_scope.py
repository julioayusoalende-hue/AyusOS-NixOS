"""Host-only renderer diagnostic coordinator; no host mutation."""
import pathlib,os,re,stat,subprocess,json
def host_rendernode():
    try:
        devices=subprocess.run(['qemu-system-x86_64','-device','help'],capture_output=True,text=True,timeout=15,check=True)
        displays=subprocess.run(['qemu-system-x86_64','-display','help'],capture_output=True,text=True,timeout=15,check=True)
        if 'virtio-vga-gl' not in devices.stdout+devices.stderr or 'egl-headless' not in displays.stdout+displays.stderr:return None,'qemu_gl_backend_unavailable'
        for node in sorted(pathlib.Path('/dev/dri').glob('renderD*')):
            if not re.fullmatch(r'/dev/dri/renderD[0-9]+',str(node)) or node.is_symlink():continue
            if not stat.S_ISCHR(node.stat().st_mode) or not os.access(node,os.R_OK|os.W_OK):continue
            try:
                fd=os.open(node,os.O_RDWR|os.O_CLOEXEC|os.O_NOFOLLOW)
                try:
                    if not stat.S_ISCHR(os.fstat(fd).st_mode):continue
                finally:os.close(fd)
            except OSError:continue
            return str(node),'accessible_render_node_and_qemu_gl_advertised_not_yet_proven'
        return None,'no_accessible_host_render_node'
    except (OSError,subprocess.SubprocessError):return None,'qemu_or_host_preflight_unavailable'
def observe(lab,mount):
    text=lab.run_guest(f'bash {mount}/rc4-targeted.sh kde kwin-renderer',timeout=120,check=False)
    if lab.last_guest_rc!=0:return {'verdict':'INCOMPLETE','detail':'actual read-only session probe exited nonzero'}
    data=[json.loads(line.split(' ',1)[1]) for line in text.splitlines() if line.startswith('NATIVE_KWIN_RENDERER_JSON ')]
    if len(data)!=2 or data[0]!=data[1]:return {'verdict':'INCOMPLETE','detail':'missing or inconsistent two-read result'}
    r=data[0]['readback']
    if set(r['effects'])!={'magiclamp','scale'} or any(set(x)!={'known','supported','loaded'} or any(type(v) is not bool for v in x.values()) for x in r['effects'].values()):raise ValueError('typed native renderer evidence')
    if set(r['config'])!={'magiclampEnabled','scaleEnabled','squashEnabled','AnimationDuration'}:raise ValueError('missing effective config')
    return data[0]
