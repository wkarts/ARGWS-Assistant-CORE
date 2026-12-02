from copy import deepcopy
import pytest

from scripts.release_pr import MARKER, REPOSITORY, reconcile
from scripts.release_version import select

HEAD = 'a' * 40
BASE = 'b' * 40
TAG = '0.4.0-dev.12.g' + HEAD[:12]


class Repository:
    def __init__(self):
        self.head = HEAD
        self.base = BASE
        self.ahead = 3
        self.prs = []
        self.writes = []
        self.releases = [{'target_commitish': HEAD, 'prerelease': True, 'draft': False,
                          'tag_name': TAG, 'assets': [{'name': n} for n in (
                              'core-image.json', 'SHA256SUMS', f'assistant-core-sdk-{TAG}.zip',
                              f'assistant-core-{TAG}.oci.tar.gz')]}]

    def branch(self, name):
        return self.head if name == 'develop' else self.base

    def pages(self, path):
        return deepcopy(self.releases if path == '/releases' else self.prs)

    def api(self, path, method='GET', data=None):
        if method == 'GET':
            assert path == f'/compare/{BASE}...{HEAD}'
            return {'ahead_by': self.ahead}
        self.writes.append((method, path, data))
        if method == 'POST':
            assert path == '/pulls'
            pr = {'number': 4, 'html_url': f'https://github.com/{REPOSITORY}/pull/4',
                  'head': {'ref': 'develop', 'sha': self.head, 'repo': {'full_name': REPOSITORY}},
                  'base': {'ref': 'main', 'sha': self.base, 'repo': {'full_name': REPOSITORY}},
                  'title': data['title'], 'body': data['body']}
            self.prs.append(pr)
            return deepcopy(pr)
        assert method == 'PATCH' and path == '/pulls/4'
        self.prs[0].update(data)


def test_only_one_pr_is_created_after_complete_release_and_retry():
    repo = Repository()
    assert reconcile(repo, HEAD)['status'] == 'created'
    assert reconcile(repo, HEAD)['status'] == 'reused'
    assert len(repo.writes) == 1
    assert repo.prs[0]['body'].startswith(MARKER)
    assert HEAD in repo.prs[0]['body'] and TAG in repo.prs[0]['body']
    assert repo.writes[0][2]['base'] == 'main' and repo.writes[0][2]['head'] == 'develop'


@pytest.mark.parametrize('fault', ['missing', 'partial', 'draft', 'wrong_sha', 'wrong_tag'])
def test_release_must_be_published_complete_and_bound_to_exact_sha(fault):
    repo = Repository()
    if fault == 'missing': repo.releases = []
    if fault == 'partial': repo.releases[0]['assets'].pop()
    if fault == 'draft': repo.releases[0]['draft'] = True
    if fault == 'wrong_sha': repo.releases[0]['target_commitish'] = 'c' * 40
    if fault == 'wrong_tag': repo.releases[0]['tag_name'] = '0.4.0-dev.12.gcccccccccccc'
    with pytest.raises(RuntimeError): reconcile(repo, HEAD)
    assert repo.writes == []


def test_old_pipeline_and_no_difference_do_not_create_pr():
    repo = Repository()
    repo.head = 'c' * 40
    assert reconcile(repo, HEAD)['status'] == 'stale'
    repo.head, repo.ahead = HEAD, 0
    assert reconcile(repo, HEAD)['status'] == 'no_changes'
    assert repo.writes == []


def test_branch_change_during_release_check_prevents_mutation():
    repo = Repository()
    original = repo.pages
    def pages(path):
        result = original(path)
        if path == '/releases': repo.head = 'c' * 40
        return result
    repo.pages = pages
    assert reconcile(repo, HEAD)['status'] == 'stale'
    assert repo.writes == []


def test_human_release_title_bump_and_description_survive_rerun():
    repo = Repository()
    reconcile(repo, HEAD)
    repo.prs[0].update(title='release(major): decisão do mantenedor', body='Descrição revisada pelo mantenedor')
    before = deepcopy(repo.prs[0])
    assert reconcile(repo, HEAD)['status'] == 'reused'
    assert repo.prs[0] == before and len(repo.writes) == 1


def test_only_owned_description_is_updated_and_never_merges():
    repo = Repository()
    reconcile(repo, HEAD)
    repo.prs[0]['title'] = 'release(minor): versão revisada'
    repo.prs[0]['body'] = MARKER + '\nEvidência anterior'
    reconcile(repo, HEAD)
    assert repo.prs[0]['title'] == 'release(minor): versão revisada'
    assert HEAD in repo.prs[0]['body']
    assert [method for method, _, _ in repo.writes] == ['POST', 'PATCH']


@pytest.mark.parametrize('fault', ['foreign', 'duplicate', 'head', 'title'])
def test_conflicting_existing_pr_is_preserved(fault):
    repo = Repository()
    reconcile(repo, HEAD)
    if fault == 'foreign': repo.prs[0]['head']['repo']['full_name'] = 'foreign/repository'
    if fault == 'duplicate': repo.prs.append(deepcopy(repo.prs[0]))
    if fault == 'head': repo.prs[0]['head']['sha'] = 'c' * 40
    if fault == 'title': repo.prs[0]['title'] = 'Título decidido pelo mantenedor'
    with pytest.raises(RuntimeError): reconcile(repo, HEAD)
    assert len(repo.writes) == 1


@pytest.mark.parametrize('bump,version', [('patch', '0.4.1'), ('minor', '0.5.0'), ('major', '1.0.0')])
def test_stable_semver_follows_release_increment(bump, version):
    assert select('0.4.0', ['0.4.0', '0.4.0-dev.2.gaaaaaaaaaaaa'], 'main', 12, HEAD, bump) == version
    assert select('0.4.0', [], 'develop', 12, HEAD) == TAG
