"""Recover checkout's peeled local tag without changing the remote tag."""
from pathlib import Path
import shlex
import subprocess

import yaml


def test_release_fetch_restores_annotated_tag(tmp_path):
    def git(directory, *args):
        return subprocess.check_output(['git', '-C', str(directory), *args], text=True).strip()

    origin = tmp_path / 'origin'
    origin.mkdir()
    git(origin, 'init')
    git(origin, 'config', 'user.name', 'Release test')
    git(origin, 'config', 'user.email', 'release@users.noreply.github.com')
    git(origin, 'commit', '--allow-empty', '-m', 'fixture')
    git(origin, 'tag', '-a', 'v4.0.0', '-m', 'fixture release')
    original_tag = git(origin, 'rev-parse', 'refs/tags/v4.0.0')
    checkout = tmp_path / 'checkout'
    git(tmp_path, 'clone', '--no-local', str(origin), str(checkout))
    commit = git(checkout, 'rev-parse', 'v4.0.0^{}')
    git(checkout, 'update-ref', 'refs/tags/v4.0.0', commit)
    assert git(checkout, 'cat-file', '-t', 'v4.0.0') == 'commit'

    workflow = yaml.safe_load((Path(__file__).resolve().parents[1] /
                              '.github/workflows/build_wheels.yml').read_text(encoding='utf-8'))
    step = next(s for s in workflow['jobs']['validate-tag']['steps'] if s.get('id') == 'version')
    command = next(line.strip() for line in step['run'].splitlines()
                   if line.strip().startswith('git fetch --force origin'))
    subprocess.run(shlex.split(command.replace('${TAG}', 'v4.0.0')), cwd=checkout, check=True)
    assert git(checkout, 'cat-file', '-t', 'v4.0.0') == 'tag'
    assert git(checkout, 'rev-parse', 'v4.0.0') == original_tag
    assert git(checkout, 'rev-parse', 'v4.0.0^{}') == commit
    assert git(origin, 'rev-parse', 'refs/tags/v4.0.0') == original_tag
