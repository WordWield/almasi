# Exercise the approved candidate with native processes and Git.
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time


IMAGE = 'python:3.11'
TIMEOUT = 90
CANDIDATE = os.path.realpath(sys.argv[1])
DOCKER = '--docker' in sys.argv
WORKERS = 4 if DOCKER else 8
REAL_GIT = shutil.which('git')

SOURCE = '''import os
import time
import almasi
from almasi._libraries import _Libraries

assert os.path.realpath(almasi.__file__) == os.path.join(os.environ['EXPECTED_LOADER'], 'almasi', '__init__.py')
root = os.environ['TRACE']
name = os.environ['WORKER']
open(os.path.join(root, name + '.ready'), 'w').close()
while not os.path.exists(os.path.join(root, 'go')):
	time.sleep(0.02)
if os.environ['MODE'] == 'clone':
	print(_Libraries.clone('probe'), flush=True)
else:
	from almasi import probe
	print(probe.value, flush=True)
'''

TRACE = '''#!/bin/sh
case " $* " in
	" clone "*|*" pull "*)
		printf '%s start %s\n' "$WORKER" "$*" >> "$TRACE/events"
		if [ "$WORKER" = crash ]; then
			touch "$TRACE/child.ready"
			while [ ! -e "$TRACE/child.go" ]; do sleep 0.02; done
		fi
		sleep 0.15
		"$REAL_GIT" "$@"
		status=$?
		printf '%s end %s\n' "$WORKER" "$status" >> "$TRACE/events"
		if [ "$WORKER" = crash ]; then touch "$TRACE/child.done"; fi
		exit "$status"
		;;
esac
exec "$REAL_GIT" "$@"
'''


# Preserve actual command results and diagnostics.
# ----------------------------------------------------------------------
def _run(*command):
	result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=TIMEOUT)
	return result.stdout.strip()


# Write a test fixture or synchronization marker.
# ----------------------------------------------------------------------
def _write(path, content):
	with open(path, 'w') as stream:
		stream.write(content)


# Wait for a concrete process observation.
# ----------------------------------------------------------------------
def _wait(path):
	deadline = time.monotonic() + TIMEOUT

	while not os.path.exists(path):
		assert time.monotonic() < deadline, path
		time.sleep(0.02)


# Publish a real upstream revision.
# ----------------------------------------------------------------------
def _commit(origin, value):
	_write(os.path.join(origin, 'probe.py'), f'value = {value}\n')
	_run('git', '-C', origin, 'add', '.')
	_run('git', '-C', origin, '-c', 'user.name=Probe', '-c', 'user.email=probe@example.test',
		'-c', 'commit.gpgSign=false', 'commit', '-qm', str(value))
	return _run('git', '-C', origin, 'rev-parse', 'HEAD')


# Run a separate Loader process, optionally with a different mount alias.
# ----------------------------------------------------------------------
def _launch(home, name, mode, alias=False):
	cache = os.path.join(home, 'cache')
	env   = dict(os.environ, ALMASI_PATH=cache, ALMASI_GIT_BASE=os.path.join(home, 'origin'),
		PYTHONPATH=CANDIDATE, EXPECTED_LOADER=CANDIDATE, PYTHONDONTWRITEBYTECODE='1',
		TRACE=os.path.join(home, 'trace'),
		WORKER=name, MODE=mode, REAL_GIT=REAL_GIT, PATH=os.path.join(home, 'bin') + ':' + os.environ['PATH'])

	command = [sys.executable, '-u', '-c', SOURCE]

	if DOCKER:
		command = [
			'docker', 'run', '--rm', '--name', name, '--user', f'{os.getuid()}:{os.getgid()}',
			'--mount', f'type=bind,src={home},dst=/probe',
			'--mount', f'type=bind,src={cache},dst=/alternate',
			'--mount', f'type=bind,src={CANDIDATE},dst=/loader,readonly',
			'-e', 'HOME=/tmp', '-e', 'PYTHONPATH=/loader', '-e', 'PYTHONDONTWRITEBYTECODE=1',
			'-e', 'EXPECTED_LOADER=/loader',
			'-e', 'ALMASI_GIT_BASE=/probe/origin', '-e', 'TRACE=/probe/trace',
			'-e', 'PATH=/probe/bin:/usr/local/bin:/usr/bin:/bin', '-e', 'REAL_GIT=/usr/bin/git',
			'-e', f'WORKER={name}', '-e', f'MODE={mode}',
			'-e', 'ALMASI_PATH=' + ('/alternate' if alias else '/probe/cache'),
			IMAGE, 'python', '-u', '-c', SOURCE
		]

	return subprocess.Popen(command, cwd=home, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
		text=True, start_new_session=True)


# Collect native exits without interpreting a warning as a successful update.
# ----------------------------------------------------------------------
def _finish(process):
	stdout, stderr = process.communicate(timeout=TIMEOUT)
	result         = dict(code=process.returncode, stdout=stdout.strip(), stderr=stderr)
	print(json.dumps(result), flush=True)
	return result


# Check intervals of all actual mutating Git invocations.
# ----------------------------------------------------------------------
def _verify_trace(trace, expected_clones):
	with open(os.path.join(trace, 'events')) as stream:
		events = stream.read().splitlines()

	active = None
	clones = 0

	for event in events:
		name, phase, details = event.split(' ', 2)

		if phase == 'start':
			assert active is None, events
			active = name

			if details.startswith('clone '):
				clones += 1
		else:
			assert active == name and details == '0', events
			active = None

	assert active is None and clones == expected_clones, events
	print('SERIAL', len(events) // 2, 'Git operations, clones', clones, flush=True)


# Release simultaneous startup and verify real checkout contents.
# ----------------------------------------------------------------------
def _trial(home, revision, value, cold):
	trace = os.path.join(home, 'trace')
	names = [f'flock-{os.path.basename(home)}-{index}' for index in range(WORKERS)]
	_write(os.path.join(trace, 'events'), '')

	processes = []

	try:
		for index, name in enumerate(names):
			mode = 'clone' if cold and index % 2 == 0 else 'import'
			processes.append(_launch(home, name, mode, index % 2 == 0))

		for name in names:
			_wait(os.path.join(trace, name + '.ready'))

		_write(os.path.join(trace, 'go'), '')

		for index, process in enumerate(processes):
			result = _finish(process)
			assert result['code'] == 0 and 'Using local version' not in result['stderr']

			if not cold or index % 2:
				assert result['stdout'] == str(value), result
			else:
				assert result['stdout'].endswith('/almasi.probe'), result

		checkout = os.path.join(home, 'cache', 'almasi.probe')
		assert _run('git', '-C', checkout, 'rev-parse', 'HEAD') == revision
		assert not _run('git', '-C', checkout, 'status', '--porcelain')
		assert os.listdir(os.path.dirname(checkout)) == ['almasi.probe']
		_verify_trace(trace, int(cold))
	finally:
		for name, process in zip(names, processes):
			if DOCKER:
				subprocess.run(['docker', 'rm', '-f', name], capture_output=True, text=True)

			if process.poll() is None:
				os.killpg(process.pid, signal.SIGKILL)
				process.communicate(timeout=TIMEOUT)

		for marker in ['go', *[name + '.ready' for name in names]]:
			path = os.path.join(trace, marker)

			if os.path.exists(path):
				os.unlink(path)


# Preserve the existing local-source fallback if upstream is unavailable.
# ----------------------------------------------------------------------
def _verify_offline(home, origin):
	trace = os.path.join(home, 'trace')
	name  = 'offline'

	os.rename(origin, origin + '.offline')
	_write(os.path.join(trace, 'go'), '')
	process = _launch(home, name, 'import')

	try:
		result = _finish(process)
		assert result['code'] == 0 and result['stdout'] == '200'
		assert 'Using local version' in result['stderr']
		print('PASS offline fallback', flush=True)
	finally:
		os.rename(origin + '.offline', origin)

		if process.poll() is None:
			os.killpg(process.pid, signal.SIGKILL)
			process.communicate(timeout=TIMEOUT)


# Test the kernel lifetime of a directory lock without a Git child.
# ----------------------------------------------------------------------
def _verify_release(home):
	cache = os.path.join(home, 'cache')
	owner = subprocess.Popen([sys.executable, '-u', '-c',
		'import fcntl, os, sys, time; fd=os.open(sys.argv[1], os.O_RDONLY); '
		'fcntl.flock(fd, fcntl.LOCK_EX); print("LOCKED", flush=True); time.sleep(60)', cache],
		stdout=subprocess.PIPE, text=True)

	try:
		assert owner.stdout.readline().strip() == 'LOCKED'
		owner.kill()
		owner.wait(timeout=TIMEOUT)
		_run(sys.executable, '-c',
			'import fcntl, os, sys; fd=os.open(sys.argv[1], os.O_RDONLY); '
			'fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); os.close(fd)', cache)
		print('PASS kernel lock released on owner death', flush=True)
	finally:
		if owner.poll() is None:
			owner.kill()
			owner.wait(timeout=TIMEOUT)


# Expose the exact boundary of a lock owned by Python rather than Git.
# ----------------------------------------------------------------------
def _verify_orphan(home):
	trace = os.path.join(home, 'trace')
	cache = os.path.join(home, 'cache')
	shutil.rmtree(os.path.join(cache, 'almasi.probe'))
	_write(os.path.join(trace, 'events'), '')
	_write(os.path.join(trace, 'go'), '')

	first = _launch(home, 'crash', 'clone')
	second = None

	try:
		_wait(os.path.join(trace, 'child.ready'))
		first.kill()
		first.wait(timeout=TIMEOUT)

		second = _launch(home, 'survivor', 'clone')
		result = _finish(second)
		assert result['code'] == 0
		_write(os.path.join(trace, 'child.go'), '')
		_wait(os.path.join(trace, 'child.done'))
		first.communicate(timeout=TIMEOUT)

		with open(os.path.join(trace, 'events')) as stream:
			events = stream.read().splitlines()

		assert events[0].startswith('crash start clone ')
		assert events[1].startswith('survivor start clone ')
		assert events[2] == 'survivor end 0'
		assert events[3].startswith('crash end ') and events[3] != 'crash end 0'
		print('OBSERVED crash boundary', json.dumps(events), flush=True)
	finally:
		_write(os.path.join(trace, 'child.go'), '')

		for process in (first, second):
			if process is not None:
				try:
					os.killpg(process.pid, signal.SIGKILL)
				except ProcessLookupError:
					assert process.poll() is not None

				process.communicate(timeout=TIMEOUT)


# Prepare the local origin and execute all observations.
# ----------------------------------------------------------------------
def _investigate(home):
	for name in ('cache', 'origin', 'bin', 'trace'):
		os.makedirs(os.path.join(home, name))

	origin = os.path.join(home, 'origin', 'almasi.probe.git')
	_run('git', 'init', '-q', '-b', 'main', origin)
	path = os.path.join(home, 'bin', 'git')
	_write(path, TRACE)
	os.chmod(path, 0o755)

	if DOCKER:
		_run('docker', 'pull', IMAGE)

	_trial(home, _commit(origin, 1), 1, True)
	_trial(home, _commit(origin, 200), 200, False)

	if not DOCKER:
		_verify_offline(home, origin)
		_verify_release(home)
		_verify_orphan(home)

	print('PASS normal concurrency; crash boundary reported separately', flush=True)


if __name__ == '__main__':
	with tempfile.TemporaryDirectory(prefix='flock-') as home:
		_investigate(os.path.realpath(home))
