"""Vendor the reviewed embedded SDK into a host at build/update time, never at startup."""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def bundle(destination, revision=None):
    destination = Path(destination)
    source = ROOT / 'argws_assistant'
    files = {str(p.relative_to(source)): p for p in sorted(source.rglob('*'))
             if p.is_file() and '__pycache__' not in p.parts and p.suffix in {'.py', '.js', '.css'}}
    revision = revision or subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    if not __import__('re').fullmatch(r'[0-9a-f]{40}', revision):
        raise ValueError('Exact source revision required')
    hashes = {path: hashlib.sha256(item.read_bytes()).hexdigest() for path, item in files.items()}
    target = destination / 'argws_assistant'
    if target.exists():
        shutil.rmtree(target)
    for name, path in files.items():
        output = target / name
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, output)
    (destination / '__init__.py').write_text('"""Versioned embedded Assistant Core distribution."""\n')
    lock = {'schema': 1, 'repository': 'https://github.com/wkarts/ARGWS-Assistant-CORE',
            'version': '0.5.0', 'revision': revision, 'manifest': '2.0', 'files': hashes,
            'sha256': hashlib.sha256(json.dumps(hashes, sort_keys=True, separators=(',', ':')).encode()).hexdigest()}
    (destination / 'core.lock.json').write_text(json.dumps(lock, indent=2, sort_keys=True)+'\n')
    return lock


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('destination')
    parser.add_argument('--revision')
    args = parser.parse_args()
    print(json.dumps({k: v for k, v in bundle(args.destination, args.revision).items() if k != 'files'}))
