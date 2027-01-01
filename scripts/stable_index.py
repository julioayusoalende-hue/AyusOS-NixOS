"""Fresh signed index authorizes immutable, previously vetted forward edges.

Independent index/edge watermarks. Production never fetches manifest-selected
URLs. One exact forward edge per prepared/confirmed generation.
"""
import base64
import signal
import re
import subprocess
import tempfile
import time
from pathlib import Path

import stable_files as F
import stable_policy as P
import update_system as U

SCHEMA=4
MAX_INDEX=4*1024*1024
MAX_EDGES=64
MAX_KNOWN_HISTORY=128
STATE_FIELDS={'nixpkgsSha256','managedSha256','sourceSha256'}
INDEX_FIELDS={'schemaVersion','product','productRelease','channel','sequence','issuedAt','expiresAt',
              'base','head','baseSequence','headSequence','edges','major'}


def state(lock, managed_sha, source_sha):
    P.locked(lock)
    value=dict(nixpkgsSha256=F.sha(F.canonical(lock)),managedSha256=managed_sha,sourceSha256=source_sha)
    validate_state(value)
    return value


def validate_state(value):
    P.exact(value,STATE_FIELDS)
    for digest in value.values():P.require(P.DIGEST,digest)


def edge_states(edge):
    if edge['schemaVersion']!=P.SCHEMA or not edge['approved'] or edge['transition']['kind']!='maintenance':
        raise ValueError('Arista de revisión estable no admitida.')
    return (state(edge['previous'],edge['managed']['previousSha256'],edge['source']['previousSha256']),
            state(edge['nixpkgs'],edge['managed']['sha256'],edge['source']['sha256']))


def decode(value,limit):
    if not isinstance(value,str) or not 0<len(value)<=limit*4//3+4:
        raise ValueError('Prueba codificada no admitida.')
    raw=base64.b64decode(value,validate=True)
    if not 0<len(raw)<=limit or base64.b64encode(raw).decode()!=value:
        raise ValueError('Prueba codificada no canónica.')
    return raw


def signature_size(key):
    # The production PEM is pinned to original RSA3072. Fixtures must
    # likewise use the exact modulus-sized RSA signature, not trailing bytes.
    result=subprocess.run(['openssl','rsa','-pubin','-in',key,'-text','-noout'],capture_output=True,check=True)
    if not 0<len(result.stdout)<=16384:
        raise ValueError('Clave RSA no admitida.')
    first=result.stdout.splitlines()[0]
    match=re.fullmatch(rb'Public-Key: \((2048|3072) bit\)',first)
    if not match:
        raise ValueError('Tamaño de clave RSA no admitido.')
    bits=int(match[1])
    if F.sha(key.read_bytes())=='f579f2fa2654ce407f9882cff557bc27b98ddb8e6fc35049f16034a56806cc0c' and bits!=3072:
        raise ValueError('Clave original no RSA3072.')
    return bits//8


def verify_wrapped(row,index,key,local,tmp,sig_size):
    P.exact(row,{'approvedAt','manifest','signature'})
    accepted=row['approvedAt']
    if type(accepted) is not int or accepted>index['issuedAt']:
        raise ValueError('Fecha histórica ajena al índice.')
    raw=decode(row['manifest'],U.MAX_MANIFEST)
    signature=decode(row['signature'],U.MAX_SIGNATURE)
    if len(signature)!=sig_size:raise ValueError('Tamaño exacto de firma de arista inválido.')
    sig=tmp/'edge.sig';sig.write_bytes(signature)
    edge=P.verify(raw,sig,key,local,observed_at=accepted)
    if edge['schemaVersion']!=P.SCHEMA:
        raise ValueError('Arista de otro esquema.')
    return edge,raw,signature


def verify(raw,signature,key,local,*,state_dir,observed_at=None):
    if not 0<len(raw)<=MAX_INDEX or not 0<len(signature)<=U.MAX_SIGNATURE:
        raise ValueError('Índice firmado demasiado grande.')
    sig_size=signature_size(key)
    if len(signature)!=sig_size:raise ValueError('Tamaño exacto de firma de índice inválido.')
    with tempfile.TemporaryDirectory(dir=state_dir) as tmp:
        tmp=Path(tmp);sig=tmp/'index.sig';sig.write_bytes(signature)
        subprocess.run(['openssl','dgst','-sha256','-verify',key,'-signature',sig],input=raw,check=True)
        index=P.load(raw)
        P.exact(index,INDEX_FIELDS)
        if (type(index['schemaVersion']) is not int or index['schemaVersion']!=SCHEMA
                or (index['product'],index['productRelease'],index['channel'])!=(P.PRODUCT,local['id'],P.CHANNEL)
                or type(index['sequence']) is not int or not 1<=index['sequence']<=U.MAX_SEQUENCE):
            raise ValueError('Índice ajeno al sistema estable.')
        if observed_at is None:
            U.freshness(index)
        elif (type(observed_at) is not int or type(index['issuedAt']) is not int or type(index['expiresAt']) is not int
                or not index['issuedAt']<=observed_at<index['expiresAt'] or index['expiresAt']-index['issuedAt']>U.MAX_AGE
                or observed_at>int(time.time())):
            raise ValueError('Fecha histórica del índice inválida.')
        for name in ('base','head'):validate_state(index[name])
        for k in ('baseSequence','headSequence'):
            if type(index[k]) is not int or not 0<=index[k]<=U.MAX_SEQUENCE:
                raise ValueError('Secuencia de estado no admitida.')
        rows=index['edges']
        if not isinstance(rows,list) or len(rows)>MAX_EDGES:
            raise ValueError('Historial de revisiones demasiado grande.')
        states=[(index['baseSequence'],index['base'])]
        edges=[]
        for row in rows:
            edge,edge_raw,edge_sig=verify_wrapped(row,index,key,local,tmp,sig_size)
            before,after=edge_states(edge)
            seq=edge['sequence']
            if before!=states[-1][1] or seq<=states[-1][0] or after in [value for _,value in states]:
                raise ValueError('Historial no lineal, repetido o incompatible.')
            states.append((seq,after));edges.append((edge,edge_raw,edge_sig))
        if states[-1]!=(index['headSequence'],index['head']):
            raise ValueError('Destino de índice no coincide con historial.')
        major=None
        if index['major'] is not None:
            major,_,_=verify_wrapped(index['major'],index,key,local,tmp,sig_size)
            if major['approved'] or major['transition']['kind']!='major':
                raise ValueError('Aviso de migración mayor no admitido.')
    return index,states,edges,major


def history(index):
    # Derive only from an already authenticated, structurally validated index.
    records=[dict(sequence=index['baseSequence'],state=index['base'],edgeSha256=None)]
    for row in index['edges']:
        manifest=P.load(decode(row['manifest'],U.MAX_MANIFEST))
        records.append(dict(sequence=manifest['sequence'],state=edge_states(manifest)[1],edgeSha256=F.sha(F.canonical(row))))
    return records


def validate_history(records,limit=MAX_EDGES+1):
    if not isinstance(records,list) or not 1<=len(records)<=limit:
        raise ValueError('Historial de watermark inválido.')
    for i,record in enumerate(records):
        P.exact(record,{'sequence','state','edgeSha256'})
        validate_state(record['state'])
        if type(record['sequence']) is not int or not 0<=record['sequence']<=U.MAX_SEQUENCE:
            raise ValueError('Secuencia de historial inválida.')
        if i==0:
            if record['edgeSha256'] is not None:raise ValueError('Base de historial inválida.')
        else:
            P.require(P.DIGEST,record['edgeSha256'])
            if record['sequence']<=records[i-1]['sequence'] or record['state'] in [item['state'] for item in records[:i]]:
                raise ValueError('Historial repetido.')


def merge_history(prior,chain,applied):
    validate_history(prior,MAX_KNOWN_HISTORY)
    validate_history(chain)
    # Accept restored signed prefix or proven trimming only at exact common
    # state, with entire prior suffix and head preserved. Never rewrite a
    # previously witnessed edge even if an index temporarily omitted it.
    if chain[0]['sequence']<=prior[0]['sequence']:
        points=[i for i,row in enumerate(chain) if row['sequence']==prior[0]['sequence'] and row['state']==prior[0]['state']]
        if len(points)!=1:raise ValueError('Índice sin continuidad autenticada con historial anterior.')
        a,b=0,points[0]
    else:
        points=[i for i,row in enumerate(prior) if row['sequence']==chain[0]['sequence'] and row['state']==chain[0]['state']]
        if len(points)!=1:raise ValueError('Índice sin continuidad autenticada con historial anterior.')
        a,b=points[0],0
    if len(chain)-b < len(prior)-a:
        raise ValueError('Historial firmado reescrito o destino retrocedido.')
    for old,new in zip(prior[a:],chain[b:]):
        if old['sequence']!=new['sequence'] or old['state']!=new['state'] or (old['edgeSha256'] is not None and new['edgeSha256'] is not None and old['edgeSha256']!=new['edgeSha256']):
            raise ValueError('Historial firmado reescrito o destino retrocedido.')
    merged=list(prior[:a])+[dict(row) for row in chain]
    if a:
        merged[a]['edgeSha256']=prior[a]['edgeSha256']
    # Preserve witnessed history across trimming; bound local knowledge.
    # Only forget a prefix already covered by an applied edge.
    excess=len(merged)-MAX_KNOWN_HISTORY
    if excess>0:
        if type(applied) is not int or applied<merged[excess]['sequence']:
            raise ValueError('Historial local lleno; requiere transición compatible.')
        merged=merged[excess:];merged[0]['edgeSha256']=None
    validate_history(merged,MAX_KNOWN_HISTORY)
    return merged


def check_observation(seen,expected):
    P.exact(seen,{'productRelease','channel','sequence','sha256','observedAt','history','knownHistory'})
    if {k:v for k,v in seen.items() if k!='knownHistory'}!={k:v for k,v in expected.items() if k!='knownHistory'}:
        raise ValueError('Watermark de índice protegido distinto.')
    known=seen['knownHistory'];validate_history(known,MAX_KNOWN_HISTORY)
    # Current signed chain must be an exact suffix of retained knowledge.
    if merge_history(known,seen['history'],0)!=known:
        raise ValueError('Historial protegido incompatible.')


def watermark(index,raw,seen,local,minimum,now,applied=0):
    seq=index['sequence']
    if type(minimum) is not int or not 1<=minimum<=U.MAX_SEQUENCE or seq<minimum:
        raise ValueError('Índice anterior al mínimo local.')
    chain=history(index)
    validate_history(chain)
    known=chain
    if seen is not None:
        P.exact(seen,{'productRelease','channel','sequence','sha256','observedAt','history','knownHistory'})
        P.require(P.DIGEST,seen['sha256'])
        if (seen['productRelease']!=local['id'] or seen['channel']!=P.CHANNEL
                or type(seen['sequence']) is not int or not 1<=seen['sequence']<=seq
                or type(seen['observedAt']) is not int or not 0<=seen['observedAt']<=now
                or seen['sequence']==seq and (seen['sha256']!=F.sha(raw) or seen['history']!=chain)):
            raise ValueError('Índice anterior, reutilizado o reloj atrasado.')
        prior=seen['knownHistory'];validate_history(prior,MAX_KNOWN_HISTORY)
        if merge_history(prior,seen['history'],0)!=prior:
            raise ValueError('Historial anterior incompatible.')
        known=merge_history(prior,chain,applied)
    return dict(productRelease=local['id'],channel=P.CHANNEL,sequence=seq,sha256=F.sha(raw),observedAt=now,history=chain,knownHistory=known)


def choose(verified,local_state,applied,minimum_edge):
    index,states,edges,major=verified
    if type(applied) is not int or not 0<=applied<=U.MAX_SEQUENCE or type(minimum_edge) is not int or not 1<=minimum_edge<=U.MAX_SEQUENCE:
        raise ValueError('Secuencia local no admitida.')
    found=[i for i,(_,value) in enumerate(states) if value==local_state]
    if len(found)!=1:
        raise ValueError('No hay ruta firmada compatible desde esta configuración.')
    i=found[0];matched_sequence=states[i][0]
    if applied>matched_sequence:
        raise ValueError('El perfil corresponde a una revisión anterior a la aplicada.')
    if i==len(edges):
        return None,('major-review-required' if major is not None else 'current')
    edge=edges[i]
    if edge[0]['sequence']<minimum_edge or edge[0]['sequence']<=applied:
        raise ValueError('Arista anterior a la secuencia autorizada.')
    return edge,'available'


def download(url):
    def expired(*_):raise TimeoutError('Tiempo de descarga de índice agotado.')
    previous=signal.signal(signal.SIGALRM,expired)
    signal.alarm(120)
    try:
        # Fixed path names only; same HTTPS/no-proxy/no-redirect implementation.
        return U.fetch(url,'index.json',MAX_INDEX),U.fetch(url,'index.sig',U.MAX_SIGNATURE)
    finally:
        signal.alarm(0);signal.signal(signal.SIGALRM,previous)
