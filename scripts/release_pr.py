"""Open one develop → main PR only after its exact prerelease is published."""
import json
import os
import re
import subprocess
from urllib.parse import urlencode

REPOSITORY = 'wkarts/ARGWS-Assistant-CORE'
MARKER = '<!-- assistant-core-release-pr -->'
SHA = re.compile(r'[0-9a-f]{40}')
TITLE = re.compile(r'release\((patch|minor|major)\): .+')


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


class GitHub:
    def api(self, path, method='GET', data=None):
        require(path.startswith('/') and not path.startswith('//'), 'Endpoint inválido')
        command = ['gh', 'api', '--method', method, 'repos/' + REPOSITORY + path]
        if data is not None:
            command += ['--input', '-']
        result = subprocess.run(command, input=json.dumps(data) if data is not None else None,
                                text=True, capture_output=True)
        if result.returncode:
            if method == 'POST' and path == '/pulls':
                raise RuntimeError('GitHub recusou criar a PR. Configure a GitHub App de promoção '
                                   'ou habilite Allow GitHub Actions to create and approve pull requests '
                                   'em Settings → Actions → General. Nenhum merge foi realizado.')
            raise RuntimeError(f'GitHub recusou {method} {path}; nenhuma tentativa de escrita foi repetida.')
        return json.loads(result.stdout) if result.stdout.strip() else None

    def pages(self, path):
        values = []
        for page in range(1, 11):
            batch = self.api(path + ('&' if '?' in path else '?') + urlencode({'per_page': 100, 'page': page}))
            require(isinstance(batch, list), 'Resposta paginada inválida')
            values.extend(batch)
            if len(batch) < 100:
                return values
        raise RuntimeError('Paginação excedeu o limite; nenhuma PR foi criada.')

    def branch(self, name):
        require(name in ('develop', 'main'), 'Branch fora do fluxo')
        value = self.api('/git/ref/heads/' + name)['object']['sha']
        require(SHA.fullmatch(value), 'SHA da branch inválido')
        return value


def reconcile(api, expected):
    require(isinstance(expected, str) and SHA.fullmatch(expected), 'SHA de origem inválido')
    if api.branch('develop') != expected:
        return {'status': 'stale', 'reason': 'develop avançou; o pipeline mais novo abrirá a PR'}
    base = api.branch('main')
    comparison = api.api(f'/compare/{base}...{expected}')
    if comparison['ahead_by'] == 0:
        return {'status': 'no_changes'}
    releases = [r for r in api.pages('/releases') if r.get('target_commitish') == expected
                and r.get('prerelease') is True and not r.get('draft')]
    require(len(releases) == 1, 'Pré-release publicada do SHA exato ausente ou ambígua')
    release = releases[0]
    version = release['tag_name']
    require(re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+-dev\.[0-9]+\.g' + expected[:12], version),
            'Versão da pré-release não corresponde ao SHA')
    required = {'core-image.json', 'SHA256SUMS', f'assistant-core-sdk-{version}.zip',
                f'assistant-core-{version}.oci.tar.gz'}
    require(required.issubset({a['name'] for a in release.get('assets', [])}),
            'Pré-release incompleta; a promoção exige imagem e SDK publicados')
    query = urlencode({'state': 'open', 'base': 'main', 'head': 'wkarts:develop'})
    prs = api.pages('/pulls?' + query)
    require(len(prs) <= 1, 'Mais de uma PR de promoção; nenhuma alteração foi feita')
    body = (f'{MARKER}\n## Descrição\nPromove a pré-release `{version}` já validada e publicada.\n\n'
            f'Origem: `{expected}`. [Pacote e evidências](https://github.com/{REPOSITORY}/releases/tag/{version}).\n\n'
            'O merge aprovado em main publica a release SemVer e os aliases GHCR main/latest, '
            'promovendo o mesmo digest. A automação autoriza o CI desta revisão, aguarda sua '
            'aprovação e mescla a PR sem ignorar proteções. Não faz deploy em servidor. '
            'O incremento patch/minor/major é definido no título.\n\n'
            '## Branch\n`develop` → `main`.\n')
    if api.branch('develop') != expected or api.branch('main') != base:
        return {'status': 'stale', 'reason': 'as branches mudaram durante a conferência'}
    if prs:
        pr = prs[0]
        for side, branch in (('head', 'develop'), ('base', 'main')):
            require(pr[side]['ref'] == branch and pr[side]['repo']['full_name'] == REPOSITORY,
                    'PR existente fora do fluxo')
        require(pr['head']['sha'] == expected, 'PR existente ainda não aponta para o SHA publicado')
        require(TITLE.fullmatch(pr['title']), 'Preservada a PR existente: ajuste seu título de release')
        # Human titles, bump choices and descriptions are never overwritten.
        if (pr.get('body') or '').startswith(MARKER) and pr['body'] != body:
            api.api('/pulls/' + str(pr['number']), 'PATCH', {'body': body})
        return {'status': 'reused', 'pr': pr['number'], 'url': pr['html_url']}
    # Never retry an uncertain POST: a rerun reconciles the existing PR first.
    pr = api.api('/pulls', 'POST', {'head': 'develop', 'base': 'main',
                                 'title': 'release(patch): publicar Assistant Core', 'body': body})
    return {'status': 'created', 'pr': pr['number'], 'url': pr['html_url']}


if __name__ == '__main__':
    require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY, 'Repositório fora do escopo')
    require(os.environ.get('GITHUB_REF') == 'refs/heads/develop', 'A promoção exige develop')
    require(bool(os.environ.get('GH_TOKEN')), 'Token da promoção ausente')
    result = reconcile(GitHub(), os.environ.get('GITHUB_SHA', ''))
    print(json.dumps(result, ensure_ascii=False))
    if summary := os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(summary, 'a') as output:
            output.write('\nPR de promoção: ' + (result.get('url') or result['status']) + '\n')
