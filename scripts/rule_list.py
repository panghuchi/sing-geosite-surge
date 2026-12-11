"""Strict reader for policy-free Surge/Mihomo classical rule lists."""
import csv
import hashlib
import ipaddress
from urllib.parse import quote

FIELDS = {'DOMAIN': 'domain', 'DOMAIN-SUFFIX': 'domain_suffix',
          'DOMAIN-KEYWORD': 'domain_keyword', 'DOMAIN-REGEX': 'domain_regex',
          'PROCESS-NAME': 'process_name', 'IP-ASN': 'ip_asn',
          'IP-CIDR': 'ip_cidr', 'IP-CIDR6': 'ip_cidr'}


def parse(data):
    rules = []
    for number, line in enumerate(data.decode('utf-8-sig').splitlines(), 1):
        line = line.strip()
        if not line or line.startswith(('#', '//')):
            continue
        try:
            row = [part.strip() for part in next(csv.reader([line], strict=True))]
        except csv.Error as error:
            raise ValueError(f'rule list line {number}: invalid CSV') from error
        kind = row[0]
        if kind not in FIELDS or len(row) not in (2, 3) or not row[1]:
            raise ValueError(f'rule list line {number}: unsupported rule {line!r}')
        # Resolution hints do not change the normalized address predicate.
        if len(row) == 3 and (kind not in ('IP-CIDR', 'IP-CIDR6', 'IP-ASN') or row[2] != 'no-resolve'):
            raise ValueError(f'rule list line {number}: unsupported option or policy')
        if kind in ('IP-CIDR', 'IP-CIDR6'):
            network = ipaddress.ip_network(row[1], strict=False)
            if network.version != (6 if kind == 'IP-CIDR6' else 4):
                raise ValueError(f'rule list line {number}: wrong IP family')
        if kind == 'IP-ASN' and not row[1].isdigit():
            raise ValueError(f'rule list line {number}: invalid ASN')
        rules.append({FIELDS[kind]: [row[1]]})
    if not rules:
        raise ValueError('empty rule list')
    return {'version': 1, 'rules': rules}


def load(config, categories, fetch, binary):
    template = config.get('url_template')
    if template is not None and '{category}' not in template:
        raise ValueError('rule-list template needs {category}')
    if template is None and len(set(categories)) != 1:
        raise ValueError('a fixed rule-list URL must map to exactly one category')
    documents, files = {}, {}
    for category in sorted(set(categories)):
        url = template.replace('{category}', quote(category, safe='')) if template else config['url']
        data = fetch(url)
        documents[category] = parse(data)
        files[category] = {'url': url, 'sha256': hashlib.sha256(data).hexdigest()}
    return documents, {'files': files}
