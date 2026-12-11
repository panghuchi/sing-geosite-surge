import base64
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zlib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from presentation import prepare,for_target,validate_png,MAX_ICON_BYTES
import anywhere_renderer


def png():
    def chunk(kind,data):
        return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',1,1,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(b'\x00\xff\x66\x00\xff'))+chunk(b'IEND',b'')


class PresentationTests(unittest.TestCase):
    def test_default_and_target_metadata_are_configurable(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'icon.png').write_bytes(png());(root/'LICENSE').write_text('license fixture')
            compiled=prepare({'defaults':{'icon_light':'icon.png','icon_dark':'icon.png'},'targets':{'geosite-reddit':{'name':'Reddit'}},'notices':{'icons/LICENSE':'LICENSE'}},root)
            metadata=for_target(compiled,'geosite-reddit')
            self.assertEqual(metadata['name'],'Reddit')
            self.assertEqual(base64.b64decode(metadata['icon-light']),png())
            self.assertEqual(compiled['notices']['licenses/icons/LICENSE'],'license fixture')
            self.assertEqual(set(for_target(compiled,'other')),{'icon-light','icon-dark'})

    def test_display_name_and_icons_do_not_change_rule_body_or_path(self):
        document={'version':1,'rules':[{'domain_suffix':['reddit.com']}]}
        plain,unused=anywhere_renderer.render(document,'geosite-reddit','geosite-reddit','same',{})
        data=base64.b64encode(png()).decode()
        decorated,meta=anywhere_renderer.render(document,'geosite-reddit','geosite-reddit','same',{'presentation':{'name':'Reddit','icon-light':data,'icon-dark':data}})
        path='anywhere/geosite-reddit.arrs'
        self.assertIn('name = Reddit\n',decorated[path])
        self.assertIn('icon-light = '+data,decorated[path])
        self.assertIn('icon-dark = '+data,decorated[path])
        body=lambda text:[row for row in text.splitlines() if row[:1].isdigit()]
        self.assertEqual(body(plain[path]),body(decorated[path]))
        self.assertEqual(meta['display_name'],'Reddit')

    def test_each_part_has_metadata(self):
        data=base64.b64encode(png()).decode()
        document={'version':1,'rules':[{'domain_suffix':['one.com','two.com']}]}
        artifacts,meta=anywhere_renderer.render(document,'tag','tag','tag',{'max_rules':1,'presentation':{'name':'Sites','icon-light':data}})
        self.assertIn('name = Sites (1/2)',artifacts['anywhere/tag_01.arrs'])
        self.assertIn('icon-light = '+data,artifacts['anywhere/tag_02.arrs'])

    def test_invalid_and_oversize_images_and_header_injection_fail(self):
        for data in (b'',b'not PNG',b'x'*(MAX_ICON_BYTES+1),png()[:-1],png()[:-4]+b'xxxx'):
            with self.subTest(size=len(data)),self.assertRaises(ValueError):validate_png(data)
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(ValueError):prepare({'defaults':{'name':'Reddit\nname = Other'}},root)
            with self.assertRaises(ValueError):prepare({'defaults':{'icon_light':'../outside.png'}},root)

    def test_project_config_covers_names_and_valid_images(self):
        root=Path(__file__).resolve().parents[1]
        config=json.loads((root/'config.json').read_text())
        compiled=prepare(config['presentation'],root)
        self.assertEqual(for_target(compiled,'geosite-reddit')['name'],'Reddit')
        self.assertEqual(for_target(compiled,'geosite-ai-!cn')['name'],'Global AI')
        self.assertTrue(all(item['name'].isascii() for item in compiled['targets'].values()))
