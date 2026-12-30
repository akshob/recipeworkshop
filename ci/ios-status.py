#!/usr/bin/env python3
"""Read native results in CI, or run and report them from a trusted Mac."""
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import time

from job_contract import IOS_JOBS


def context(destination, run_id, attempt):
    if destination not in IOS_JOBS or not all(re.fullmatch(r'[1-9][0-9]*', s) for s in (run_id, attempt)):
        raise ValueError('Invalid CI destination, run or attempt')
    # GitHub combines the latest result for each context. Keep its name stable
    # across reruns, but bind every report to one attempt in the description.
    return f'native/{destination}', f'{run_id}/{attempt}: '


def result(statuses, expected, owner):
    # The statuses endpoint is newest first. Never fall through to an older success.
    name, prefix = expected
    current = next((s for s in statuses if s.get('context') == name), None)
    if current is None:
        return None
    if current.get('creator', {}).get('login') != owner:
        raise ValueError('Native result was not reported by the repository owner')
    description = current.get('description') or ''
    if not description.startswith(prefix):
        return None
    state = current.get('state')
    if state == 'pending':
        return None
    if state != 'success':
        raise ValueError(f'Native verification did not pass: {expected}')
    summary = description.removeprefix(prefix)
    if not re.fullmatch(r'Xcode 27\.2: [1-9][0-9]* unit, [1-9][0-9]* UI, 0 skipped', summary):
        raise ValueError('Native verification is missing XCTest counts or includes skipped tests')
    return summary


def fetch(path):
    return json.loads(subprocess.check_output(['gh', 'api', '--method', 'GET', path],
                                             text=True, timeout=30))


def wait(destination, env, get=fetch, sleep=time.sleep, clock=time.monotonic):
    repo, owner, sha = env['GITHUB_REPOSITORY'], env['GITHUB_REPOSITORY_OWNER'], env['GITHUB_SHA']
    if not (env['GITHUB_EVENT_NAME'] == 'push' and env['GITHUB_REF'] == 'refs/heads/main'
            and re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repo)
            and repo.split('/')[0] == owner and re.fullmatch(r'[a-f0-9]{40}', sha)):
        raise ValueError('Native status checks require a main push and a full SHA')
    key = context(destination, env['GITHUB_RUN_ID'], env['GITHUB_RUN_ATTEMPT'])
    print(f'Waiting for {key} on {sha}', flush=True)
    deadline = clock() + 1800
    while clock() < deadline:
        try:
            statuses = get(f'repos/{repo}/commits/{sha}/statuses?per_page=100')
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            print('Status API unavailable; retrying read', flush=True)
        else:
            summary = result(statuses, key, owner)
            if summary:
                message = f'{IOS_JOBS[destination]}: {summary} (owner verification, {sha}, {key})'
                print(message)
                if env.get('GITHUB_STEP_SUMMARY'):
                    with Path(env['GITHUB_STEP_SUMMARY']).open('a') as out:
                        print(message, file=out)
                return
        sleep(15)
    raise ValueError(f'No verified result for {key}. Check the trusted Mac, then rerun full CI.')


def verify_candidate(repo, sha, run_id, attempt, get=fetch):
    owner = repo.split('/')[0]
    run = get(f'repos/{repo}/actions/runs/{run_id}')
    if not (get('user')['login'] == owner and get(f'repos/{repo}/commits/main')['sha'] == sha
            and run['repository']['full_name'] == run['head_repository']['full_name'] == repo
            and run['event'] == 'push' and run['head_branch'] == 'main' and run['head_sha'] == sha
            and run['path'] == '.github/workflows/ci.yml' and str(run['run_attempt']) == attempt
            and run['actor']['login'] == run['triggering_actor']['login'] == owner
            and run['status'] in ('in_progress', 'queued')):
        raise ValueError('Expected an active owner-triggered CI attempt for the checked-out main SHA')


def verify_on_mac(destination, run_id, attempt):
    if sys.platform != 'darwin' or os.getenv('CI') or os.getenv('GITHUB_ACTIONS'):
        raise ValueError('Only run verify on a trusted Mac outside Actions')
    key = context(destination, run_id, attempt)
    repo = 'akshob/recipeworkshop'
    root = Path(__file__).resolve().parents[1]
    sha = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()

    def check():
        if (subprocess.check_output(['git', 'status', '--porcelain'], cwd=root)
                or subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip() != sha):
            raise ValueError('Use a clean checkout of the approved main commit')
        verify_candidate(repo, sha, run_id, attempt)

    def publish(state, message):
        subprocess.run(['gh', 'api', '--method', 'POST', f'repos/{repo}/statuses/{sha}',
                        '--silent', '-f', f'context={key[0]}', '-f', f'state={state}',
                        '-f', f'description={key[1]}{message}'], check=True)

    check()
    if any(s['context'] == key[0] and (s.get('description') or '').startswith(key[1])
           for s in fetch(f'repos/{repo}/commits/{sha}/statuses?per_page=100')):
        raise ValueError('This destination already has an owner report; rerun CI for fresh evidence')
    work = tempfile.mkdtemp(prefix='recipeworkshop-ios-')
    print(f'Private evidence: {work}')
    publish('pending', 'Running the full simulator suite')
    try:
        env = {k: v for k, v in os.environ.items() if k not in ('GH_TOKEN', 'GITHUB_TOKEN')}
        subprocess.run(['bash', 'ci/ios-checks.sh', destination], check=True, cwd=root,
                       env=dict(env, RUNNER_TEMP=work))
        tree = json.loads(subprocess.check_output([
            'xcrun', 'xcresulttool', 'get', 'test-results', 'tests', '--path',
            f'{work}/RecipeWorkshop-{destination}.xcresult']))
        counts = runpy.run_path(str(root / 'ci/check-ios-results.py'))['check'](tree)
        check()
    except Exception:
        publish('failure', 'Native verification failed; inspect private XCTest results')
        raise
    publish('success', f"Xcode 27.2: {counts['RecipeWorkshopTests']} unit, "
                       f"{counts['RecipeWorkshopUITests']} UI, 0 skipped")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['wait', 'verify'])
    parser.add_argument('destination', choices=IOS_JOBS)
    parser.add_argument('--run-id')
    parser.add_argument('--attempt')
    args = parser.parse_args()
    try:
        if args.command == 'verify':
            if not args.run_id or not args.attempt:
                parser.error('verify requires --run-id and --attempt')
            verify_on_mac(args.destination, args.run_id, args.attempt)
        else:
            wait(args.destination, os.environ)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        sys.exit(f'iOS status check failed: {error}')
