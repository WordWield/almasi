# Directory flock: frozen experimental protocol

Baseline Loader 42f45c8912ea48e07797378a94b159ad78a4bb11. No production source changes;
the patch is applied only to a disposable copy. Keep clone and _prepare
separate, preserve their signatures, Git diagnostics, fallback behavior,
process-local identity, dependency installation outside the file lock.
One private context manager, no lock files, new classes or dependencies.

Acceptance:
1. Linux and macOS: eight independent Python processes simultaneously
   import or directly clone a previously absent library. All succeed, one
   real clone, valid clean checkout. Eight concurrent imports after an
   upstream update all observe the new value. Native Git write intervals
   must not overlap. Use a start barrier and a tracing wrapper which only
   delays and observes real Git commands, never locks or retries them.
2. Docker on Linux: four independent containers run the same cold/warm
   test. Half mount the shared cache under a different container path to
   verify the lock follows the underlying directory, not a string key.
3. Existing Loader tests, including CLI, local source and canonical identity.
   A failed pull must still use the local revision. No auxiliary lock files.
4. Crash boundary: kill a Python lock owner with no Git child; another
   process must acquire the lock. Separately kill a Python owner while a
   real Git subprocess is pending. Establish whether the surviving child
   can execute after the next owner starts. Report any unsafe overlap;
   do not change the approved candidate to hide a counterexample.

The experiment verifies cooperating Loader processes only. External Git
commands, running lazy readers, dependency consistency during arbitrary
updates, hostile writers and network filesystems are outside this scope.
Successful normal trials do not certify crash-safe Git operations.
