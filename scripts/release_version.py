"""SemVer channels: develop prereleases, main releases via a release PR."""
import argparse
import re
import subprocess
from pathlib import Path


def select(base, tags, channel, run, sha, bump='patch'):
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', base) or not re.fullmatch(r'[a-f0-9]{40}', sha):
        raise ValueError('Invalid release source/version')
    stable = [tuple(map(int, tag.split('.'))) for tag in tags if re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', tag)]
    version = tuple(map(int, base.split('.')))
    if stable and version <= max(stable):
        major, minor, patch = max(stable)
        version = (major+1, 0, 0) if bump == 'major' else (major, minor+1, 0) if bump == 'minor' else (major, minor, patch+1)
    value = '.'.join(map(str, version))
    if channel == 'develop':
        if not str(run).isdigit(): raise ValueError('Invalid run number')
        value += '-dev.'+str(run)+'.g'+sha[:12]
    elif channel != 'main': raise ValueError('Invalid release channel')
    return value


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('channel', choices=['develop', 'main'])
    parser.add_argument('run')
    parser.add_argument('sha')
    parser.add_argument('--bump', choices=['patch', 'minor', 'major'], default='patch')
    args = parser.parse_args()
    tags = subprocess.check_output(['git', 'tag', '--list'], text=True).splitlines()
    print(select(Path('VERSION').read_text().strip(), tags, args.channel, args.run, args.sha, args.bump))
