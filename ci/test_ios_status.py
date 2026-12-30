import subprocess
import unittest
from unittest.mock import Mock, patch

from test_ci import load

status = load('ios-status')


class NativeStatusTests(unittest.TestCase):
    env = dict(GITHUB_REPOSITORY='owner/app', GITHUB_REPOSITORY_OWNER='owner',
               GITHUB_SHA='b' * 40, GITHUB_RUN_ID='123', GITHUB_RUN_ATTEMPT='2',
               GITHUB_EVENT_NAME='push', GITHUB_REF='refs/heads/main')
    passed = dict(context='native/duo', creator={'login': 'owner'}, state='success',
                  description='123/2: Xcode 27.2: 31 unit, 5 UI, 0 skipped')

    def test_wait_targets_exact_commit_and_retries_pending_and_unavailable_reads(self):
        get = Mock(side_effect=[subprocess.TimeoutExpired('gh', 30),
                                [self.passed | {'state': 'pending'}], [self.passed]])
        with patch('builtins.print'):
            status.wait('duo', self.env, get, sleep=lambda _: None)
        self.assertEqual(get.call_count, 3)
        self.assertEqual(get.call_args.args, ('repos/owner/app/commits/' + 'b' * 40 + '/statuses?per_page=100',))

    def test_no_cross_destination_run_or_attempt_reuse(self):
        for args in [('phone', '123', '2'), ('duo', '124', '2'), ('duo', '123', '1')]:
            key = status.context(*args)
            self.assertIsNone(status.result([self.passed], key, 'owner'))
        with patch('builtins.print'), self.assertRaisesRegex(ValueError, 'No verified result'):
            status.wait('phone', self.env, lambda _: [self.passed], sleep=lambda _: None,
                        clock=Mock(side_effect=[0, 1, 1801]))

    def test_rerun_replaces_a_failure_without_reusing_an_earlier_pass(self):
        first = status.context('duo', '123', '1')
        second = status.context('duo', '123', '2')
        self.assertEqual(first[0], second[0])
        old = self.passed | {'state': 'failure', 'description': '123/1: Native verification failed'}
        self.assertIsNone(status.result([old], second, 'owner'))
        self.assertIsNotNone(status.result([self.passed, old], second, 'owner'))
        self.assertIsNone(status.result([self.passed, old], first, 'owner'))

    def test_invalid_or_failing_latest_status_never_falls_back(self):
        for edit in [{'creator': {'login': 'other'}}, {'state': 'failure'}, {'state': 'error'},
                     {'description': '123/2: Xcode 27.2: 31 unit, 0 UI, 0 skipped'},
                     {'description': '123/2: Xcode 27.2: 31 unit, 4 UI, 1 skipped'}, {'description': '123/2: '}]:
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                status.result([self.passed | edit, self.passed], status.context('duo', '123', '2'), 'owner')

    def test_pull_requests_and_untrusted_refs_cannot_use_main_evidence(self):
        get = Mock()
        for edit in [{'GITHUB_EVENT_NAME': 'pull_request'}, {'GITHUB_REF': 'refs/heads/feature'},
                     {'GITHUB_SHA': 'main'}, {'GITHUB_RUN_ATTEMPT': '0'}]:
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                status.wait('phone', self.env | edit, get)
        get.assert_not_called()

    def test_mac_report_needs_an_active_main_run_for_this_commit_and_attempt(self):
        sha = self.env['GITHUB_SHA']
        actor = {'login': 'owner'}
        repository = {'full_name': 'owner/app'}
        run = dict(repository=repository, head_repository=repository, event='push', head_branch='main',
                   head_sha=sha, path='.github/workflows/ci.yml', run_attempt=2,
                   actor=actor, triggering_actor=actor, status='in_progress')
        responses = {'user': actor, 'repos/owner/app/commits/main': {'sha': sha},
                     'repos/owner/app/actions/runs/123': run}
        status.verify_candidate('owner/app', sha, '123', '2', responses.__getitem__)
        for edit in [{'event': 'pull_request'}, {'head_sha': 'a' * 40}, {'run_attempt': 1},
                     {'actor': {'login': 'other'}}, {'triggering_actor': {'login': 'other'}},
                     {'status': 'completed'}, {'head_repository': {'full_name': 'fork/app'}}]:
            responses['repos/owner/app/actions/runs/123'] = run | edit
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                status.verify_candidate('owner/app', sha, '123', '2', responses.__getitem__)

    def test_workflow_cannot_invoke_the_private_reporting_path(self):
        with patch.object(status.sys, 'platform', 'darwin'), \
                patch.dict(status.os.environ, {'GITHUB_ACTIONS': 'true'}), \
                patch.object(status.subprocess, 'run') as execute:
            with self.assertRaisesRegex(ValueError, 'trusted Mac'):
                status.verify_on_mac('duo', '123', '2')
        execute.assert_not_called()
