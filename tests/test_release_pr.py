from copy import deepcopy
import pytest

from scripts.release_pr import MARKER, REPOSITORY, reconcile
from scripts.release_version import select
from scripts.promote_release import promote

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


MERGE = 'd' * 40
TREE = 'e' * 40


class Promotion(Repository):
    def __init__(self):
        super().__init__()
        self.runs = [{'id': 10, 'event': 'pull_request', 'head_sha': HEAD, 'head_branch': 'develop',
                      'head_repository': {'full_name': REPOSITORY}, 'pull_requests': [{'number': 4}],
                      'actor': {'login': 'github-actions[bot]'}, 'status': 'completed', 'conclusion': 'success'}]
        self.stable_runs = []
        self.reviews = []
        self.merge_tree = TREE
        self.merge_state = 'clean'
        self.dispatch_error = False

    def pages(self, path):
        if path.endswith('/reviews'):
            return deepcopy(self.reviews)
        if 'state=closed' in path:
            return deepcopy([p for p in self.prs if p.get('merged_at')])
        if path.startswith('/pulls?'):
            return deepcopy([p for p in self.prs if not p.get('merged_at')])
        return super().pages(path)

    def api(self, path, method='GET', data=None):
        if method == 'GET':
            if path.startswith('/compare/'):
                return {'ahead_by': self.ahead}
            if path == '/pulls/4':
                return deepcopy(self.prs[0] | {'mergeable_state': self.merge_state})
            if path.startswith('/git/commits/'):
                return {'tree': {'sha': self.merge_tree if path.endswith(MERGE) else TREE}}
            if path.startswith('/actions/workflows/ci.yml/runs?'):
                return {'workflow_runs': deepcopy(self.runs)}
            if path.startswith('/actions/workflows/docker-publish.yml/runs?'):
                return {'workflow_runs': deepcopy(self.stable_runs)}
        if method == 'POST' and path == '/pulls':
            pr = super().api(path, method, data)
            self.prs[0].update(state='open', draft=False, mergeable=True, merge_commit_sha=MERGE)
            return pr
        if method == 'POST' and path == '/actions/runs/10/approve':
            self.writes.append((method, path, data))
            self.runs[0]['conclusion'] = 'success'
            return {}
        if method == 'PUT' and path == '/pulls/4/merge':
            self.writes.append((method, path, data))
            assert data == {'sha': HEAD, 'merge_method': 'merge'}
            self.prs[0].update(merged_at='2026-12-05T00:00:00Z', state='closed')
            self.base, self.ahead = MERGE, 0
            return {'merged': True, 'sha': MERGE}
        if path == '/actions/workflows/docker-publish.yml/dispatches':
            self.writes.append((method, path, data))
            if self.dispatch_error:
                self.dispatch_error = False
                raise RuntimeError('dispatch uncertain')
            self.stable_runs = [{'head_sha': MERGE, 'status': 'queued'}]
            return None
        return super().api(path, method, data)


def advance(repo, **kwargs):
    return promote(repo, HEAD, attempts=2, pause=lambda _: None, **kwargs)


def test_trusted_ci_is_approved_then_exact_merge_and_explicit_publication_are_idempotent():
    repo = Promotion()
    repo.runs[0]['conclusion'] = 'action_required'
    assert advance(repo)['status'] == 'publication_requested'
    assert [path for _, path, _ in repo.writes] == [
        '/pulls', '/actions/runs/10/approve', '/pulls/4/merge',
        '/actions/workflows/docker-publish.yml/dispatches']
    assert repo.writes[-1][2] == {'ref': 'main', 'inputs': {'expected_sha': MERGE}}
    assert advance(repo)['status'] == 'publishing'
    assert len(repo.writes) == 4


@pytest.mark.parametrize('conclusion', ['failure', 'timed_out', 'cancelled', 'skipped'])
def test_failed_or_skipped_ci_never_merges(conclusion):
    repo = Promotion()
    repo.runs[0]['conclusion'] = conclusion
    with pytest.raises(RuntimeError, match='CI da release não aprovado'):
        advance(repo)
    assert [path for _, path, _ in repo.writes] == ['/pulls']


@pytest.mark.parametrize('fault', ['repository', 'sha', 'branch', 'pr', 'actor'])
def test_unrelated_or_untrusted_ci_is_never_approved(fault):
    repo = Promotion()
    run = repo.runs[0]
    run['conclusion'] = 'action_required'
    if fault == 'repository': run['head_repository']['full_name'] = 'foreign/repository'
    if fault == 'sha': run['head_sha'] = 'f' * 40
    if fault == 'branch': run['head_branch'] = 'feature/untrusted'
    if fault == 'pr': run['pull_requests'][0]['number'] = 55
    if fault == 'actor': run['actor']['login'] = 'other-user'
    with pytest.raises(RuntimeError):
        advance(repo)
    assert [path for _, path, _ in repo.writes] == ['/pulls']


@pytest.mark.parametrize('fault', ['tree', 'protection', 'review'])
def test_conflicts_branch_protections_and_review_requests_remain_enforced(fault):
    repo = Promotion()
    if fault == 'tree': repo.merge_tree = 'f' * 40
    if fault == 'protection': repo.merge_state = 'blocked'
    if fault == 'review': repo.reviews = [{'state': 'CHANGES_REQUESTED', 'user': {'login': 'reviewer'}}]
    with pytest.raises(RuntimeError):
        advance(repo)
    assert [path for _, path, _ in repo.writes] == ['/pulls']


def test_new_develop_revision_stops_pending_promotion():
    repo = Promotion()
    repo.runs[0]['status'], repo.runs[0]['conclusion'] = 'in_progress', None
    result = promote(repo, HEAD, attempts=2, pause=lambda _: setattr(repo, 'head', 'f' * 40))
    assert result['status'] == 'stale'
    assert [path for _, path, _ in repo.writes] == ['/pulls']


def test_latest_ci_failure_cannot_be_replaced_by_an_older_success():
    repo = Promotion()
    repo.runs.append(deepcopy(repo.runs[0]) | {'id': 11, 'conclusion': 'failure'})
    with pytest.raises(RuntimeError, match='CI da release não aprovado'):
        advance(repo)
    assert len(repo.writes) == 1


def test_dispatch_failure_can_resume_after_merge_without_second_merge():
    repo = Promotion()
    repo.dispatch_error = True
    with pytest.raises(RuntimeError, match='dispatch uncertain'):
        advance(repo)
    assert advance(repo)['status'] == 'publication_requested'
    assert sum(path.endswith('/merge') for _, path, _ in repo.writes) == 1


def test_existing_stable_release_is_not_republished():
    repo = Promotion()
    advance(repo)
    repo.releases.append({'target_commitish': MERGE, 'prerelease': False, 'draft': False})
    writes = deepcopy(repo.writes)
    assert advance(repo)['status'] == 'published'
    assert repo.writes == writes
