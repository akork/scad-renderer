# Project instructions

- Version source of truth: `VERSION` at the repository root.
- Local build counter: `BUILD` at the repository root.
- Current version: `1.9.0` (`VERSION` 1.9.1, `BUILD` 0).
- After each completed local change, increment `BUILD`; display
  `VERSION-dev.BUILD`. Before a release, bump `VERSION`, reset `BUILD` to 0,
  then tag the release.
- Commit body: 1–5 short lines for meaningful changes; one sentence for
  trivial ones. State the test count and result
  (`Tests: 26 core + 4 scad-drop = 30 passed`); if none ran, say why.
  Do not duplicate the changelog.
- Follow the global `git-versioning` skill (`rc\agents\skills`) for version bumps, commits, tags and pushes.
- Renderer entry point is the Explorer context menu:
  `scad_drop.py --render-file <path>`.
- A background library watcher renders new root SCAD files and prepares previews; it is started by the tray.
- Generated `state/`, browser profiles, renders and `tools/` are ignored by
  Git. Slots default to `%USERPROFILE%\slicer-slots`.
- Tests:

  ```powershell
  cd scad-variants
  python -m unittest discover -s tests
  python -m unittest discover -s ..\scad-drop\tests
  ```

- CI (`.github/workflows/ci.yml`) runs the same tests on Linux and Windows, compiles
  the C# with `packaging\build-csharp.ps1` and parses every `.ps1`. Compiler flags for
  `ScadRecent.exe` / `ScadTray.exe` are edited only in that script; adding a C# file
  means adding it there.

- Release installers are produced only by CI and published through GitHub; do not build
  `build-installer.ps1` locally for a release or for Scoop. Locally use
  `build-release.ps1` and run `SCADRenderer.exe` / the `release\SCADRenderer-<version>-win64`
  folder for testing. Local test builds are not releases and do not require a push.
- The release flow is: push `main` and a `v*` tag, wait for green CI, take the
  `SCADRenderer-installer` artifact, then publish the GitHub Release from that artifact.
  Scoop consumes the GitHub Release; it must not be fed a locally rebuilt installer.
- CI currently builds the installer artifact but does not publish Release assets or update
  the Scoop manifest automatically. Until that automation is added, publication is an
  explicit `gh release create`/`upload` step from the CI artifact; never a local build.

- After a completed local change: increment `BUILD`, update README/version
  metadata and CHANGELOG, run tests, commit as `vX.Y.Z-dev.N: ...`.
- At release before push: choose the next SemVer, set `VERSION`, reset `BUILD`
  to 0, tag the release commit `vX.Y.Z`, and push `main` plus that tag.
- Push in batches, not every version. Propose a push when there are at least
  **5 local versions** ahead of `origin/main` or **14 days** have passed since
  the last pushed version; wait for approval before pushing `main` and tags.
- Before the push, squash unpushed PATCH/minor commits into one release commit,
  tag the squashed commit `vX.Y.Z`, and push that release tag.
