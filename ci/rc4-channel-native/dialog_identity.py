"""Synthetic Xfce fixture read-only window/process identity, never an action injector."""
import ast
from pathlib import Path
import re

TITLE='AyusOS · Actualizaciones TESTING'
BODY='Corrección de impresión HP y descubrimiento de impresoras en red. Se preparará una nueva generación; tu equipo no se reiniciará automáticamente. La anterior seguirá disponible.'
ARGS=['--question','--default-cancel','--title='+TITLE,'--ok-label=Actualizar','--cancel-label=Más tarde','--width=460','--text='+BODY]


def active_window(raw):
    m=re.fullmatch(r'\s*_NET_ACTIVE_WINDOW(?:\([^)]+\))?\s*[:=]\s*(?:window id #\s*)?(0x[0-9a-fA-F]+)\s*',raw)
    if not m or int(m.group(1),16)==0:raise ValueError('No unique actual foreground window')
    return m.group(1).lower()


def window_pid(raw):
    rows=raw.splitlines()
    pids=[re.fullmatch(r'_NET_WM_PID(?:\([^)]+\))?\s*=\s*([1-9][0-9]*)',row) for row in rows]
    pids=[int(m.group(1)) for m in pids if m]
    names=[row for row in rows if row.startswith('_NET_WM_NAME')]
    classes=[row for row in rows if row.startswith('WM_CLASS')]
    if len(pids)!=1 or len(names)!=1 or len(classes)!=1:
        raise ValueError('Foreground window identity incomplete')
    if names[0].partition('=')[2].strip()!=f'"{TITLE}"' or 'zenity' not in classes[0].casefold():
        raise ValueError('Foreground window is not expected Zenity consent')
    return pids[0]


def zenity_from_gui(source):
    assignments=[n for n in ast.parse(source).body if isinstance(n,ast.Assign)
                 and any(isinstance(t,ast.Name) and t.id=='ZENITY' for t in n.targets)]
    if len(assignments)!=1:raise ValueError('Immutable GUI Zenity assignment not unique')
    value=ast.literal_eval(assignments[0].value)
    if not isinstance(value,str) or not re.fullmatch(r'/nix/store/[0-9a-df-np-sv-z]{32}-zenity-[^/]+/bin/zenity',value):
        raise ValueError('Unexpected immutable Zenity executable')
    return Path(value)


def verify_process(*,exe,argv,uid,parent_argv,parent_uid,zenity,gui_path,root_owned_readonly):
    if uid!=1000 or parent_uid!=1000 or not root_owned_readonly:
        raise ValueError('Process/immutable executable ownership invalid')
    allowed={str(zenity),str(zenity.with_name('.zenity-wrapped'))}
    if exe not in allowed or not argv or argv[1:]!=ARGS:
        raise ValueError('Actual Zenity invocation differs from product consent')
    if not parent_argv or parent_argv[1:] not in (['-I',str(gui_path)],['-I',str(gui_path),'--notify']):
        raise ValueError('Zenity not launched by exact native GUI entry')
    return 'notification' if parent_argv[-1]=='--notify' else 'manual'
