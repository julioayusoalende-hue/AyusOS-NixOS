"""Read-only KDE native runtime diagnostic; never forces rendering/effects."""
import re
def parse_result(text):
    result={}
    for effect in ('magiclamp','scale'):
        result[effect]={}
        for prop in ('supported','loaded'):
            rows=re.findall(r'^NATIVE_KWIN_EFFECT '+effect+' '+prop+r' b (true|false)$',text,re.M)
            if len(rows)!=1:raise ValueError('missing/ambiguous native effect readback')
            result[effect][prop]=rows[0]=='true'
    return result
def classify(result):
    if set(result)!={'magiclamp','scale'} or any(set(r)!={'supported','loaded'} or any(type(v) is not bool for v in r.values()) for r in result.values()):raise ValueError('incomplete typed effect status')
    if all(r['supported'] and r['loaded'] for r in result.values()):return 'actual'
    if any(r['supported'] and not r['loaded'] for r in result.values()):return 'failed'
    return 'pending'
def observe(qa):
    try:
        # Exact previous native GUI gate unchanged: real 100ms dialog and
        # actual effect DBus checks; do not override normal passing path.
        detail=qa.animations()
        return dict(status='actual',detail=detail)
    except RuntimeError as err:
        if str(err)!='native 100 ms GUI verified; active compositor effects unavailable/unverified in VM':
            raise
    # GUI duration proved but old runtime gate stopped at first false.
    # Query both effects once, no load/reconfigure method and no driver tweaks.
    command=r"""test "$(id -u)" = 0; test ! -e /etc/ayusos/live; case "$(systemd-detect-virt)" in kvm|qemu) ;; *) exit 2;; esac; test "$(readlink -f /dev/disk/by-id/virtio-ayusos-rc3-kde-main)" = /dev/vda; test "$(readlink -f /dev/disk/by-id/virtio-ayusos-rc3-kde-bak)" = /dev/vdb; u=$(id -u rc3test); as_user(){ runuser -u rc3test -- env HOME=/home/rc3test XDG_RUNTIME_DIR=/run/user/$u DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$u/bus "$@"; }; for e in magiclamp scale; do for spec in supported:isEffectSupported loaded:isEffectLoaded; do k=${spec%:*}; method=${spec#*:}; x=$(as_user busctl --user call org.kde.KWin /Effects org.kde.kwin.Effects "$method" s "$e"); case "$x" in 'b true'|'b false') ;; *) exit 1;; esac; printf 'NATIVE_KWIN_EFFECT %s %s %s\n' "$e" "$k" "$x"; done; done; for prop in active compositingPossible openGLIsBroken compositingType; do if x=$(as_user busctl --user get-property org.kde.KWin /Compositor org.kde.kwin.Compositing "$prop" 2>/dev/null); then printf 'NATIVE_KWIN_COMPOSITING %s %s\n' "$prop" "$x"; else printf 'NATIVE_KWIN_COMPOSITING %s unavailable\n' "$prop"; fi; done"""
    text=qa.lab.run_guest(command,timeout=60,check=False)
    if qa.lab.last_guest_rc!=0:
        return dict(status='pending',detail='100ms native GUI confirmed; runtime typed readback failed (not approved)',nativeRuntimeOutput=text[-1500:])
    try:r=parse_result(text)
    except ValueError:
        return dict(status='pending',detail='100ms native GUI confirmed; runtime typed readback missing (not approved)',nativeRuntimeOutput=text[-1500:])
    status=classify(r)
    detail={'actual':'100ms GUI and both actual effects supported and loaded on second read (readiness recovered)',
            'failed':'100ms GUI confirmed; at least one supported effect not loaded (runtime mismatch, not approved)',
            'pending':'100ms GUI confirmed; actual effect support/load unavailable (not approved)'}[status]
    print('NATIVE_KWIN_RUNTIME_DIAGNOSTIC',status,r,flush=True)
    return dict(status=status,detail=detail,nativeEffects=r,nativeRuntimeOutput=text[-1500:])
