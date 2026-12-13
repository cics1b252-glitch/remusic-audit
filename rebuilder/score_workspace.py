"""Build an offline internal SCORE panel. Never starts musical processing."""
from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
from pathlib import Path

from .score_workspace_view import prepare_workspace

UI = Path(__file__).with_name('ui')


def render_workspace(score, *, source_name='SCORE', source_sha256='', original_text=None):
    payload = prepare_workspace(score)
    payload['source_name'] = source_name
    payload['source_sha256'] = source_sha256
    data = json.dumps(payload, ensure_ascii=False, allow_nan=False).replace('&', '\\u0026').replace('<', '\\u003c').replace('>', '\\u003e')
    script = (UI / 'score_workspace.js').read_text(encoding='utf-8')
    style = (UI / 'score_workspace.css').read_text(encoding='utf-8')
    template = (UI / 'score_workspace.html').read_text(encoding='utf-8')
    script_hash = base64.b64encode(hashlib.sha256(script.encode('utf-8')).digest()).decode('ascii')
    # The raw source remains text, not executable markup or a rewritten score.
    raw = original_text if original_text is not None else json.dumps(score, ensure_ascii=False, indent=2, allow_nan=False)
    values = {'STYLE': style, 'SCRIPT': script, 'DATA': data,
              'RAW': html.escape(raw), 'SCRIPT_HASH': script_hash}
    # Substitute once, never reinterpret user content as template directives.
    import re
    return re.sub(r'@@(STYLE|SCRIPT|DATA|RAW|SCRIPT_HASH)@@', lambda m: values[m.group(1)], template)


def generate_workspace(source, destination):
    source, destination = Path(source), Path(destination)
    raw = source.read_bytes()
    text = raw.decode('utf-8-sig')
    page = render_workspace(json.loads(text), source_name=source.name,
                            source_sha256=hashlib.sha256(raw).hexdigest(), original_text=text)
    with destination.open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(page)
    return destination


def main():
    parser = argparse.ArgumentParser(description='Painel SCORE de consulta, sem áudio ou edição')
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path, help='HTML novo; destinos existentes são recusados')
    args = parser.parse_args()
    print(generate_workspace(args.source, args.destination))


if __name__ == '__main__':
    main()
