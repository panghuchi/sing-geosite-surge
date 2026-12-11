"""ARRS exporter with explicit domain expansion and no implicit condition loss."""
from collections import Counter
import ipaddress
import re
from merging import rule_entries
import base64
from presentation import validate_png


DEFAULT_MODE = 'strict'

def issue_summary(issues):
    counts = Counter(kind for kind, value in issues)
    values = {kind: [v for k, v in issues if k == kind] for kind in counts}
    return {'counts': dict(counts), 'values': values,
            'examples': {kind: items[:5] for kind, items in values.items()}}


class Incompatible(ValueError):
    def __init__(self, issues):
        self.details = issue_summary(issues)
        super().__init__('Unsupported conditions: ' + '; '.join(f'{kind}: {count}' for kind, count in self.details['counts'].items()) + '. Examples: ' + repr(self.details['examples']))


def validate_options(options):
    if options.get('mode','strict') not in ('strict', 'domain-suffix'):
        raise ValueError('Anywhere mode must be strict or domain-suffix')
    if options.get('on_unsupported', 'error') not in ('error', 'skip'):
        raise ValueError('Anywhere on_unsupported must be error or skip')
    limit = options.get('max_rules',100000)
    if isinstance(limit,bool) or not isinstance(limit,int) or not 1 <= limit <= 100000:
        raise ValueError('Anywhere max_rules must be 1..100000')


def host(value):
    if not re.fullmatch(r'[a-z0-9_-]+(?:\.[a-z0-9_-]+)*',value):
        raise ValueError('invalid .arrs hostname: '+repr(value))
    return value


def covered(domain,suffixes,keywords):
    labels=domain.split('.')
    return any('.'.join(labels[i:]) in suffixes for i in range(len(labels))) or any(k in domain for k in keywords)


def render(document,tag,stem,identity,options):
    validate_options(options)
    appearance=options.get('presentation',{})
    display_name=appearance.get('name',tag)
    if not isinstance(display_name,str) or not display_name.strip() or any(c in display_name for c in '\r\n'):
        raise ValueError('invalid Anywhere display name')
    icons=[]
    for key in ('icon-light','icon-dark'):
        if key in appearance:
            validate_png(base64.b64decode(appearance[key],validate=True))
            icons.append(key+' = '+appearance[key])
    atoms=rule_entries(document)
    suffixes={host(v) for k,v in atoms if k=='domain_suffix' and not v.startswith('.')}
    exact={host(v) for k,v in atoms if k=='domain'}
    keywords={v for k,v in atoms if k=='domain_keyword'}
    if any(not k or any(c in k for c in '\r\n,') for k in keywords):
        raise ValueError('invalid .arrs keyword')
    dotted={host(v[1:]) for k,v in atoms if k=='domain_suffix' and v.startswith('.')}
    # Exact apex + children-only suffix is exactly the native suffix predicate.
    suffixes.update(dotted & exact)
    expanded = sorted(domain for domain in exact if not covered(domain, suffixes, keywords))
    if options.get('mode', DEFAULT_MODE) == 'domain-suffix':
        suffixes.update(exact)
    else:
        expanded = []
    issues=[]
    for domain in sorted(exact):
        if not covered(domain,suffixes,keywords):
            issues.append(('exact_domain',domain))
    for domain in sorted(dotted):
        if not covered(domain,suffixes,keywords):
            issues.append(('children_only_suffix',domain))
    for kind,value in sorted(atoms):
        if kind in ('domain_regex','process_name','ip_asn'):
            issues.append((kind,value))
    if issues and options.get('on_unsupported', 'error') == 'error':
        raise Incompatible(issues)
    # Parent suffixes and keywords can make other suffixes redundant, without broadening.
    minimal={s for s in suffixes if not any('.'.join(s.split('.')[i:]) in suffixes for i in range(1,len(s.split('.')))) and not any(k in s for k in keywords)}
    rows=[(2,s) for s in sorted(minimal)] + [(3,k) for k in sorted(keywords)]
    for version,code in ((4,0),(6,1)):
        networks=[ipaddress.ip_network(v) for k,v in atoms if k=='ip_cidr' and ipaddress.ip_network(v).version==version]
        rows += [(code,str(n)) for n in ipaddress.collapse_addresses(networks)]
    rows=sorted(set(rows))
    if not rows:
        # Never publish an empty subscription when every condition was skipped.
        raise Incompatible(issues)
    limit=options.get('max_rules',100000)
    chunks=[rows[i:i+limit] for i in range(0,len(rows),limit)]
    artifacts={}
    for index,chunk in enumerate(chunks,1):
        suffix=f'_{index:02d}' if len(chunks)>1 else ''
        path='anywhere/'+stem+suffix+'.arrs'
        name=display_name+(f' ({index}/{len(chunks)})' if len(chunks)>1 else '')
        description = '# Exact domains are mapped to suffixes (including subdomains).' if options.get('mode', DEFAULT_MODE) == 'domain-suffix' else '# Exact-domain matching is not broadened.'
        coverage = f'# Skipped unsupported conditions: {len(issues)}; see manifest.json and README.md.' if issues else '# No skipped conditions.'
        lines=['# Anywhere Routing Rule Set', description, coverage, f'name = {name}']+icons
        lines += [f'{kind}, {value}' for kind,value in chunk]
        artifacts[path]='\n'.join(lines)+'\n'
    metadata={'status':'complete','rules':len(rows),'files':list(artifacts),'parts':len(chunks),
              'display_name':display_name,'icons':[key for key in ('icon-light','icon-dark') if key in appearance],
              'source_rules':len(atoms), 'skipped_rules':len(issues), 'skipped':issue_summary(issues),
              'coverage':'partial' if issues else 'complete',
              'redundant_rules_removed':len(atoms)-len(issues)-len(rows),
              'transformations': {'exact_domain_to_suffix': expanded}}
    return artifacts,metadata


def finalize(entries,base_url):
    return {}
