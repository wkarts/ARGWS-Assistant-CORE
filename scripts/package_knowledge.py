"""Package an explicit, reviewed host manual allowlist; never crawl at runtime."""
import argparse
import hashlib
import json
from pathlib import Path
import pprint


def package(manifest, destination):
    manifest = Path(manifest).resolve()
    root = manifest.parent
    documents = []
    for entry in json.loads(manifest.read_text()):
        source = (root / entry['path']).resolve()
        if not source.is_relative_to(root) or source.suffix.lower() not in {'.md', '.txt', '.rst'}:
            raise ValueError('Only explicitly reviewed local manual files are allowed')
        raw = source.read_bytes()
        if len(raw) > 500_000:
            raise ValueError('Split large manuals before packaging')
        documents.append(entry | {'version': hashlib.sha256(raw).hexdigest(), 'text': raw.decode('utf-8')})
    output = Path(destination)
    output.write_text('"""Generated from the reviewed assistant.knowledge.json allowlist. Do not edit by hand."""\n'
                      + 'DOCUMENTS = '+pprint.pformat(documents, width=120, sort_dicts=False)+'\n')
    return documents


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('manifest')
    parser.add_argument('destination')
    args = parser.parse_args()
    print('Packaged', len(package(args.manifest, args.destination)), 'versioned manual sources')
