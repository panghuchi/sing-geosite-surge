"""Client source routing, independent of formats, category names and exporters."""


def source_mode(options, tag):
    return options.get('source_modes', {}).get(tag, options.get('source_mode', 'merge'))


def validate(sources, outputs, tags):
    ids = {source['id'] for source in sources}
    for source in sources:
        allowed = source.get('outputs')
        if allowed is not None and (not isinstance(allowed, list) or not allowed or
                                    any(not isinstance(name, str) or name not in outputs for name in allowed)):
            raise ValueError('source outputs must name configured exporters: ' + source['id'])
    for client, options in outputs.items():
        if options.get('source_mode', 'merge') not in ('merge', 'first'):
            raise ValueError('source_mode must be merge or first')
        modes = options.get('source_modes', {})
        if not isinstance(modes, dict) or any(tag not in tags or mode not in ('first', 'merge')
                                              for tag, mode in modes.items()):
            raise ValueError('invalid per-target source_modes')
        overrides = options.get('source_overrides', {})
        if not isinstance(overrides, dict):
            raise ValueError('source_overrides must be a mapping')
        for tag, selected in overrides.items():
            if tag not in tags or not isinstance(selected, list) or not selected or any(not isinstance(identity, str) for identity in selected) or len(set(selected)) != len(selected):
                raise ValueError('invalid source override: ' + str(tag))
            if any(identity not in ids for identity in selected):
                raise ValueError('unknown override source: ' + tag)


def select(sources, client, options, tag, target):
    selected = options.get('source_overrides', {}).get(tag)
    candidates = [s for s in sources if client in s.get('outputs', [client])]
    if selected is not None:
        candidates = [s for s in candidates if s['id'] in selected]
        provided = {s['id'] for s in candidates if target in s['documents']}
        if provided != set(selected):
            raise ValueError('override source unavailable for ' + client + '/' + tag)
    candidates = [s for s in candidates if target in s['category_map']]
    if source_mode(options, tag) == 'first':
        # Missing optional categories must not shadow a later available document.
        return next(([s] for s in candidates if target in s['documents']), [])
    return candidates
