#!/usr/bin/env python3
"""Independent systemd job: bootstrap this instance and preserve API job status."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time


def save(state, job):
    target = state / (job['job_id'] + '.json')
    temp = target.with_suffix('.updater-tmp')
    temp.write_text(json.dumps(job))
    temp.replace(target)


def update(config_path, job_id):
    if not re.fullmatch(r'[0-9a-f]{32}', job_id):
        raise ValueError('Invalid update job ID')
    config_path = Path(config_path).resolve()
    root = Path(__file__).resolve().parents[1]
    if config_path != root / 'var/config/instance.json':
        raise ValueError('Updater configuration must belong to this checkout')
    config = json.loads(config_path.read_text())
    if Path(config['application_root']).resolve() != root:
        raise ValueError('Updater instance mismatch')
    state = root / 'var/jobs'
    job = json.loads((state / (job_id + '.json')).read_text())
    if job.get('action') != 'install' or not job.get('external_worker_update') or job.get('environment') != config['environment']:
        raise ValueError('Expected this instance worker-update job')
    marker = state / 'worker-update.pending'
    if marker.read_text() != job_id:
        raise ValueError('Worker-update ownership mismatch')
    try:
        # The old request handler releases this lock after handing off to systemd.
        with (state / 'deploy.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            head = subprocess.check_output(['git', '-C', str(root), 'rev-parse', 'HEAD'], text=True).strip()
            if head != job['requested_commit']:
                raise ValueError('Checkout changed before worker update')
            if subprocess.check_output(['git', '-C', str(root), 'status', '--porcelain'], text=True).strip():
                raise ValueError('Checkout is dirty; worker update refused')
            command = ['/bin/bash', str(root / 'install-deploy.sh'), '--environment', config['environment'],
                       '--profile', config['profile'], '--url', config['api_url']]
            with (state / (job_id + '.log')).open('ab') as log:
                proc = subprocess.run(command, cwd=str(root), stdin=subprocess.DEVNULL,
                                      stdout=log, stderr=subprocess.STDOUT, timeout=900)
            job['installer_exit_code'] = proc.returncode
            if proc.returncode:
                raise RuntimeError('Worker bootstrap failed; inspect log_tail')
            # Bootstrap checks projects; verify the restarted worker loaded this code too.
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(10)
                sock.connect(str(root / 'var/run/deploy/deploy.sock'))
                sock.sendall(b'{"action":"projects"}\n')
                reply = json.loads(sock.makefile('rb').readline())
            if not reply.get('ok') or reply.get('environment') != config['environment'] or reply.get('worker_commit') != head:
                raise RuntimeError('Refreshed worker health check failed')
            after = subprocess.check_output(['git', '-C', str(root), 'rev-parse', 'HEAD'], text=True).strip()
            if after != head:
                raise RuntimeError('Checkout changed during worker update')
            job.update(state='succeeded', commit=head, health_check='passed', worker_refreshed=True)
    except Exception as error:
        job.update(state='failed', error=str(error)[:2000])
    finally:
        job['finished_at'] = time.time()
        job.setdefault('trace', []).append({'file': 'services/worker_update.py', 'step': 'worker_update_finished', 'ok': job.get('state') == 'succeeded'})
        save(state, job)
        if marker.exists() and marker.read_text() == job_id:
            marker.unlink()
    return 0 if job['state'] == 'succeeded' else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    parser.add_argument('--job-id', required=True)
    args = parser.parse_args()
    os.umask(0o077)
    raise SystemExit(update(args.config, args.job_id))
