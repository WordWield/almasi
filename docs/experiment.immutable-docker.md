# Immutable shared library revisions: frozen protocol

Follow-up to run 49359412852. Loader and Core unchanged, same pinned
revisions as the shared checkout experiment.

The proposed deployment uses one trusted host updater. Its ordinary Git
checkouts are private to the host. Each selected commit is exported once
with git archive into an immutable host directory named by library and
commit. Publish a completed directory before exposing it to any consumer.
Docker mounts the selected directories individually, read-only, below
ALMASI_PATH. Docker's own container configuration records the selected
paths; there is no separate Project registry or runtime version manager.

Acceptance:
- Two independent containers start concurrently against the same exported
  revision. Both import successfully and use the exact same host source
  paths. Native Docker inspection confirms read-only mounts. Attempted
  source writes fail. No Git metadata or container checkout update.
- Host performs ordinary fast-forward updates and exports the new
  revision while both old containers remain alive. A repeat preparation
  reuses the same paths; an unchanged Core revision retains its path.
- Two further containers start concurrently against the new revisions.
  They see the new entry and native lazy component, and install the
  newly declared wheel in their independent virtual environments.
- The old containers first resolve the native lazy component after the
  new revision is running. Both still observe the old entry, old lazy
  component and old installed wheel. The original exported files survive.
- No mocks of Git, Docker, pip or native Core component loading.
  Host exports are serialized in the experiment. No production changes.

Scope: this verifies the version binding mechanism, not full Project
startup, arbitrary library discovery, compatibility of upstream revisions,
production authorization, multi-writer publication or snapshot reclamation.
The fixture library set is explicit. An already-created container retains
its configured mounts; selecting new revisions requires recreating it.
