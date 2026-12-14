# ==============================================================================
# TEST LIBRARIES
# ==============================================================================
# PURPOSE:
# Verify acquisition and identity independently of the Core architecture.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Local Git fixtures and loader contract checks.
# Delegates: Repository operations to Git and Python identity to the loader.
# ==============================================================================

import os
import subprocess
import sys
import sysconfig
import tempfile
import unittest

from unittest.mock import patch

import almasi
from almasi._libraries import _Libraries


class TestLibraries(unittest.TestCase):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Commit changes to a local fixture without user-specific Git settings.
	# ----------------------------------------------------------------------
	def _commit(self, directory):
		subprocess.run(['git', '-C', directory, 'add', '.'], check=True)
		subprocess.run([
			'git', '-C', directory,
			'-c', 'user.name=Almasi Test',
			'-c', 'user.email=test@example.test',
			'-c', 'commit.gpgSign=false',
			'-c', f'core.hooksPath={os.devnull}',
			'commit', '-qm', 'Fixture'
		], check=True)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Keep implementation names outside the public library namespace.
	# ----------------------------------------------------------------------
	def test_private_loader_namespace(self):
		self.assertFalse([name for name in vars(almasi) if not name.startswith('_')])
		self.assertFalse(hasattr(almasi, 'Git'))
		self.assertFalse(hasattr(almasi, 'Libraries'))
		self.assertEqual(_Libraries.__name__, '_Libraries')

	# Load a library without acquiring Core or changing the loader identity.
	# ----------------------------------------------------------------------
	def test_independent_import(self):
		with tempfile.TemporaryDirectory() as home:
			path = os.path.join(home, 'almasi.example')
			os.makedirs(path)

			with open(os.path.join(path, 'example.py'), 'w') as stream:
				stream.write('value = 7\n')

			with patch.dict(os.environ, {'ALMASI_PATH': home}), patch.dict(sys.modules):
				library = almasi.example

				self.assertEqual(library.value, 7)
				self.assertIs(library, almasi.example)
				self.assertIs(library, sys.modules['almasi.example'])
				self.assertIs(almasi, sys.modules['almasi'])
				self.assertNotIn('almasi.a', sys.modules)

	# Update before a new import but never replace a loaded module.
	# ----------------------------------------------------------------------
	def test_git_update(self):
		with tempfile.TemporaryDirectory() as home:
			origin = os.path.join(home, 'almasi.example.git')
			cache  = os.path.join(home, 'cache')
			os.makedirs(origin)

			subprocess.run(['git', 'init', '-q', origin], check=True)

			entry = os.path.join(origin, 'example.py')

			with open(entry, 'w') as stream:
				stream.write('value = 1\n')

			self._commit(origin)

			with patch.dict(os.environ, {'ALMASI_PATH': cache, 'ALMASI_GIT_BASE': home}):
				with patch.dict(sys.modules):
					library = _Libraries.imp('example')
					self.assertEqual(library.value, 1)

					with open(entry, 'w') as stream:
						stream.write('value = 200\n')

					self._commit(origin)
					self.assertIs(_Libraries.imp('example'), library)
					self.assertEqual(library.value, 1)

				with patch.dict(sys.modules):
					self.assertEqual(_Libraries.imp('example').value, 200)

	# A failed entry must not leave an apparently imported library.
	# ----------------------------------------------------------------------
	def test_failed_entry(self):
		with tempfile.TemporaryDirectory() as home:
			path = os.path.join(home, 'almasi.broken')
			os.makedirs(path)

			with open(os.path.join(path, 'broken.py'), 'w') as stream:
				stream.write('raise RuntimeError("broken")\n')

			with patch.dict(os.environ, {'ALMASI_PATH': home}):
				with self.assertRaisesRegex(RuntimeError, 'broken'):
					_Libraries.imp('broken')

				self.assertNotIn('almasi.broken', sys.modules)

	# Reject invalid names without invoking Git or constructing unsafe paths.
	# ----------------------------------------------------------------------
	def test_invalid_name(self):
		with self.assertRaises(ValueError):
			_Libraries.imp('../outside')

	# Exercise both installed CLI entry forms using a real Git checkout.
	# ----------------------------------------------------------------------
	def test_cli(self):
		with tempfile.TemporaryDirectory() as home:
			origin = os.path.join(home, 'almasi.example.git')
			cache  = os.path.join(home, 'cache')
			os.makedirs(origin)

			subprocess.run(['git', 'init', '-q', origin], check=True)

			with open(os.path.join(origin, 'example.py'), 'w') as stream:
				stream.write('''import os
import sys

if __name__ == '__main__':
	print(os.getcwd())
	print(repr(sys.argv[1:]))
	sys.exit(7)
''')

			self._commit(origin)

			environment = dict(os.environ, ALMASI_PATH=cache, ALMASI_GIT_BASE=home)
			commands    = [
				[sys.executable, '-m', 'almasi'],
				[os.path.join(sysconfig.get_path('scripts'), 'almasi')]
			]

			for command in commands:
				with self.subTest(command=command):
					process = subprocess.run(
						[*command, 'example', 'demo', 'Word Wield', '--flag'],
						cwd            = home,
						env            = environment,
						capture_output = True,
						text           = True
					)

					self.assertEqual(process.returncode, 7, process.stderr)
					self.assertEqual(process.stdout.splitlines(), [
						os.path.realpath(home),
						repr(['demo', 'Word Wield', '--flag'])
					])
					self.assertTrue(os.path.isdir(os.path.join(cache, 'almasi.example', '.git')))

	# Keep concurrent first imports and updates on a single valid Git checkout.
	# ----------------------------------------------------------------------
	def test_concurrent_git_imports(self):
		with tempfile.TemporaryDirectory() as home:
			origin = os.path.join(home, 'almasi.concurrent_lib.git')
			cache  = os.path.join(home, 'cache')
			entry  = os.path.join(origin, 'concurrent_lib.py')

			subprocess.run(['git', 'init', '-q', origin], check=True)

			environment = dict(os.environ, ALMASI_PATH=cache, ALMASI_GIT_BASE=home)
			command     = [
				sys.executable, '-c',
				'import sys; sys.stdin.readline(); from almasi import concurrent_lib; print(concurrent_lib.value)'
			]

			for value in (1, 200):
				with open(entry, 'w') as stream:
					stream.write(f'value = {value}\n')

				self._commit(origin)
				processes = []

				try:
					for _ in range(8):
						processes.append(subprocess.Popen(
							command,
							cwd    = home,
							env    = environment,
							stdin  = subprocess.PIPE,
							stdout = subprocess.PIPE,
							stderr = subprocess.PIPE,
							text   = True
						))

					for process in processes:
						process.stdin.write('\n')
						process.stdin.flush()

					for process in processes:
						stdout, stderr = process.communicate(timeout=60)
						self.assertEqual(process.returncode, 0, stderr)
						self.assertEqual(stdout.strip(), str(value))
						self.assertNotIn('Using local version', stderr)
				finally:
					for process in processes:
						if process.poll() is None:
							process.kill()

						process.communicate(timeout=60)

				checkout = os.path.join(cache, 'almasi.concurrent_lib')
				actual   = subprocess.check_output(['git', '-C', checkout, 'rev-parse', 'HEAD'], text=True)
				expected = subprocess.check_output(['git', '-C', origin, 'rev-parse', 'HEAD'], text=True)

				self.assertEqual(actual, expected)
				self.assertEqual(os.listdir(cache), ['almasi.concurrent_lib'])
