"""Surge exporter for normalized rules. No source loading or aggregation."""
import hashlib
import ipaddress
import re
from regex_tools import native_rules, script_source, RegexUnsupported
import json

DEFAULT_MODE = 'native'

class Unsupported(ValueError):
    pass


def values(value):
    return value if isinstance(value, list) else [value]


def safe_value(value, spaces=False):
    if not isinstance(value, str) or not value or any((c.isspace() and not (spaces and c == ' ')) or c in ',#;' for c in value):
        raise Unsupported('invalid rule value: ' + repr(value))
    return value


def hostname(value):
    value = safe_value(value).lower()
    if not re.fullmatch(r'[a-z0-9_-]+(?:\.[a-z0-9_-]+)*', value):
        raise Unsupported('unsupported hostname: ' + repr(value))
    return value


def convert(document, regex_handler=None):
    if document.get('version') not in (1, 2, 3, 4):
        raise Unsupported('unknown rule-set version')
    if set(document) - {'version', 'rules'}:
        raise Unsupported('unknown top-level fields')
    rules = document.get('rules')
    if not isinstance(rules, list) or not rules:
        raise Unsupported('empty or invalid rule-set')
    lines, domains, errors = set(), set(), []
    pure = True
    for rule in rules:
        if not isinstance(rule, dict):
            raise Unsupported('invalid rule object')
        unknown = set(rule) - {'type', 'invert', 'domain', 'domain_suffix', 'domain_keyword', 'domain_regex', 'ip_cidr', 'process_name', 'ip_asn'}
        if unknown or rule.get('type', 'default') != 'default' or rule.get('invert', False) is not False:
            raise Unsupported('unsupported conditions: ' + repr(rule))
        if not any(rule.get(k) for k in ('domain', 'domain_suffix', 'domain_keyword', 'domain_regex', 'ip_cidr', 'process_name', 'ip_asn')):
            raise Unsupported('empty rule would match all traffic')
        for process in values(rule.get('process_name', [])):
            lines.add('PROCESS-NAME,' + safe_value(process, spaces=True))
        for asn in values(rule.get('ip_asn', [])):
            if not str(asn).isdigit() or not 0 < int(asn) <= 4294967295:
                raise Unsupported('invalid ASN')
            lines.add('IP-ASN,' + str(int(asn)) + ',no-resolve')
        if rule.get('ip_cidr'):
            if any(rule.get(k) for k in ('domain', 'domain_suffix', 'domain_keyword', 'domain_regex')):
                raise Unsupported('mixed IP/domain conditions need explicit logical conversion')
            for cidr in values(rule['ip_cidr']):
                try:
                    network = ipaddress.ip_network(cidr, strict=False)
                except (ValueError, TypeError) as error:
                    raise Unsupported('invalid IP prefix: ' + repr(cidr)) from error
                kind = 'IP-CIDR' if network.version == 4 else 'IP-CIDR6'
                lines.add(f'{kind},{network},no-resolve')
        for key in ('domain', 'domain_suffix', 'domain_keyword', 'domain_regex'):
            for value in values(rule.get(key, [])):
                if key == 'domain':
                    value = hostname(value)
                    lines.add('DOMAIN,' + value)
                    domains.add(value)
                elif key == 'domain_suffix':
                    # sing-box: .example.com excludes the apex; example.com includes it.
                    leading_dot = isinstance(value, str) and value.startswith('.')
                    value = hostname(value[1:] if leading_dot else value)
                    if leading_dot:
                        lines.add('DOMAIN-WILDCARD,*.' + value)
                        pure = False
                    else:
                        lines.add('DOMAIN-SUFFIX,' + value)
                        domains.add('.' + value)
                elif key == 'domain_keyword':
                    lines.add('DOMAIN-KEYWORD,' + safe_value(value))
                    pure = False
                else:
                    try:
                        lines.update(native_rules(value))
                    except RegexUnsupported:
                        if regex_handler is None:
                            errors.append(value)
                        else:
                            lines.add('SCRIPT,' + regex_handler(value))
    if errors:
        raise Unsupported('domain_regex has no general equivalent in Surge: ' + json.dumps(errors, ensure_ascii=False))
    # An explicit apex plus a dotted suffix is equivalent to Surge DOMAIN-SUFFIX.
    apexes = {line[7:] for line in lines if line.startswith('DOMAIN,')}
    for apex in apexes:
        wildcard = 'DOMAIN-WILDCARD,*.' + apex
        if wildcard in lines:
            lines.remove(wildcard)
            lines.discard('DOMAIN,' + apex)
            lines.add('DOMAIN-SUFFIX,' + apex)
            domains.discard(apex)
            domains.add('.' + apex)
    pure = all(line.startswith(('DOMAIN,', 'DOMAIN-SUFFIX,')) for line in lines)
    if not lines:
        raise Unsupported('empty conversion')
    return sorted(lines), sorted(domains) if pure else None



def compact_domains(lines):
    suffixes = {line.partition(',')[2] for line in lines if line.startswith('DOMAIN-SUFFIX,')}

    def covered(name):
        while '.' in name:
            name = name.split('.', 1)[1]
            if name in suffixes:
                return True
        return False

    for line in lines:
        kind, _, name = line.partition(',')
        if kind == 'DOMAIN' and (name in suffixes or covered(name)):
            continue
        if kind == 'DOMAIN-SUFFIX' and covered(name):
            continue
        yield line


def render(document, tag, stem, identity, options):
    patterns = []
    script_name = 'srs-regex-' + hashlib.sha256(identity.encode()).hexdigest()[:16]
    def handle_regex(pattern):
        try:
            script_source([pattern])
        except (RegexUnsupported, re.error) as error:
            raise Unsupported(str(error)) from error
        patterns.append(pattern)
        return script_name
    lines, domains = convert(document, handle_regex)
    if tag in options.get('compact_domain_targets', []):
        lines = list(compact_domains(lines))
        if domains is not None:
            domains = sorted(line.partition(',')[2] if line.startswith('DOMAIN,')
                             else '.' + line.partition(',')[2] for line in lines)
    rulepath = 'ruleset/' + stem + '.list'
    artifacts = {rulepath: '\n'.join(lines) + '\n'}
    entry = {'status':'complete', 'rules':len(lines), 'ruleset':rulepath}
    if patterns:
        scriptpath = 'scripts/' + script_name + '.js'
        artifacts[scriptpath] = script_source(patterns)
        entry.update(script=scriptpath, script_name=script_name, requires_module='regex-support.sgmodule', regex_patterns=sorted(set(patterns)))
    if domains is not None:
        domainpath = 'domainset/' + stem + '.txt'
        artifacts[domainpath] = '\n'.join(domains) + '\n'
        entry['domainset'] = domainpath
    return artifacts, entry


def finalize(entries, base_url):
    module = ['#!name=Sing Geosite Regex Support',
              '#!desc=Registers hostname regex matchers used by SRS RULE-SETs. Enable scripting. No routing, DNS, or MITM settings.', '', '[Script]']
    names = set()
    for entry in entries.values():
        if entry.get('script_name') and entry['script_name'] not in names:
            names.add(entry['script_name'])
            module.append(entry['script_name'] + ' = type=rule,script-path=' + base_url + '/' + entry['script'] + ',script-update-interval=86400,engine=jsc')
    return {'regex-support.sgmodule':'\n'.join(module)+'\n'} if names else {}


Incompatible = Unsupported


def validate_options(options):
    if options.get('mode', 'native') != 'native':
        raise ValueError('unknown Surge export mode')
