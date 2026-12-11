"""Compile configurable names and local PNG icons once, independent of rule semantics."""
import base64
import struct
import zlib
from pathlib import Path

MAX_ICON_BYTES = 256 * 1024


def validate_png(data):
    if not data or len(data)>MAX_ICON_BYTES:
        raise ValueError('icon must be nonempty and at most 256 KiB')
    if not data.startswith(b'\x89PNG\r\n\x1a\n') or len(data)<45:
        raise ValueError('icon must be a PNG image')
    position=8
    first=True
    ended=False
    while position<len(data):
        if position+12>len(data):raise ValueError('truncated PNG')
        length=struct.unpack('>I',data[position:position+4])[0]
        kind=data[position+4:position+8]
        end=position+12+length
        if end>len(data):raise ValueError('truncated PNG chunk')
        crc=struct.unpack('>I',data[end-4:end])[0]
        if zlib.crc32(data[position+4:end-4]) & 0xffffffff != crc:raise ValueError('invalid PNG checksum')
        if first:
            if kind!=b'IHDR' or length!=13:raise ValueError('invalid PNG header')
            width,height=struct.unpack('>II',data[position+8:position+16])
            if not (0<width<=4096 and 0<height<=4096):raise ValueError('invalid icon dimensions')
            first=False
        if kind==b'IEND':
            if length!=0 or end!=len(data):raise ValueError('invalid PNG ending')
            ended=True
        position=end
    if not ended:raise ValueError('PNG has no IEND')
    return data


def prepare(config,base_dir):
    if set(config)-{'defaults','targets','notices'}:raise ValueError('unknown presentation fields')
    base_dir=Path(base_dir).resolve()
    cache={}
    def read(relative):
        path=(base_dir/relative).resolve()
        if base_dir not in path.parents:raise ValueError('presentation asset must be inside config directory')
        if path not in cache:cache[path]=path.read_bytes()
        return cache[path]
    def item(settings):
        unknown=set(settings)-{'name','icon_light','icon_dark'}
        if unknown:raise ValueError('unknown presentation options: '+repr(unknown))
        result={}
        if 'name' in settings:
            name=settings['name']
            if not isinstance(name,str) or not name.strip() or len(name)>128 or any(c in name for c in '\r\n'):
                raise ValueError('invalid display name')
            result['name']=name
        for field,header in (('icon_light','icon-light'),('icon_dark','icon-dark')):
            if field in settings:
                result[header]=base64.b64encode(validate_png(read(settings[field]))).decode('ascii')
        return result
    notices={}
    for name,path in config.get('notices',{}).items():
        if '..' in Path(name).parts or Path(name).is_absolute():raise ValueError('invalid notice path')
        notices['licenses/'+name]=read(path).decode('utf-8')
    return {'defaults':item(config.get('defaults',{})),
            'targets':{tag:item(settings) for tag,settings in config.get('targets',{}).items()},
            'notices':notices}


def for_target(prepared,tag):
    return {**prepared.get('defaults',{}),**prepared.get('targets',{}).get(tag,{})}
