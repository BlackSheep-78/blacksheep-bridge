"""Automatic local-dev file fixtures; no application files are changed."""
import contextlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from urllib.parse import urlsplit


@contextlib.contextmanager
def file_fixtures(url, acceptance, config_path=None):
    config_path = Path(config_path or acceptance.instance_config)
    if not config_path.is_file():
        yield
        return
    config = json.loads(config_path.read_text(encoding='utf-8'))
    if config.get('api_url', '').rstrip('/') != url.rstrip('/'):
        yield
        return
    if config.get('environment') != 'dev' or config.get('profile') != 'authoring':
        yield
        return
    root = Path(config['project_root'])
    if not root.is_absolute() or root.is_symlink() or root.resolve() != config_path.resolve().parents[2].parent:
        raise ValueError('Automatic fixtures require the matching local instance project root')
    previous = {key: os.environ.get(key) for key in ('BRIDGE_TEST_ALLOW_FIXTURES', 'BRIDGE_TEST_LINK_FIXTURE')}
    old_root = getattr(acceptance, 'fixture_cleanup_root', None)
    prepared = None
    try:
        # Keep hardlink test files separate from the readable canary.
        prepared = Path(tempfile.mkdtemp(prefix='acceptance-fixture-links-', dir=str(root)))
        (prepared / 'target.txt').write_text('acceptance readable canary\n')
        (prepared / 'nested').mkdir()
        (prepared / 'symlink-file').symlink_to('target.txt')
        (prepared / 'symlink-dir').symlink_to('nested', target_is_directory=True)
        (prepared / 'hardlink-target').write_text('acceptance blocked hardlink\n')
        os.link(str(prepared / 'hardlink-target'), str(prepared / 'hardlink-file'))
        os.environ['BRIDGE_TEST_ALLOW_FIXTURES'] = '1'
        os.environ['BRIDGE_TEST_LINK_FIXTURE'] = prepared.name
        acceptance.fixture_cleanup_root = root
        yield
    finally:
        acceptance.fixture_cleanup_root = old_root
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        if prepared is not None:
            shutil.rmtree(str(prepared))


def cleanup_created_folder(root, name):
    """Only remove the exact UUID-named folder this test created."""
    root = Path(root)
    if not re.fullmatch(r'acceptance-fixture-[0-9a-f]{32}', name):
        raise ValueError('Unexpected fixture folder name')
    path = root / name
    if path.is_symlink():
        raise ValueError('Fixture root was replaced by a symlink')
    if path.exists():
        shutil.rmtree(str(path))
