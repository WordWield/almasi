# Verify immutable Git exports using Docker's native bind mounts.
import json
import os
import subprocess
import tempfile

from shared_docker import CORE, IMAGE, LOADER, finish, revise, run, wait_for, write


LIBRARIES = ('probe', 'native_probe')
CORE_REMOTE = 'https://github.com/WordWield/almasi.a.git'


# Export one committed revision once, publishing only a complete directory.
# ----------------------------------------------------------------------
def _export(home, name, checkout):
	revision = run('git', '-C', checkout, 'rev-parse', 'HEAD')
	parent   = os.path.join(home, 'versions', 'almasi.' + name)
	target   = os.path.join(parent, revision)

	os.makedirs(parent, exist_ok=True)

	if not os.path.isdir(target):
		with tempfile.TemporaryDirectory(dir=parent) as temporary:
			archive = subprocess.check_output(['git', '-C', checkout, 'archive', revision])
			subprocess.run(['tar', '-xf', '-', '-C', temporary], input=archive, check=True)
			os.rename(temporary, target)

	assert not os.path.exists(os.path.join(target, '.git'))
	return target


# Advance host-only checkouts without changing already exported sources.
# ----------------------------------------------------------------------
def _prepare(home, core):
	selected = {'a': core}

	for name in LIBRARIES:
		checkout = os.path.join(home, 'checkouts', 'almasi.' + name)
		origin   = os.path.join(home, 'origin', 'almasi.' + name + '.git')

		if os.path.isdir(checkout):
			run('git', '-C', checkout, 'pull', '--ff-only', '--quiet')
		else:
			run('git', 'clone', '--quiet', origin, checkout)

		selected[name] = _export(home, name, checkout)

	return selected


# Let Docker bind exact immutable revisions into the unchanged Loader path.
# ----------------------------------------------------------------------
def _launch(home, name, selected, version):
	source = '''import errno
import importlib.metadata
import importlib.util
import os
import time

expected = int(os.environ['EXPECTED'])
name = os.environ['CONTAINER_NAME']
assert importlib.util.find_spec('probe_dep') is None
from almasi import probe, native_probe
import probe_dep
assert probe.revision == native_probe.revision == expected
assert probe_dep.version == f'{expected}.0'
assert importlib.metadata.version('probe-dep') == f'{expected}.0'
for library in ('a', 'probe', 'native_probe'):
	assert not os.path.exists('/libs/almasi.' + library + '/.git')
try:
	with open('/libs/almasi.native_probe/root/later.py', 'a') as stream:
		stream.write('# unexpected write')
except OSError as error:
	assert error.errno == errno.EROFS
else:
	raise AssertionError('Source mount is writable')
open('/probe/signals/' + name + '.ready', 'w').close()
while not os.path.exists('/probe/signals/' + name + '.go'):
	time.sleep(0.05)
print('OBSERVED', name, probe.revision, native_probe.revision,
	native_probe.Later.revision, probe_dep.version, importlib.metadata.version('probe-dep'))
assert native_probe.Later.revision == expected
assert probe.revision == native_probe.revision == expected
assert importlib.metadata.version('probe-dep') == f'{expected}.0'
'''
	command = [
		'docker', 'run', '--name', name,
		'--user', f'{os.getuid()}:{os.getgid()}',
		'--mount', f'type=bind,src={LOADER},dst=/loader,readonly',
		'--mount', f'type=bind,src={home}/wheels,dst=/probe/wheels,readonly',
		'--mount', f'type=bind,src={home}/signals,dst=/probe/signals',
		'-e', 'HOME=/tmp', '-e', 'PYTHONPATH=/loader',
		'-e', 'PIP_DISABLE_PIP_VERSION_CHECK=1',
		'-e', 'PYTHONDONTWRITEBYTECODE=1',
		'-e', 'ALMASI_PATH=/libs', '-e', 'ALMASI_GIT_BASE=/unavailable-origin',
		'-e', f'EXPECTED={version}', '-e', f'CONTAINER_NAME={name}'
	]

	for library, path in selected.items():
		command.extend(['--mount', f'type=bind,src={path},dst=/libs/almasi.{library},readonly'])

	command.extend([
		IMAGE, 'sh', '-c',
		'python -m venv /tmp/probe-env && exec /tmp/probe-env/bin/python -u -c "$1"', 'sh', source
	])

	return subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


# Verify Docker's actual source paths, not a parallel version registry.
# ----------------------------------------------------------------------
def _verify_mounts(name, selected):
	inspection = json.loads(run('docker', 'inspect', name))[0]
	mounts     = {mount['Destination']: mount for mount in inspection['Mounts']}

	for library, path in selected.items():
		mount = mounts['/libs/almasi.' + library]

		assert mount['Type'] == 'bind'
		assert mount['Source'] == path
		assert not mount['RW']

	print('MOUNTS', name, json.dumps(selected), flush=True)


# Release the delayed native component lookup and verify the resulting version.
# ----------------------------------------------------------------------
def _verify_result(home, name, process, version):
	write(os.path.join(home, 'signals', name + '.go'), '')
	result = finish(process)

	assert result['code'] == 0
	assert f'OBSERVED {name} {version} {version} {version} {version}.0 {version}.0' in result['stdout']
	assert 'Dependencies installed' in result['stderr']
	assert 'Cloned' not in result['stderr'] and 'Updated' not in result['stderr']


# Exercise independent containers before and after host-only Git updates.
# ----------------------------------------------------------------------
def _investigate(home):
	for name in ('origin', 'wheels', 'checkouts', 'signals'):
		os.makedirs(os.path.join(home, name))

	for name in LIBRARIES:
		path = os.path.join(home, 'origin', f'almasi.{name}.git')
		os.makedirs(os.path.join(path, 'root'))
		run('git', 'init', '-q', '-b', 'main', path)

	revise(home, 1)

	core = os.path.join(home, 'checkouts', 'almasi.a')
	run('git', 'init', '-q', core)
	run('git', '-C', core, 'fetch', '-q', '--depth=1', CORE_REMOTE, CORE)
	run('git', '-C', core, 'checkout', '-q', 'FETCH_HEAD')
	assert run('git', '-C', core, 'rev-parse', 'HEAD') == CORE

	core_version = _export(home, 'a', core)
	first        = _prepare(home, core_version)

	assert _prepare(home, core_version) == first

	names = [f'almasi-versions-{os.path.basename(home)}-{index}' for index in range(4)]

	try:
		run('docker', 'pull', IMAGE)

		old = [_launch(home, name, first, 1) for name in names[:2]]

		for name in names[:2]:
			wait_for(os.path.join(home, 'signals'), name + '.ready')
			_verify_mounts(name, first)

		new_probe, new_native = revise(home, 2)
		second                = _prepare(home, core_version)

		assert first['a'] == second['a']
		assert first['probe'] != second['probe']
		assert first['native_probe'] != second['native_probe']
		assert os.path.basename(second['probe']) == new_probe
		assert os.path.basename(second['native_probe']) == new_native
		assert _prepare(home, core_version) == second

		new = [_launch(home, name, second, 2) for name in names[2:]]

		for name in names[2:]:
			wait_for(os.path.join(home, 'signals'), name + '.ready')
			_verify_mounts(name, second)

		for name, process in zip(names[:2], old):
			_verify_result(home, name, process, 1)

		for name, process in zip(names[2:], new):
			_verify_result(home, name, process, 2)

		for name in LIBRARIES:
			parent = os.path.join(home, 'versions', 'almasi.' + name)
			assert set(os.listdir(parent)) == {os.path.basename(first[name]), os.path.basename(second[name])}

		print('PASS immutable shared revisions, native lazy loading and independent dependencies', flush=True)
	finally:
		for name in names:
			subprocess.run(['docker', 'rm', '-f', name], capture_output=True, text=True)


if __name__ == '__main__':
	with tempfile.TemporaryDirectory(prefix='versions-') as home:
		_investigate(home)
