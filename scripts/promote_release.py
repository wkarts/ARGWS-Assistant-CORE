"""Approve the trusted release CI, merge its exact SHA and start stable publication."""
import json
import os
import time
from urllib.parse import urlencode

try:
    from .release_pr import GitHub, REPOSITORY, SHA, TITLE, reconcile, require
except ImportError:
    from release_pr import GitHub, REPOSITORY, SHA, TITLE, reconcile, require


def release_pr(pr, expected):
    require(not pr.get('draft'), 'PR de release ainda é rascunho')
    for side, branch in (('head', 'develop'), ('base', 'main')):
        require(pr[side]['ref'] == branch and pr[side]['repo']['full_name'] == REPOSITORY,
                'Promoção fora do repositório ou das branches autorizadas')
    require(pr['head']['sha'] == expected and TITLE.fullmatch(pr['title']),
            'SHA ou título da promoção diverge da pré-release')


def tree(api, sha):
    require(isinstance(sha, str) and SHA.fullmatch(sha), 'Commit de promoção inválido')
    return api.api('/git/commits/' + sha)['tree']['sha']


def publish(api, pr, expected):
    release_pr(pr, expected)
    merged = pr.get('merge_commit_sha')
    require(pr.get('merged_at') and merged == api.branch('main'),
            'A publicação exige o merge atual de main')
    require(tree(api, merged) == tree(api, expected), 'A árvore de main diverge da pré-release')
    releases = api.pages('/releases')
    require(any(r.get('target_commitish') == expected and r.get('prerelease') is True
                and not r.get('draft') for r in releases), 'Pré-release de origem ausente')
    if any(r.get('target_commitish') == merged and r.get('prerelease') is False
           and not r.get('draft') for r in releases):
        return {'status': 'published', 'pr': pr['number'], 'sha': merged}
    query = urlencode({'head_sha': merged, 'per_page': 100})
    runs = api.api('/actions/workflows/docker-publish.yml/runs?' + query)['workflow_runs']
    if any(r['head_sha'] == merged and r['status'] != 'completed' for r in runs):
        return {'status': 'publishing', 'pr': pr['number'], 'sha': merged}
    require(api.branch('main') == merged, 'main avançou antes do despacho')
    # A merge made with GITHUB_TOKEN does not emit a usable push workflow event.
    # workflow_dispatch does; the expected SHA also protects a delayed dispatch.
    api.api('/actions/workflows/docker-publish.yml/dispatches', 'POST',
            {'ref': 'main', 'inputs': {'expected_sha': merged}})
    return {'status': 'publication_requested', 'pr': pr['number'], 'sha': merged}


def promote(api, expected, attempts=90, pause=time.sleep):
    result = reconcile(api, expected)
    if result['status'] == 'stale':
        return result
    if result['status'] == 'no_changes':
        # Recover a dispatch that failed after the merge, without merging again.
        query = urlencode({'state': 'closed', 'base': 'main', 'head': 'wkarts:develop'})
        matches = [p for p in api.pages('/pulls?' + query) if p.get('merged_at')
                   and p['head']['sha'] == expected and p.get('merge_commit_sha') == api.branch('main')]
        if len(matches) != 1:
            return result
        return publish(api, api.api('/pulls/' + str(matches[0]['number'])), expected)
    number = result['pr']
    approved = set()
    for _ in range(attempts):
        if api.branch('develop') != expected:
            return {'status': 'stale', 'pr': number, 'reason': 'develop avançou durante o CI'}
        pr = api.api('/pulls/' + str(number))
        release_pr(pr, expected)
        if pr.get('merged_at'):
            return publish(api, pr, expected)
        require(pr['state'] == 'open', 'A PR de release foi fechada sem merge')
        query = urlencode({'head_sha': expected, 'event': 'pull_request', 'per_page': 100})
        runs = api.api('/actions/workflows/ci.yml/runs?' + query)['workflow_runs']
        runs = [r for r in runs if r.get('head_sha') == expected and r.get('event') == 'pull_request'
                and r.get('head_branch') == 'develop'
                and r.get('head_repository', {}).get('full_name') == REPOSITORY
                and any(p['number'] == number for p in r.get('pull_requests', []))]
        run = max(runs, key=lambda r: r['id']) if runs else None
        if run and run.get('conclusion') == 'action_required':
            require(run.get('actor', {}).get('login') == 'github-actions[bot]',
                    'Aprovação automática restrita ao CI criado pela automação do repositório')
            if run['id'] not in approved:
                api.api('/actions/runs/' + str(run['id']) + '/approve', 'POST')
                approved.add(run['id'])
        elif run and run['status'] == 'completed':
            require(run['conclusion'] == 'success', f'CI da release não aprovado: run {run["id"]}')
            require(pr.get('mergeable') is not False, 'Conflito na PR de release')
            require(pr.get('mergeable_state') not in ('blocked', 'dirty', 'behind'),
                    'A proteção de main ou uma revisão impede o merge automático')
            if pr.get('mergeable') is True and pr.get('merge_commit_sha'):
                require(tree(api, pr['merge_commit_sha']) == tree(api, expected),
                        'A composição com main altera a árvore já validada')
                reviews = api.pages('/pulls/' + str(number) + '/reviews')
                latest = {}
                for review in reviews:
                    if review['state'] != 'COMMENTED':
                        latest[review['user']['login']] = review['state']
                require('CHANGES_REQUESTED' not in latest.values(), 'Há revisão solicitando alterações')
                require(api.branch('develop') == expected and api.branch('main') == pr['base']['sha'],
                        'As branches mudaram antes do merge')
                merged = api.api('/pulls/' + str(number) + '/merge', 'PUT',
                                 {'sha': expected, 'merge_method': 'merge'})
                require(merged.get('merged') is True, 'GitHub não confirmou o merge')
                return publish(api, api.api('/pulls/' + str(number)), expected)
        pause(10)
    raise RuntimeError('CI da promoção ainda não terminou; nenhuma proteção foi ignorada')


if __name__ == '__main__':
    require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY, 'Repositório fora do escopo')
    require(os.environ.get('GITHUB_REF') == 'refs/heads/develop', 'A promoção exige develop')
    require(bool(os.environ.get('GH_TOKEN')), 'Token da promoção ausente')
    result = promote(GitHub(), os.environ.get('GITHUB_SHA', ''))
    print(json.dumps(result, ensure_ascii=False))
    if summary := os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(summary, 'a') as output:
            output.write('\nPromoção automática: ' + result['status'] + '\n')
