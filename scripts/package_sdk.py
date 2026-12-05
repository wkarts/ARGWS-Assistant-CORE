"""Reproducible SDK archive for host builds; contains no installation state."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile

from bundle_core import ROOT, bundle


def package(destination):
    revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        bundle(root / '_assistant_vendor', revision)
        for name in ('docs/EMBEDDED.md', 'docs/AI-INTEGRATION.md', 'docs/LIVE-CHAT.md', 'docs/MODEL-SELECTION.md', 'requirements.txt'):
            (root / Path(name).name).write_bytes((ROOT / name).read_bytes())
        with zipfile.ZipFile(target, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for source in sorted(root.rglob('*')):
                if not source.is_file(): continue
                entry = zipfile.ZipInfo(str(source.relative_to(root)), (1980, 1, 1, 0, 0, 0))
                entry.external_attr = 0o100644 << 16
                entry.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(entry, source.read_bytes())
    checksum = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_suffix(target.suffix+'.sha256').write_text(checksum+'  '+target.name+'\n')
    print(json.dumps({'version': '0.7.0', 'revision': revision, 'sha256': checksum, 'artifact': str(target)}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('destination')
    package(parser.parse_args().destination)
