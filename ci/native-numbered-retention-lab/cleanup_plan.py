"""Pure explicit generation retention plan, no mutation or CLI.
Future caller must hold maintenance.lock, reauthenticate project and runtime
proof, and independently ensure no routine/project transaction pending.
"""
from pathlib import Path
import re
import os
import stat

def require(ok,message):
    if not ok:raise ValueError(message)

def inventory(profile,owner):
    profile=Path(profile);root=profile.parent
    st=root.lstat();require(stat.S_ISDIR(st.st_mode) and st.st_uid==owner and not st.st_mode&0o022 and root.resolve(strict=True)==root,'unsafe profile directory')
    selected=profile.lstat();require(stat.S_ISLNK(selected.st_mode) and selected.st_uid==owner,'unsafe selected profile')
    link=Path(os.readlink(profile));m=re.fullmatch(r'system-([1-9][0-9]*)-link',link.name)
    require(m is not None and link in (Path(link.name),root/link.name),'invalid selected profile link')
    links={}
    for p in root.iterdir():
        if not p.name.startswith('system-') or not p.name.endswith('-link'):continue
        match=re.fullmatch(r'system-([1-9][0-9]*)-link',p.name)
        require(match is not None,'noncanonical generation name')
        meta=p.lstat();require(stat.S_ISLNK(meta.st_mode) and meta.st_uid==owner,'unsafe generation link')
        val=os.readlink(p)
        require(re.fullmatch(r'/nix/store/[0-9a-df-np-sv-z]{32}-[^/]+',val) is not None,'unexpected generation target')
        links[int(match[1])]=(val,meta.st_dev,meta.st_ino)
    current=int(m[1]);require(current in links,'selected generation missing')
    return current,links

def plan(snapshot,project_previous,project_candidate,booted,*,recent=8):
    current,links=snapshot
    require(type(recent) is int and recent>=8,'retention minimum')
    require(all(type(g) is int and g in links for g in (current,project_previous,project_candidate)),'protected generation missing')
    require(project_previous<project_candidate<=current,'unexpected protected chronology')
    require(links[current][0]==booted,'selected system not booted')
    keep=set(sorted(links,reverse=True)[:recent])|{current,project_previous,project_candidate}
    return sorted(set(links)-keep),sorted(keep)

def revalidate(before,after,remove):
    require(before==after,'profile inventory changed before collection')
    current,links=before
    require(isinstance(remove,list) and remove==sorted(set(remove)) and current not in remove and set(remove)<=set(links),'invalid explicit deletion list')
