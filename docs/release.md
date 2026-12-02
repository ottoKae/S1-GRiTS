# S1-GRiTS Release Process

This document is the maintainer contract for publishing the Python package,
GitHub Release and bundled existing Chinese Web interface. A release is immutable: never
reuse an existing PyPI version or move a published tag.

The [changelog](../CHANGELOG.md) records released changes. See the
[entry/support matrix](entry_points.md) for supported interfaces and the
[migration guide](migration_v4.md) for V3-to-V4 compatibility.

## 1. What is released

One tag publishes two artifacts:

- `s1grits-X.Y.Z-py3-none-any.whl`
- `s1grits-X.Y.Z.tar.gz`

The wheel is pure Python but depends on binary geospatial wheels. Supported
Python is currently `>=3.12,<3.13`. The wheel includes the three spatial
GeoParquet dictionaries and the retained Chinese frontend under
`s1grits/webapp/static/`.

The source distribution also includes the generated Cube/analysis skills and
their version/hash manifest under `agents/skills/`, plus the existing handoff
reference. They are not installed by the wheel. Regenerate from the sole editable
source when skills or the package version change; see the [skill export guide](../agents/skills/README.md).

Public guides and reference dictionaries are included; manuscripts, research
datasets, internal plans and local operational records are excluded. Optional
temporal backends are installed separately; see [backend availability](local_backends.md).

## 2. Version and tag contract

If a tag-triggered workflow fails before publication, keep the remote tag unchanged.
After fixing the workflow on main, dispatch **Build Wheels** from main with
`release_tag` set to that existing tag and `publish: true`. Validation, tests and
builds check out the requested tag; the resulting release uses that tag too.
Check GitHub and PyPI first: never replay publication over an existing package version.

The following values must agree exactly:

- `[project].version` in `pyproject.toml`;
- `__version__` in `src/s1grits/__version__.py`;
- `version` in `CITATION.cff`;
- the Git tag, with a leading `v`.

Stable tags use `vX.Y.Z`; release candidates use `vX.Y.Z-rcN`, which maps to
the PEP 440 package version `X.Y.ZrcN`. Choose a new version for each release.

## 3. Prepare the release commit

Work on a feature branch, then:

1. Finish and review `CHANGELOG.md` under `Unreleased`.
2. Set the next version in both version files and CITATION.cff;
   update the citation date for the actual release.
   Keep `date-released` absent while the candidate is unpublished.
3. Run the offline source gate.
4. Run lint, tests and a local package build.
5. Merge the reviewed commit to `main` and push `main` before tagging.

Replace `X.Y.Z` with the new package version. The candidate check validates the
intended tag without creating it. Run these Windows/PowerShell checks before publication:

```powershell
$releaseVersion = "X.Y.Z"
$releaseTag = "v$releaseVersion"
python tools/release_check.py --candidate-tag $releaseTag
python -m ruff check src tests tools benchmarks
python -m mypy
python -m pytest tests -q --tb=short --basetemp ".test-tmp/release-$releaseVersion" -p no:cacheprovider
python -m build
python -m twine check --strict dist/*
```

Use a fresh dedicated test directory for each run; pytest may clear its basetemp.
Verify wheel/sdist contents exclude manuscripts and research data, then install
the wheel in an isolated environment and run the small-output tutorial and Web
checks there. Source imports must not mask missing packaged resources.

The candidate gate is network-free. It verifies version parity, tag syntax,
required GeoParquet and retained web assets, absence of a
tracked legacy frontend, package-data rules and wheel-first quick-start docs.
It also rejects tracked email addresses, user-home paths, high-confidence
private keys and common GitHub/AWS token formats.

### Commit identity and private operational files

Before making the release commit, enable **Keep my email addresses private**
in GitHub and copy the exact no-reply address that GitHub provides. Configure
it for this repository only:

```powershell
git config user.email "<your GitHub-provided no-reply address>"
git config --get user.email
```

Do not guess the numeric prefix of the no-reply address. The strict release
gate requires the release commit author to use a `users.noreply.github.com`
address. One-off production configs, recovery scripts, workstation paths,
remote hosts and account names must remain outside tracked source. The
repository `.gitignore` excludes local operational files and internal work
directories; review `git status` before every commit.

The source gate does not rewrite old commits. If an ordinary contact email or
local path already exists in published history, remove it from current source
and fix forward. Rewrite shared history only after a separate impact review;
if a real credential was exposed, revoke or rotate it immediately regardless
of whether history is later rewritten.

## 4. Create and publish the tag

After the release commit is present on `origin/main`, use the same version and tag:

```powershell
git switch main
git pull --ff-only origin main
git tag -a $releaseTag -m "S1-GRiTS $releaseVersion"
python tools/release_check.py --release-tag $releaseTag
git push origin $releaseTag
```

The strict gate additionally requires a completely clean worktree, an
annotated tag pointing to `HEAD`, a commit reachable from `origin/main`, and a
GitHub no-reply author email on the release commit.
Pushing the tag triggers `.github/workflows/build_wheels.yml`, which runs the
network-free test suite on Linux, macOS and Windows, builds the universal wheel
and sdist, checks them with Twine, creates the GitHub Release and publishes to
PyPI using Trusted Publishing.

Do not run `twine upload` manually for a normal release.

## 5. Post-publication verification

Use a new Python 3.12 environment so an editable checkout cannot mask a broken
wheel:

```powershell
python -m venv .venv-release-smoke
.\.venv-release-smoke\Scripts\python -m pip install --upgrade pip
.\.venv-release-smoke\Scripts\python -m pip install "s1grits[web]==$releaseVersion"
.\.venv-release-smoke\Scripts\s1grits --version
New-Item -ItemType Directory -Path .test-tmp/release-smoke -Force
.\.venv-release-smoke\Scripts\s1grits init .test-tmp/release-smoke/config.yaml
.\.venv-release-smoke\Scripts\s1grits doctor --config .test-tmp/release-smoke/config.yaml
.\.venv-release-smoke\Scripts\s1grits serve .test-tmp/release-smoke/output --port 5556
```

Confirm that `http://127.0.0.1:5556/` opens the bundled Web interface and its
documented production/catalog routes work. Use the matching repository's
[CLI/Python tutorial](examples.md) and demo helper with the isolated installed
package. Confirm both artifacts appear on GitHub Releases and PyPI.

If a published build is defective, stop recommending it, yank that exact PyPI
version when appropriate, fix forward with a new patch version, and retain the
old immutable tag for auditability.
