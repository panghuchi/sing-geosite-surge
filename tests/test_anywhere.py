import ipaddress
import json
from pathlib import Path
import random
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import anywhere_renderer as aw
from convert import build
from publish import prepare


def doc(**fields):
    return {'version':1,'rules':[{key:value} for key,value in fields.items()]}


def render(document,options=None):
    return aw.render(document,'test','test','test',options or {'mode':'strict'})


class AnywhereTests(unittest.TestCase):
    def test_numeric_types_and_no_forced_policy(self):
        artifacts,meta=render(doc(domain_suffix=['example.com'],domain_keyword=['search'],ip_cidr=['10.0.0.0/8','2001:db8::/32']))
        text=artifacts['anywhere/test.arrs']
        self.assertIn('0, 10.0.0.0/8',text)
        self.assertIn('1, 2001:db8::/32',text)
        self.assertIn('2, example.com',text)
        self.assertIn('3, search',text)
        self.assertNotIn('routing =',text)
        self.assertEqual(meta['rules'],4)

    def test_exact_domain_is_never_broadened(self):
        with self.assertRaises(aw.Incompatible):render(doc(domain=['api.example.com']))
        artifacts,meta=render(doc(domain=['api.example.com'],domain_suffix=['example.com']))
        self.assertNotIn('2, api.example.com',artifacts['anywhere/test.arrs'])
        self.assertEqual(meta['rules'],1)

    def test_keyword_can_prove_exact_domain_redundant(self):
        artifacts,meta=render(doc(domain=['api.example.com'],domain_keyword=['example']))
        self.assertEqual(meta['rules'],1)
        self.assertIn('3, example',artifacts['anywhere/test.arrs'])

    def test_children_only_suffix_needs_apex_or_parent_coverage(self):
        with self.assertRaises(aw.Incompatible):render(doc(domain_suffix=['.example.com']))
        artifacts,meta=render(doc(domain=['example.com'],domain_suffix=['.example.com']))
        self.assertIn('2, example.com',artifacts['anywhere/test.arrs'])
        self.assertEqual(meta['rules'],1)
        self.assertEqual(render(doc(domain_suffix=['.api.example.com','example.com']))[1]['rules'],1)

    def test_unsupported_conditions_reject_whole_category(self):
        for fields in ({'domain_regex':['^api']},{'process_name':['App']},{'ip_asn':['1234']}):
            with self.subTest(fields=fields),self.assertRaises(aw.Incompatible):
                render(doc(domain_suffix=['example.com'],**fields))

    def test_compaction_preserves_match_set(self):
        domains=['example.com','api.example.com','sub.api.example.com','other.net']
        artifacts,meta=render(doc(domain_suffix=domains,ip_cidr=['10.0.0.0/9','10.128.0.0/9','10.0.0.0/8']))
        rules=[line.split(', ',1) for line in artifacts['anywhere/test.arrs'].splitlines() if line[:1].isdigit()]
        output_domains=[v for k,v in rules if k=='2']
        output_ips=[ipaddress.ip_network(v) for k,v in rules if k=='0']
        self.assertEqual(meta['rules'],3)
        for host in domains+['x.'+d for d in domains]+['notexample.com','other.net.evil','example.org']:
            match=lambda suffix:host==suffix or host.endswith('.'+suffix)
            self.assertEqual(any(map(match,domains)),any(map(match,output_domains)))
        rng=random.Random(9)
        for _ in range(200):
            address=ipaddress.ip_address(rng.getrandbits(32))
            self.assertEqual(address in ipaddress.ip_network('10.0.0.0/8'),any(address in net for net in output_ips))

    def test_split_keeps_every_rule_and_limits_each_part(self):
        artifacts,meta=render(doc(domain_suffix=['a.com','b.com','c.com']),{'mode':'strict','max_rules':2})
        self.assertEqual(meta['parts'],2)
        self.assertEqual(set(artifacts),{'anywhere/test_01.arrs','anywhere/test_02.arrs'})
        counts=[sum(line[:1].isdigit() for line in text.splitlines()) for text in artifacts.values()]
        self.assertEqual(counts,[2,1])
        for options in ({'mode':'approximate'},{'max_rules':100001},{'max_rules':True}):
            with self.assertRaises(ValueError):render(doc(domain_suffix=['a.com']),options)

    def test_outputs_are_independent_and_rename_is_shared(self):
        source={'id':'fixture','category_map':{'exact':'exact','suffix':'suffix'},
                'documents':{'exact':doc(domain=['api.example.com']),'suffix':doc(domain_suffix=['example.com'])}}
        options={'surge':{'on_incompatible':'error'},'anywhere':{'mode':'strict','on_incompatible':'report'}}
        with tempfile.TemporaryDirectory() as temp,patch('convert.subprocess.run',return_value=SimpleNamespace(stdout='fixture')):
            output=Path(temp)/'out'
            m=build([source],output,outputs=options,renames={'geosite-suffix':'geosite-renamed'})
            self.assertEqual(m['complete'],2)
            self.assertEqual(m['outputs']['anywhere']['complete'],1)
            self.assertTrue((output/'ruleset/geosite-exact.list').exists())
            self.assertFalse((output/'anywhere/geosite-exact.arrs').exists())
            self.assertTrue((output/'anywhere/geosite-renamed.arrs').exists())
            options['anywhere']['on_incompatible']='error'
            with self.assertRaises(ValueError):build([source],Path(temp)/'failed',outputs=options)
            self.assertFalse((Path(temp)/'failed').exists())

    def test_publisher_blocks_anywhere_regressions_without_deleting_old_files(self):
        with tempfile.TemporaryDirectory() as temp:
            old,new=Path(temp)/'old',Path(temp)/'new'
            old.mkdir();new.mkdir();(old/'.git').write_text('fixture')
            (old/'old.arrs').write_text('2, example.com')
            base={'categories':{},'upstream_revision':'fixture','complete':0,'unsupported':0}
            previous=dict(base,outputs={'anywhere':{'categories':{'tag':{'status':'complete'}}}})
            current=dict(base,outputs={'anywhere':{'categories':{'tag':{'status':'unsupported'}},'complete':0,'unsupported':1}})
            (old/'manifest.json').write_text(json.dumps(previous))
            (new/'manifest.json').write_text(json.dumps(current))
            with self.assertRaisesRegex(ValueError,'anywhere compatibility regressed'):prepare(new,old)
            self.assertTrue((old/'old.arrs').exists())
