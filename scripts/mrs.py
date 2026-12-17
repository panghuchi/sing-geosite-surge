"""Decode Mihomo domain MRS files into exact domains and suffixes."""
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile


def load_mrs(config, categories, fetch, binary):
    if len(set(categories)) != 1:
        raise ValueError('a fixed MRS URL must map to exactly one category')
    url = config['url']
    data = fetch(url)
    with tempfile.TemporaryDirectory(prefix='mrs-domain-') as directory:
        source = Path(directory) / 'source.mrs'
        output = Path(directory) / 'domains.txt'
        source.write_bytes(data)
        subprocess.run(['mihomo', 'convert-ruleset', 'domain', 'mrs', str(source), str(output)],
                       check=True, capture_output=True, text=True, timeout=120)
        fields = {'domain': [], 'domain_suffix': []}
        for line in output.read_text(encoding='utf-8').splitlines():
            value = line.removeprefix('+.')
            if not re.fullmatch(r'[a-zA-Z0-9_-]+(?:[.][a-zA-Z0-9_-]+)*', value):
                raise ValueError(f'unsupported MRS domain entry: {line!r}')
            fields['domain_suffix' if line.startswith('+.') else 'domain'].append(value)
    if not any(fields.values()):
        raise ValueError('empty MRS domain set')
    category = next(iter(categories))
    return {category: {'version': 1, 'rules': [{k: v for k, v in fields.items() if v}]}}, {
        'files': {category: {'url': url, 'sha256': hashlib.sha256(data).hexdigest()}}}
