#!/usr/bin/env python3
"""Load configured sources, merge normalized rules, and assemble Surge outputs."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from sources import load_sources
from merging import merge_category
from aggregation import project_sources
from source_selection import select as select_sources, source_mode, validate as validate_selection
from presentation import prepare as prepare_presentation, for_target


from surge_renderer import convert, Unsupported
from exporters import EXPORTERS


def write_lines(path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def build(loaded_sources, output, binary='sing-box', workers=4, strict=True, aliases=None,
          base_url='https://raw.githubusercontent.com/panghuchi/sing-geosite-surge/rules',
          output_paths=None, renames=None, outputs=None, presentation=None):
    """Resolve names, select client sources, merge, then render each client under its configured policies."""
    base_url = base_url.rstrip('/')
    presentation = presentation or {}
    output_paths, renames = output_paths or {}, renames or {}
    outputs = outputs or {'surge': {'on_incompatible': 'error' if strict else 'report'}}
    if any(name not in EXPORTERS for name in outputs) or 'surge' not in outputs:
        raise ValueError('configure known exporters and retain surge for existing subscriptions')
    for name, options in outputs.items():
        if options.get('on_incompatible', 'report') not in ('error', 'report'):
            raise ValueError('on_incompatible must be error or report')
        EXPORTERS[name].validate_options(options)
    if any(not re.fullmatch(r'[a-z0-9@!_-]+(?:/[a-z0-9@!_-]+)*', path) for path in output_paths.values()):
        raise ValueError('invalid output path')
    output = Path(output).resolve()
    if output.exists():
        raise ValueError('output must be a new directory; existing output is never overwritten')
    targets = sorted({target for source in loaded_sources for target in source['category_map']})
    if not targets:
        raise ValueError('no configured targets')
    metadata = [{k:v for k,v in source.items() if k not in ('documents','category_map')} for source in loaded_sources]
    revision = hashlib.sha256(json.dumps(metadata, sort_keys=True).encode()).hexdigest()
    version = subprocess.run([binary, 'version'], check=True, capture_output=True, text=True).stdout.splitlines()[0]
    def plan_target(target):
        tag = target if target in output_paths or target.startswith(('geosite-', 'geoip-')) else 'geosite-' + target
        return tag, {'target':target, 'identity':tag, 'stem':output_paths.get(target,tag)}
    plans = dict(map(plan_target, targets))
    for alias, original in (aliases or {}).items():
        if not re.fullmatch(r'geosite-[a-z0-9@!_-]+', alias) or original not in plans or alias in plans:
            raise ValueError('invalid category alias: ' + alias)
        plans[alias] = dict(plans[original], alias_of=original, stem=plans[original]['stem'].replace(original,alias))
    for original, renamed in renames.items():
        if original not in plans or renamed in plans or not re.fullmatch(r'[a-z0-9@!_-]+', renamed):
            raise ValueError('invalid target rename: ' + original + ' -> ' + renamed)
        plan = plans.pop(original)
        stem = plan['stem'].replace(original,renamed)
        if stem == plan['stem']:
            raise ValueError('rename must change output path')
        plans[renamed] = dict(plan, stem=stem, replaces=original)
    if len({plan['stem'] for plan in plans.values()}) != len(plans):
        raise ValueError('duplicate output paths')
    validate_selection(loaded_sources, outputs, plans)
    with tempfile.TemporaryDirectory(prefix='rules-build-') as temp:
        publish = Path(temp)/'publish'
        publish.mkdir()
        results = {}
        artifact_paths = {}
        for name, options in outputs.items():
            exporter = EXPORTERS[name]
            entries = {}
            def merge_plan(item):
                tag, plan = item
                selected = select_sources(loaded_sources, name, options, tag, plan['target'])
                return tag, merge_category(plan['target'], selected) if selected else None
            with ThreadPoolExecutor(max_workers=workers) as pool:
                merged = dict(pool.map(merge_plan, plans.items()))
            for tag, plan in plans.items():
                if merged[tag] is None:
                    continue
                document, contributions = merged[tag]
                try:
                    artifacts, entry = exporter.render(document,tag,plan['stem'],plan['identity'],dict(options,presentation=for_target(presentation,tag)))
                except exporter.Incompatible as error:
                    artifacts = {}
                    entry = {'status':'unsupported', 'reason':str(error)}
                    if hasattr(error, 'details'):
                        entry['issues'] = error.details
                entry['contributions'] = contributions
                entry['source_mode'] = source_mode(options, tag)
                entry['source_selection'] = 'override' if tag in options.get('source_overrides', {}) else 'default'
                entry.update({k:plan[k] for k in ('alias_of','replaces') if k in plan})
                entries[tag] = entry
                for path, content in artifacts.items():
                    if path in artifact_paths and artifact_paths[path] != content:
                        raise ValueError('conflicting output artifact: '+path)
                    artifact_paths[path] = content
            failures = {tag:e['reason'] for tag,e in entries.items() if e['status']!='complete'}
            complete = len(entries)-len(failures)
            if options.get('on_incompatible', 'report')=='error' and failures:
                raise Unsupported(name+' publication blocked: '+json.dumps(failures,ensure_ascii=False))
            results[name] = {'mode':options.get('mode',exporter.DEFAULT_MODE),
                             'source_mode':options.get('source_mode', 'merge'), 'complete':complete,
                             'unsupported':len(failures),
                             'with_skipped':sum(bool(e.get('skipped_rules')) for e in entries.values()),
                             'categories':entries}
            for path, content in exporter.finalize(entries,base_url).items():
                artifact_paths[path] = content
        # Preserve the original Surge manifest contract for existing consumers.
        surge = results['surge']
        if not surge['complete']:
            raise Unsupported('no complete Surge categories')
        manifest = {'upstream':'config.json', 'upstream_revision':revision, 'decoder':version,
                    'complete':surge['complete'], 'unsupported':surge['unsupported'], 'sources':metadata,
                    'categories':surge['categories'], 'outputs':results}
        artifact_paths.update(presentation.get('notices',{}))
        for path, content in artifact_paths.items():
            write_lines(publish/path,[content.rstrip()])
        for source in loaded_sources:
            for name, content in source.get('notices',{}).items():
                write_lines(publish/'licenses'/source['id']/Path(name).name,[content.rstrip()])
        (publish/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        report = ['# Conversion report','',f'Source fingerprint: {revision}','']
        for name, result in results.items():
            report += ['## '+name,'',f"Generated: {result['complete']}; with skipped conditions: {result['with_skipped']}; incompatible (not published): {result['unsupported']}.",'']
            report += ['Source mode: '+result['source_mode']+' (first available source only).' if result['source_mode'] == 'first' else 'Source mode: merge (union of configured sources).', '']
            if name == 'anywhere' and result['mode'] == 'domain-suffix':
                report += ['Exact domains are mapped to suffixes (including subdomains). Unsupported conditions follow the configured error/skip policy; skipped entries are listed below.', '']
            if name=='surge':
                report += ['SCRIPT categories require [Regex Support](regex-support.sgmodule) and enabled Surge scripting.','']
            report += ['| Category | Files | Status | Sources |','| --- | --- | --- | --- |']
            for tag,entry in result['categories'].items():
                paths = entry.get('files',[]) or [entry[k] for k in ('ruleset','domainset') if k in entry]
                links = ', '.join(f'[{path}]({path})' for path in paths) or '—'
                status = 'complete' + (' (SCRIPT)' if entry.get('script') else '') if entry['status']=='complete' else 'incompatible'
                if entry.get('skipped_rules'):
                    status = f"partial coverage (skipped {entry['skipped_rules']})"
                source_ids = ', '.join(item['id'] for item in entry['contributions'])
                report.append(f"| {tag} | {links} | {status} | {source_ids} ({entry['source_selection']}) |")
            for tag,entry in result['categories'].items():
                expanded = entry.get('transformations', {}).get('exact_domain_to_suffix', [])
                if expanded:
                    report += ['', '### '+tag+' — domain expansion', '', f'{len(expanded)} exact domains mapped to suffixes:', '', '```text', *expanded, '```']
                skipped = entry.get('skipped', {})
                if skipped.get('counts'):
                    report += ['', '### '+tag+' — skipped conditions', '', f"Partial coverage: {entry['skipped_rules']} unsupported conditions omitted."]
                    for kind, values in skipped['values'].items():
                        report += ['', f'#### {kind} ({len(values)})', '', '```text', *values, '```']
                if entry['status']!='complete':
                    report += ['', '### '+tag,'','```text',entry['reason'],'```']
                    for kind, values in entry.get('issues', {}).get('values', {}).items():
                        report += ['', f'#### {kind} ({len(values)})', '', '```text', *values, '```']
            report.append('')
        report += ['## Source contributions','','Counts are canonical rule atoms, not newly covered hostnames.','',
                   '| Category | Source | Entries | Added entries |','| --- | --- | --- | --- |']
        for tag,entry in surge['categories'].items():
            if entry.get('alias_of'):continue
            for item in entry.get('contributions',[]):
                report.append(f"| {tag} | {item['id']} | {item.get('entries','missing')} | {item.get('added_entries','—')} |")
        write_lines(publish/'README.md',report)
        output.parent.mkdir(parents=True,exist_ok=True)
        shutil.copytree(publish,output)
    print('; '.join(f"{name}: {r['complete']} generated, {r['with_skipped']} with skipped conditions, {r['unsupported']} incompatible" for name,r in results.items()))
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default='config.json')
    parser.add_argument('--output', default='dist')
    parser.add_argument('--sing-box', default='sing-box')
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--strict', action='store_true')
    args = parser.parse_args()
    try:
        config = json.loads(Path(args.config).read_text(encoding='utf-8'))
        categories = config.get('categories')
        if not isinstance(categories, list) or not categories or not all(isinstance(name, str) for name in categories):
            raise ValueError('configure a nonempty categories array')
        sources = load_sources(config['sources'], categories, binary=args.sing_box)
        sources = project_sources(sources, config.get('aggregations', []))
        build(sources, args.output, args.sing_box, args.workers,
              args.strict or config.get('strict', True), config.get('aliases'),
              config.get('publish_base_url', 'https://raw.githubusercontent.com/panghuchi/sing-geosite-surge/rules'), config.get('output_paths'), config.get('renames'), config.get('outputs'),
              prepare_presentation(config.get('presentation',{}), Path(args.config).resolve().parent))
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f'Build failed (no publication): {error}\n')


if __name__ == '__main__':
    main()
