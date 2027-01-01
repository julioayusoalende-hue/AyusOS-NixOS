"""Fixture-only OCR action guard: no coordinates, no forged accessibility/D-Bus events."""
from __future__ import annotations
import csv
from dataclasses import dataclass
import io
import re
import subprocess
import unicodedata
from pathlib import Path


@dataclass(frozen=True)
class Box:
    text: str
    x: int
    y: int
    w: int
    h: int

    @property
    def right(self): return self.x + self.w
    @property
    def bottom(self): return self.y + self.h
    @property
    def center(self): return self.x + self.w // 2, self.y + self.h // 2


def norm(text):
    value = ''.join(c for c in unicodedata.normalize('NFKD', text.lower()) if not unicodedata.combining(c))
    return ' '.join(value.split())


def merge(words):
    x = min(v.x for v in words); y = min(v.y for v in words)
    return Box(' '.join(v.text for v in words), x, y, max(v.right for v in words)-x, max(v.bottom for v in words)-y)


def parse_tsv(tsv):
    """Keep OCR line grouping; never treat an isolated word within a sentence as a button."""
    groups = {}
    for r in csv.DictReader(io.StringIO(tsv), delimiter='\t'):
        if r.get('level') != '5' or not r.get('text','').strip(): continue
        try:
            x,y,w,h = (int(r[k]) for k in ('left','top','width','height'))
            conf = float(r['conf'])
        except (KeyError,ValueError): continue
        if min(x,y)<0 or min(w,h)<=0 or conf<0: continue
        key=tuple(r[k] for k in ('block_num','par_num','line_num'))
        groups.setdefault(key,[]).append(Box(r['text'],x,y,w,h))
    return [sorted(v,key=lambda a:a.x) for v in groups.values()]


def unique(rows,predicate,why):
    vals=[v for v in rows if predicate(v)]
    if len(vals)!=1: raise ValueError(f'{why}: expected one actual control, got {len(vals)}')
    return vals[0]


def notification_action(groups,label):
    lines=[merge(g) for g in groups]
    title=unique(lines,lambda v:'ayusos testing disponible' in norm(v.text),'Notification title')
    body=unique(lines,lambda v:'abre actualizar para' in norm(v.text),'Notification body')
    tail=unique(lines,lambda v:norm(v.text).rstrip('.')=='revisarla','Notification body continuation')
    h=max(title.h,body.h,tail.h)
    if not (abs(body.x-title.x)<=2*h and abs(tail.x-body.x)<=2*h
            and title.bottom<=body.y<=title.bottom+2*h
            and body.bottom<=tail.y<=body.bottom+2*h):
        raise ValueError('Title/body are not one coherent notification')
    button=unique(lines,lambda v:norm(v.text)==norm(label),'Standalone notification action line')
    if not (tail.bottom<button.y<=tail.bottom+4*h and title.x<=button.x
            and button.right<=max(title.right,body.right)+h):
        raise ValueError('Notification action not beneath actual popup body')
    return button


def button_spans(groups):
    """Allow two visibly separated dialog buttons on one OCR line, not sentence words."""
    out=[]
    for words in groups:
        if not words: continue
        pieces=[[words[0]]]
        for word in words[1:]:
            prev=pieces[-1][-1]
            if word.x-prev.right>=max(18,2*max(prev.h,word.h)):
                pieces.append([word])
            else:pieces[-1].append(word)
        out.extend(merge(piece) for piece in pieces)
    return out


def dialog_layout(groups):
    lines=[merge(g) for g in groups]
    title=unique(lines,lambda v:'actualizaciones testing' in norm(v.text),'Dialog title')
    spans=button_spans(groups)
    # Both expected controls must be visible as distinct standalone groups.
    cancel=unique(spans,lambda v:norm(v.text)=='mas tarde','Deferred action')
    apply=unique(spans,lambda v:norm(v.text)=='actualizar','Update action')
    row_y=min(cancel.y,apply.y)
    height=max(cancel.h,apply.h,title.h)
    if not (abs(cancel.center[1]-apply.center[1])<=height
            and (cancel.right+height<apply.x or apply.right+height<cancel.x)):
        raise ValueError('Dialog controls not visibly separated on one row')
    return lines,title,cancel,apply,height,row_y


def dialog_action(groups,label,body_text=None):
    lines,title,cancel,apply,height,row_y=dialog_layout(groups)
    body=[v for v in lines if title.bottom<=v.y and v.bottom<row_y
          and (v.x<=max(cancel.right,apply.right)+8*height)
          and (v.right>=min(title.x,cancel.x,apply.x)-8*height)]
    body.sort(key=lambda v:(v.y,v.x))
    content=norm(body_text if body_text is not None else ' '.join(v.text for v in body))
    # Exact semantics, insensitive only to Tesseract's accents and line breaks.
    if not ('correccion de impresion hp' in content
            and 'descubrimiento de impresoras en' in content
            and re.search(r'se preparara una nueva generaci(?:on|en)',content)
            and 'no se reiniciara automaticamente' in content
            and 'anterior seguira disponible' in content):
        raise ValueError('Dialog context is not authenticated-update consent')
    if body_text is None and (not body or row_y-max(v.bottom for v in body)>8*height):
        raise ValueError('Dialog action is not near its context')
    if norm(label)=='mas tarde':return cancel
    if norm(label)=='actualizar':return apply
    raise ValueError('Unexpected dialog action')


def dialog_body_bounds(groups,width,height_px):
    _,title,cancel,apply,h,row_y=dialog_layout(groups)
    left=max(0,min(title.x,cancel.x,apply.x)-6*h)
    right=min(width,max(title.right,cancel.right,apply.right)+6*h)
    top=title.bottom+1
    bottom=row_y-1
    if not (0<=left<right<=width and 0<=top<bottom<=height_px
            and 2*h<bottom-top<20*h and right-left>=10*h):
        raise ValueError('Dialog body crop geometry is ambiguous')
    return left,top,right,bottom


def read_dialog_body(image_path,groups):
    # Dynamic crop from actual visible title/buttons, never hardcoded screen
    # position. Render to in-memory PNG at 4x; original screenshot untouched.
    from PIL import Image
    with Image.open(image_path) as image:
        bounds=dialog_body_bounds(groups,image.width,image.height)
        region=image.crop(bounds)
        data=io.BytesIO()
        region.resize((region.width*4,region.height*4),Image.Resampling.LANCZOS).save(data,format='PNG')
    cp=subprocess.run(['tesseract','stdin','stdout','-l','spa+eng','--psm','6'],
                      input=data.getvalue(),check=True,capture_output=True)
    return cp.stdout.decode('utf-8',errors='strict')

def stable_action(a,b):
    if (abs(a.center[0]-b.center[0])>4 or abs(a.center[1]-b.center[1])>4
            or abs(a.w-b.w)>4 or abs(a.h-b.h)>4):
        raise ValueError("Control moved between fresh screenshots")
    return b.center

def observed_action(image_path:Path,app,label):
    tsv=subprocess.run(['tesseract',str(image_path),'stdout','-l','spa+eng','--psm','11','tsv'],check=True,text=True,capture_output=True).stdout
    groups=parse_tsv(tsv)
    if app=='xfce4-notifyd' and label=='Actualizar':return notification_action(groups,label)
    if app=='zenity' and label in ('Actualizar','Más tarde'):return dialog_action(groups,label,body_text=read_dialog_body(image_path,groups))
    raise ValueError('Unexpected interaction')
