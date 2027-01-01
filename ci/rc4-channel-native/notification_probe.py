"""Private actual user-session accessibility probe. Never forge D-Bus actions."""
import sys
import time

def click(application, label):
    import gi
    gi.require_version('Atspi','2.0')
    from gi.repository import Atspi
    Atspi.init()
    desktop=Atspi.get_desktop(0)
    if desktop is None:raise RuntimeError('No real accessibility desktop')
    end=time.monotonic()+15
    while time.monotonic()<end:
        matches=[]
        for i in range(desktop.get_child_count()):
            app=desktop.get_child_at_index(i)
            if app is None or application.casefold() not in app.get_name().casefold():
                continue
            pending=[app];iterations=0
            while pending and iterations<600:
                iterations+=1;node=pending.pop()
                if node is None:continue
                try:
                    if node.get_name()==label:
                        state=node.get_state_set()
                        if state.contains(Atspi.StateType.SHOWING) and state.contains(Atspi.StateType.ENABLED):
                            action=node.get_action_iface()
                            if action is not None and action.get_n_actions()>0:matches.append(action)
                    for n in range(node.get_child_count()):
                        pending.append(node.get_child_at_index(n))
                except Exception:
                    continue
        if len(matches)==1:
            if not matches[0].do_action(0):raise RuntimeError('Actual accessible action rejected')
            print('REAL_ATSPI_ACTION',application,label)
            return
        if len(matches)>1:raise RuntimeError('Ambiguous actual GUI action')
        time.sleep(0.5)
    raise RuntimeError('Actual action inaccessible; report limitation or use observed GUI')
if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit('application and exact label required')
    click(sys.argv[1],sys.argv[2])
