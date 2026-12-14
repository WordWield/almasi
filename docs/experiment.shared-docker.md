# Shared library checkouts in Docker: frozen protocol

Scope: Loader 42f45c8912ea48e07797378a94b159ad78a4bb11, Core
416ad5ba8072269492a50e0e90af4dba0125867b. No production code changes.
Run actual Docker containers with a shared bind-mounted checkout directory,
separate container Python installations, native Git and pip. Use disposable
local Git origins; no production credentials, checkouts or ontologies.

## Acceptance / observations

1. Cold concurrent first imports: gate two actual Git clone invocations after
   the unchanged Loader has decided the checkout is absent. Release one and
   then the other. Both launches must succeed for the proposed architecture to
   be safe. Record both exit statuses and the native diagnostic; a failed
   second clone is a deterministic counterexample, not a failed experiment.
2. Existing checkout: advance the origin, release two independent container
   imports together, inspect both observed revisions, exit statuses and
   final checkout HEAD/cleanliness. Both must load the new committed revision
   without errors to satisfy this trial. One successful trial does not prove
   general race freedom.
3. Native lazy loading: retain an actual a.extend library in a running
   container, advance the source and a never-resolved native component,
   and import in a new container. Compare the old entry revision and first
   resolution of the native component to the new container. Mixing revisions
   falsifies snapshot consistency. The Core is pinned and pre-provisioned
   without Git metadata; only the test library is updated.
4. Dependencies: use actual pip against two local wheel versions declared in
   the fixture requirements, without network dependency resolution for the
   probe. Verify the old running container's installed version stays old,
   while new containers install the new version. Verify the independent
   container did not inherit the first container's installation.
5. No simulated Docker, Git or pip. The clone gate only delays real Git;
   it does not change the Loader or Git's result. All fixtures and containers
   are isolated and cleaned even on assertion failure.

Report observed results separately from safety requirements. An experiment
that successfully exposes a violated requirement is a successful experiment,
not an acceptance of the proposed deployment architecture. No inference
of full Project readiness, security or dependency compatibility from these
fixture-level observations.
