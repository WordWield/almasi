# Verify shared checkout behavior using actual Docker, Git and pip.
import json
import os
import subprocess
import tempfile
import time
import zipfile

from shutil import rmtree


CORE = '416ad5ba8072269492a50e0e90af4dba0125867b'
IMAGE = 'python:3.11'
LOADER = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


# Run native commands and preserve their diagnostics.
# ----------------------------------------------------------------------
def run(*command):
	result = subprocess.run(command, check=True, capture_output=True, text=True)
	return result.stdout.strip()


# Write the disposable source fixture.
# ----------------------------------------------------------------------
def write(path, content):
	with open(path, 'w') as stream:
		stream.write(content)


# Publish an actual revision to the local Git origin.
# ----------------------------------------------------------------------
def commit(path):
	run('git', '-C', path, 'add', '.')
	run('git', '-C', path, '-c', 'user.name=Probe', '-c', 'user.email=probe@example.test',
		'-c', 'commit.gpgSign=false', 'commit', '-qm', 'Revision')
	return run('git', '-C', path, 'rev-parse', 'HEAD')


# Create a minimal valid wheel for an offline native pip installation.
# ----------------------------------------------------------------------
def wheel(directory, version):
	name = f'probe_dep-{version}'
	dist = name + '.dist-info'
	path = os.path.join(directory, name + '-py3-none-any.whl')
	with zipfile.ZipFile(path, 'w') as archive:
		archive.writestr('probe_dep.py', f'version = {version!r}\n')
		archive.writestr(dist + '/METADATA', f'Metadata-Version: 2.1\nName: probe-dep\nVersion: {version}\n')
		archive.writestr(dist + '/WHEEL', 'Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n')
		archive.writestr(dist + '/RECORD', '')


# Set the entry, lazy component and dependency to one coherent revision.
# ----------------------------------------------------------------------
def revise(home, version):
	probe  = os.path.join(home, 'origin', 'almasi.probe.git')
	native = os.path.join(home, 'origin', 'almasi.native_probe.git')

	write(os.path.join(probe, 'probe.py'), f'revision = {version}\n')
	write(os.path.join(probe, 'requirements.txt'),
		f'--no-index\n--find-links /probe/wheels\nprobe-dep=={version}.0\n')
	write(os.path.join(native, 'native_probe.py'),
		f'from almasi import a\nnative_probe = a.extend(\'native_probe\')\nnative_probe.revision = {version}\n')
	write(os.path.join(native, 'root', 'later.py'),
		f'from almasi import a\nclass Later(a.Module):\n\trevision = {version}\n')

	wheel(os.path.join(home, 'wheels'), f'{version}.0')
	return commit(probe), commit(native)


# Start one isolated Python interpreter with the shared checkout mount.
# ----------------------------------------------------------------------
def launch(home, name, source, gate=''):
	command = [
		'docker', 'run', '--rm', '--name', name,
		'--user', f'{os.getuid()}:{os.getgid()}',
		'-v', f'{home}:/probe', '-v', f'{LOADER}:/loader:ro',
		'-e', 'HOME=/tmp', '-e', 'PYTHONPATH=/loader',
		'-e', 'PIP_DISABLE_PIP_VERSION_CHECK=1',
		'-e', 'PYTHONDONTWRITEBYTECODE=1',
		'-e', 'ALMASI_PATH=/probe/cache', '-e', 'ALMASI_GIT_BASE=/probe/origin',
		'-e', 'PATH=/probe/bin:/usr/local/bin:/usr/bin:/bin',
		'-e', f'GATE={gate}', IMAGE, 'sh', '-c',
		'python -m venv /tmp/probe-env && exec /tmp/probe-env/bin/python -u -c "$1"', 'sh', source
	]
	return subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


# Wait for a fixture observation rather than relying on process timing.
# ----------------------------------------------------------------------
def wait_for(home, marker):
	deadline = time.monotonic() + 180
	while not os.path.exists(os.path.join(home, marker)):
		assert time.monotonic() < deadline, marker
		time.sleep(0.05)


# Capture each independent process result for the evidence log.
# ----------------------------------------------------------------------
def finish(process):
	stdout, stderr = process.communicate(timeout=180)
	result = dict(code=process.returncode, stdout=stdout, stderr=stderr)
	print(json.dumps(result), flush=True)
	return result


# Execute the frozen observations with independent native controls.
# ----------------------------------------------------------------------
def investigate(home):
	for name in ('cache', 'origin', 'wheels', 'bin'):
		os.makedirs(os.path.join(home, name))

	for name in ('probe', 'native_probe'):
		path = os.path.join(home, 'origin', f'almasi.{name}.git')
		os.makedirs(os.path.join(path, 'root'))
		run('git', 'init', '-q', '-b', 'main', path)

	old_probe, old_native = revise(home, 1)

	# The gate delays the real clone only after Loader's absence check.
	# ----------------------------------------------------------------------
	gate = os.path.join(home, 'bin', 'git')
	write(gate, '''#!/bin/sh
if [ "$1" = clone ] && [ -n "$GATE" ]; then
	touch "/probe/$GATE.ready"
	while [ ! -e "/probe/$GATE.go" ]; do sleep 0.05; done
fi
exec /usr/bin/git "$@"
''')
	os.chmod(gate, 0o755)

	probe = '''import importlib.util
assert importlib.util.find_spec('probe_dep') is None
from almasi import probe
import probe_dep
print('PROBE', probe.revision, probe_dep.version)
'''
	prefix = 'almasi-shared-' + os.path.basename(home)
	names  = [prefix + '-' + str(index) for index in range(7)]

	try:
		run('docker', 'pull', IMAGE)

		first  = launch(home, names[0], probe, 'first')
		second = launch(home, names[1], probe, 'second')
		wait_for(home, 'first.ready')
		wait_for(home, 'second.ready')
		write(os.path.join(home, 'first.go'), '')
		initial = finish(first)
		write(os.path.join(home, 'second.go'), '')
		collision = finish(second)

		assert initial['code'] == 0 and 'PROBE 1 1.0' in initial['stdout']
		assert collision['code'] != 0 and 'clone' in collision['stderr']
		print('OBSERVED cold clone race: second native clone fails', flush=True)

		# Pin the actual Core independently of the fixture revisions.
		# ----------------------------------------------------------------------
		core = os.path.join(home, 'cache', 'almasi.a')
		run('git', 'init', '-q', core)
		run('git', '-C', core, 'fetch', '-q', '--depth=1', 'https://github.com/WordWield/almasi.a.git', CORE)
		run('git', '-C', core, 'checkout', '-q', 'FETCH_HEAD')
		assert run('git', '-C', core, 'rev-parse', 'HEAD') == CORE
		rmtree(os.path.join(core, '.git'))

		old_source = '''import os
import time
from almasi import probe, native_probe
import probe_dep
assert probe.revision == native_probe.revision == 1
assert probe_dep.version == '1.0'
open('/probe/old.ready', 'w').close()
while not os.path.exists('/probe/old.go'):
	time.sleep(0.05)
print('OLD', probe.revision, native_probe.revision, native_probe.Later.revision, probe_dep.version)
'''
		old = launch(home, names[2], old_source)
		wait_for(home, 'old.ready')
		new_probe, new_native = revise(home, 2)

		warm_source = '''import os
import time
open('/probe/warm-' + os.environ['GATE'] + '.ready', 'w').close()
while not os.path.exists('/probe/warm.go'):
	time.sleep(0.05)
''' + probe
		left  = launch(home, names[3], warm_source, 'left')
		right = launch(home, names[4], warm_source, 'right')
		wait_for(home, 'warm-left.ready')
		wait_for(home, 'warm-right.ready')
		write(os.path.join(home, 'warm.go'), '')
		results = [finish(left), finish(right)]
		checkout = os.path.join(home, 'cache', 'almasi.probe')
		head     = run('git', '-C', checkout, 'rev-parse', 'HEAD')
		dirty    = run('git', '-C', checkout, 'status', '--porcelain', '--untracked-files=no')
		print('OBSERVED warm results', json.dumps(results), 'HEAD', head, 'dirty', repr(dirty), flush=True)
		print('WARM expected HEAD', new_probe, 'original HEAD', old_probe, flush=True)

		# A separate launch controls for an unavailable or malformed origin.
		# ----------------------------------------------------------------------
		control = finish(launch(home, names[6], probe))
		assert control['code'] == 0 and 'PROBE 2 2.0' in control['stdout']
		assert run('git', '-C', checkout, 'rev-parse', 'HEAD') == new_probe
		assert not run('git', '-C', checkout, 'status', '--porcelain', '--untracked-files=no')

		new_source = '''from almasi import native_probe
print('NEW', native_probe.revision, native_probe.Later.revision)
'''
		new = finish(launch(home, names[5], new_source))
		assert new['code'] == 0 and 'NEW 2 2' in new['stdout']
		checkout = os.path.join(home, 'cache', 'almasi.native_probe')
		assert run('git', '-C', checkout, 'rev-parse', 'HEAD') == new_native
		write(os.path.join(home, 'old.go'), '')
		previous = finish(old)
		assert previous['code'] == 0 and 'OLD 1 1 2 1.0' in previous['stdout']
		print('OBSERVED mixed native revision; independent installed dependencies', flush=True)
	finally:
		for name in names:
			subprocess.run(['docker', 'rm', '-f', name], capture_output=True, text=True)

	print('PASS frozen observations; deployment invariants falsified', flush=True)


if __name__ == '__main__':
	with tempfile.TemporaryDirectory(prefix='shared-docker-') as home:
		investigate(home)
