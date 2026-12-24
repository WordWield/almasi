# Loader internals

Install the loader once in a Python 3.11+ environment with Git and pip available:

```sh
pip install almasi
```

```python
from almasi import a, o
```

Acquisition reports one progress line per library preparation on stderr.
Interactive terminals update the active spinner in place during cloning,
checking for updates and installing dependencies. Both interactive and redirected
streams receive one final outcome (`Up to date`, a local-version warning or a failure).
Subprocess diagnostics may add lines on errors. Failed Git and pip commands also report captured
stdout and stderr before the original error propagates or the local checkout
is reused. The private loader progress context has no dependency
on Almasi Core.

Only library names belong to the public `almasi` namespace. Internal classes are not application APIs.

The loader owns acquisition and delegation to a library's Python entry point. Core architecture primitives live in [almasi.a](https://github.com/WordWield/almasi.a); every library follows the same acquisition contract.

On first access in a process, a missing repository is cloned; an existing Git checkout is fast-forwarded when possible. Its requirements are installed when their content has no matching successful installation record in the active Python environment, and its entry point executes under `almasi.<name>`. Repeated imports reuse the same identity. A failed update uses the local checkout, but a failed initial clone, dependency installation or import is an error.

- `ALMASI_PATH`: checkout parent (default `~/almasi/libraries`).
  Since 0.2.6, existing checkouts at `~/.cache/almasi/libraries` are left untouched; set `ALMASI_PATH` to reuse them or move them manually.
- `ALMASI_GIT_BASE`: trusted Git origin base (default `https://github.com/WordWield`).
- Internal implementation `from almasi._libraries import _Libraries`: `get_path(name)`, `get_url(name)`, `is_cloned(name)`, `clone(name)`, `imp(name)`; names are public snake_case. `imp` returns the canonical published object.
- `_Libraries.run(name, arguments, entry=None, cwd=None)`: acquire the named library and replace the current process with its standalone Python entry point (or the trusted relative `entry` path), forwarding the list of string arguments. If `cwd` is supplied, change to that directory after acquisition and before execution; otherwise preserve the caller's directory. A missing script raises `FileNotFoundError`. This operation does not return on successful execution. This internal loader contract is used by the first-party `almasi.cli`, not by applications.
- Internal implementation `from almasi._git import _Git`: `clone(url, directory, timeout=None)` returns the checkout path; `pull(directory, timeout=None)` performs a fast-forward update; `is_repository(directory)` checks a checkout root. Git failures retain their native exceptions.

A repository named `almasi.<name>` provides `<name>.py` or `_<name>.py` in the repository root (the unprefixed file takes precedence) and optionally `requirements.txt`. Local directories without Git metadata are not updated. The underscore form prevents the entry file from shadowing a top-level dependency of the same name. Both forms import under the unchanged canonical `almasi.<name>` name. Libraries may publish their own runtime object in `sys.modules`.

Acquisition executes trusted Git code and installs dependencies. It is not a sandbox or a pinned release resolver. The current policy follows the checkout's upstream branch; use a local source tree for a fixed revision. Updates do not reload an already imported library. Cross-process checkout updates are not transactional.

Migrating from 0.1.x: reinstall the loader once, then use `from almasi import a` and `a.extend(...)` instead of `import almasi` and `almasi.extend(...)`. Architecture services belong to `a`. Since 0.2.1, the loader exposes only library names; its implementation classes are private. Applications use `a.services.Git` for checkout operations.

## Dependency installation records

Since 0.2.4, the loader hashes the actual bytes of each library's `requirements.txt` using SHA-256. After pip succeeds, it atomically records that digest in `<sys.prefix>/.almasi/almasi.<name>.sha256`. A matching record skips pip, including across new processes; a missing or different record runs pip. A failed installation leaves no successful record. The active Python environment must be writable. No additional package manager is required.

The record tracks the top-level requirements file, not the installed package state. Manual package removal or replacement, changes to nested requirements or local dependency sources, and changes to pip configuration are not detected. Remove the corresponding `.sha256` file to force a dependency installation on the next acquisition. Removing `<sys.prefix>/.almasi/` resets all records for that environment. Separate environments have independent records; concurrent updates and installations are not transactional.

## Command line

`almasi --version` prints the installed loader distribution version and exits
without acquiring libraries or contacting Git.

Other invocations of `almasi` (or `python -m almasi`) acquire and execute the dynamically updated [almasi.cli](https://github.com/WordWield/almasi.cli), forwarding arguments unchanged. Its public class methods own command names, signatures and help; consult `almasi --help` for the current interface. The loader remains responsible for acquisition and process replacement. Project workspaces are under `~/almasi/projects/<user>/<project>/`, independently of the caller's directory.

Use `almasi lib run <library> ...`, `almasi lib test <library>` and `almasi project start <name>` with the current CLI. No CLI download is attempted during pip installation or ordinary Python imports.

## Testing

The installed-loader test suite uses an actual CLI checkout as a local Git
fixture. Set `ALMASI_CLI_SOURCE` and `ALMASI_CORE_SOURCE` to the absolute paths
of `almasi.cli` and `almasi.a` checkouts before running `python -m unittest discover -s tests` from the
loader repository. CI supplies pinned CLI and Core revisions and tests the installed
wheel outside the loader checkout.

## Publishing

The PyPI package is the loader only. Its release workflow builds and checks the distributions, then publishes with GitHub OIDC Trusted Publishing. Configure the PyPI Trusted Publisher for `WordWield/almasi`, workflow `publish.yml`, environment `pypi` before publishing a release. Core changes are delivered through Git without another PyPI release.
