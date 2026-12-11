import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from convert import build
from sources import load_sources
from rule_list import parse
from aggregation import project_sources


def source(identity, rules, **extra):
    return {'id': identity, 'documents': {'test': {'version': 1, 'rules': rules}},
            'category_map': {'test': 'test'}, **extra}


class ClientSourcesTests(unittest.TestCase):
    def build(self, sources, options=None, **extra):
        options = options or {'surge': {}, 'anywhere': {'source_overrides': {'geosite-test': ['native']}}}
        with tempfile.TemporaryDirectory() as temp, patch('convert.subprocess.run', return_value=SimpleNamespace(stdout='test')):
            output = Path(temp) / 'dist'
            manifest = build(sources, output, outputs=options, **extra)
            files = {str(p.relative_to(output)): p.read_text() for p in output.rglob('*') if p.is_file()}
        return manifest, files

    def fixtures(self):
        return [source('full', [{'domain': ['api.original.com']}]),
                source('native', [{'domain_suffix': ['native.com']}], outputs=['anywhere'])]

    def test_client_selection_preserves_surge_and_records_provenance(self):
        sources = project_sources(self.fixtures(), [])
        manifest, files = self.build(sources)
        self.assertIn('DOMAIN,api.original.com', files['ruleset/geosite-test.list'])
        self.assertNotIn('native.com', files['ruleset/geosite-test.list'])
        self.assertIn('2, native.com', files['anywhere/geosite-test.arrs'])
        self.assertNotIn('original.com', files['anywhere/geosite-test.arrs'])
        entry = manifest['outputs']['anywhere']['categories']['geosite-test']
        self.assertEqual([c['id'] for c in entry['contributions']], ['native'])
        self.assertEqual(entry['source_selection'], 'override')
        self.assertIn('native (override)', files['README.md'])

    def test_override_uses_final_renamed_tag(self):
        options = {'surge': {}, 'anywhere': {'source_overrides': {'geosite-renamed': ['native']}}}
        manifest, files = self.build(self.fixtures(), options, renames={'geosite-test': 'geosite-renamed'})
        self.assertIn('anywhere/geosite-renamed.arrs', files)

    def test_missing_unknown_and_ineligible_sources_fail_closed(self):
        for selected in (['typo'], ['native', 'absent'], [], ['native', 'native']):
            with self.subTest(selected=selected), self.assertRaises(ValueError):
                self.build(self.fixtures(), {'surge': {}, 'anywhere': {'source_overrides': {'geosite-test': selected}}})
        rows = self.fixtures()
        rows[1]['outputs'] = ['surge']
        with self.assertRaisesRegex(ValueError, 'unavailable'):
            self.build(rows)
        rows = self.fixtures()
        rows[1]['documents'] = {}
        with self.assertRaisesRegex(ValueError, 'unavailable'):
            self.build(rows)

    def test_unknown_target_and_client_fail(self):
        with self.assertRaises(ValueError):
            self.build(self.fixtures(), {'surge': {}, 'anywhere': {'source_overrides': {'geosite-typo': ['native']}}})
        rows = self.fixtures()
        rows[1]['outputs'] = ['typo']
        with self.assertRaises(ValueError):
            self.build(rows)

    def test_override_still_rejects_entire_incompatible_target(self):
        rows = self.fixtures()
        rows[1]['documents']['test']['rules'].append({'domain': ['exact.other.com']})
        manifest, files = self.build(rows)
        self.assertEqual(manifest['outputs']['anywhere']['unsupported'], 1)
        self.assertNotIn('anywhere/geosite-test.arrs', files)
        self.assertEqual(manifest['complete'], 1)

    def test_multiple_selected_sources_merge_and_deduplicate(self):
        rows = self.fixtures() + [source('second', [{'domain_suffix': ['native.com', 'second.com']}], outputs=['anywhere'])]
        options = {'surge': {}, 'anywhere': {'source_overrides': {'geosite-test': ['native', 'second']}}}
        manifest, files = self.build(rows, options)
        self.assertEqual(manifest['outputs']['anywhere']['categories']['geosite-test']['rules'], 2)

    def test_adapter_download_hash_and_target_mapping(self):
        configs = [{'id': 'list', 'format': 'classical-rule-list', 'url_template': 'https://example.org/{category}.list',
                    'targets': {'test': 'Upstream'}, 'outputs': ['anywhere']}]
        urls = []
        def fetch(url):
            urls.append(url)
            return b'# comment\nDOMAIN,api.example.com\nDOMAIN-SUFFIX,example.com\nIP-CIDR,10.0.0.0/8,no-resolve\n'
        loaded = load_sources(configs, ['ignored'], fetch)
        self.assertEqual(urls, ['https://example.org/Upstream.list'])
        self.assertEqual(loaded[0]['outputs'], ['anywhere'])
        self.assertEqual(len(loaded[0]['files']['Upstream']['sha256']), 64)
        self.assertEqual(loaded[0]['documents']['test']['rules'][0], {'domain': ['api.example.com']})

    def test_rule_list_never_skips_unknown_rules_or_policies(self):
        for text in ('USER-AGENT,App', 'AND,((DOMAIN,a.com))', 'DOMAIN,a.com,Proxy',
                     'IP-CIDR,10.0.0.0/8,bad', 'IP-CIDR6,10.0.0.0/8', '# empty'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse(text.encode())
        parsed = parse(b'DOMAIN-REGEX,^api\nPROCESS-NAME,App\nIP-ASN,1234,no-resolve')
        self.assertEqual(len(parsed['rules']), 3)


class SourceModeTests(unittest.TestCase):
    build = ClientSourcesTests.build
    def test_first_mode_isolates_surge_while_anywhere_merges(self):
        rows = [source('base', [{'domain_suffix': ['base.example']}]),
                source('supplement', [{'domain_suffix': ['extra.example']}])]
        options = {'surge': {'source_mode': 'first'}, 'anywhere': {'source_mode': 'merge'}}
        manifest, files = self.build(project_sources(rows, []), options)
        self.assertNotIn('extra.example', files['ruleset/geosite-test.list'])
        self.assertIn('extra.example', files['anywhere/geosite-test.arrs'])
        self.assertEqual([c['id'] for c in manifest['categories']['geosite-test']['contributions']], ['base'])
        self.assertEqual(len(manifest['outputs']['anywhere']['categories']['geosite-test']['contributions']), 2)
        self.assertIn('first available source only', files['README.md'])

    def test_first_mode_skips_missing_optional_documents(self):
        rows = [source('missing', []), source('available', [{'domain_suffix': ['available.example']}])]
        rows[0]['documents'] = {}
        manifest, files = self.build(rows, {'surge': {'source_mode': 'first'}})
        self.assertEqual(manifest['categories']['geosite-test']['contributions'][0]['id'], 'available')

    def test_first_mode_with_override_preserves_target_specific_source(self):
        rows = [source('base', [{'domain_suffix': ['base.example']}]),
                source('catalog', [{'domain_suffix': ['catalog.example']}])]
        options = {'surge': {'source_mode': 'first', 'source_overrides': {'geosite-test': ['catalog']}}}
        manifest, files = self.build(rows, options)
        self.assertIn('catalog.example', files['ruleset/geosite-test.list'])
        self.assertNotIn('base.example', files['ruleset/geosite-test.list'])
        with self.assertRaisesRegex(ValueError, 'source_mode'):
            self.build(rows, {'surge': {'source_mode': 'typo'}})
