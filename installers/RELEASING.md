# Maintainer Guide: Building and Publishing a Release

This guide explains how to generate all distribution artifacts for a Dycov GitHub release
and what to upload once they are ready.

---

## Repository Structure

The installer-related files are organized as follows:

```
installers/
├── prepare_release.sh        # Release build script (run from the repo root)
├── linux_install.sh          # Linux native installer (end-user artifact)
├── README.md                 # Directory overview (points to the user docs)
├── RELEASING.md              # This file
├── docker/
│   ├── Dockerfile            # Image definition
│   ├── build.sh              # Builds the Docker image
│   ├── export_image.sh       # Exports the image as a flat tarball (WSL-compatible)
│   ├── import_image.sh       # End-user artifact: imports the image on Linux/Docker
│   ├── run_dycov_docker.sh   # End-user artifact: launches the container on Linux
│   └── start_dycov.sh        # Entrypoint script embedded in the image
└── wsl/
    ├── import_wsl.bat        # End-user artifact: double-click installer for Windows WSL
    ├── import_wsl.ps1        # Installation logic called by import_wsl.bat
    └── run_dycov_wsl.ps1     # End-user artifact: launcher called by the desktop shortcut
```

---

## The Release Strategy

The distribution is built around a single artifact: `dycov_rawimage.tar.gz`.

This file is generated via `docker export` (not `docker save`), which produces a flat
filesystem tarball compatible with both `wsl --import` (Windows Standalone) and
`docker import` (Linux/Windows Docker). The downside is that Docker metadata
(ENV, ENTRYPOINT) is stripped — `import_image.sh` restores it for Docker users,
while `run_dycov_wsl.ps1` calls the entrypoint explicitly for WSL users.

The package version is derived from the Git tag by `setuptools_scm`; there is no version
number to edit by hand anywhere in the repository. This is why the release script requires
the tag to exist **before** it runs: it builds from the tagged commit and forces the same
version into the artifacts (`SETUPTOOLS_SCM_PRETEND_VERSION_FOR_dycov`) so that installs
performed without the Git history still report the right version.

---

## Generating a Release

### 1. Regenerate the example curves

The reference and producer curves under `examples/Model` are regenerated once per release, and
this is where it belongs: any fix that moves a verdict invalidates the curves shipped with the
previous release, so they are regenerated after the last fix that goes into the release and
before the tag.

```bash
./tools/scripts/regenerate_curves.sh
```

That single command covers every curve the examples ship: it runs each Model example in a home
directory of its own, so that no local configuration filters what is verified, runs in
performance mode the three models whose curves the Performance examples ship, anonymizes the
results and writes whole every `ReferenceCurves` directory and `examples/Model/ProducerCurves`
and `examples/Performance/ProducerCurves`, curves and dictionaries alike. It needs the
virtualenv active and a Dynawo launcher (`-l` selects another one), that of the build the
release ships (see step 4), and it runs every test of every example, so it is the longest step
of a release. See [../tools/scripts/README.md](../tools/scripts/README.md) for its options.

Read its guard before trusting the outcome: the command compares the tests the run executed
against those the PCS of the examples declare, and stops without touching the repository when
they differ, because half a regeneration is worse than none.

Nothing it writes is committed: the curve directories are ignored whole, and they ship as the
`dycov_examples.zip` asset the build script packs from this working tree. What a regeneration can
leave to commit lies elsewhere: the end-to-end tests of `tests_integration/` assert the verdicts
of several examples run against their curves, so a verdict the new curves move is updated there,
and the build script refuses to run with a dirty working tree, so commit that before tagging.

### 2. Close the changelog entry

Rename `## Unreleased` in [../CHANGELOG.md](../CHANGELOG.md) to the version being released with
its date, leave a fresh empty `## Unreleased` above it, and commit. The build runs from the
tagged commit, so this has to be done before the tag exists: otherwise the artifacts ship a
changelog that does not name its own version.

### 3. Create and push the tag

```bash
git tag v0.9.3
git push origin v0.9.3
```

The build script refuses to run unless HEAD is exactly on the tag and the working tree is
clean.

### 4. Run the build script from the repository root

```bash
./installers/prepare_release.sh VERSION DYNAWO_DIR [--dry-run]
```

**Example:**
```bash
./installers/prepare_release.sh v0.9.3 /path/to/dynawo
```

`DYNAWO_DIR` is the directory of `dynawo.sh` of the Dynawo build DyCoV is developed and tested
with, which the release ships twice: zipped for the Linux installation and inside the Docker
image. It is the 2.0.0 nightly of Dynawo's master at `be2ceb7` (17 December 2026), which has the
powers and the voltage at Node2 of the IEC models the tool reads (dynawo/dynawo#4282, of 26
October 2026) and the plant controller REPC-A the examples are written for (dynawo/dynawo#3708, of
17 December 2026); `dynawo.sh version` prints `2.0.0 (rev:master-be2ceb7)` for it. Dynawo rebuilds
its nightly from master and replaces the previous one, so keep the zip of that build until the
release publishes it. Before building anything, the script checks that `DYNAWO_DIR` is that build,
whose version it holds in `DYNAWO_BUILD` (change both when DyCoV moves to another build), and
every Dynawo name the tool uses against its models, as the tests of
`tests/dycov/curves/dynawo/dictionary` do: Dynawo drops a curve or a parameter its models do not
have without failing, so a build that lacks one would ship and lose those curves silently.

`--dry-run` skips the Git checks (tag, HEAD, clean tree) and the comparison of the package
version with the tag, and is only meant for testing the script itself; everything else —
including the Docker build — still runs.

**Requirements on the build machine:** `docker`, `zip`, `uv` (used to create the
throw-away virtualenv for the manuals), the development virtualenv `dycov_venv` (whose `pytest`
checks the Dynawo build), plus a LaTeX toolchain for `make latexpdf`,
`dvisvgm` included: the manual draws its mathematics into the pages at build time so
that it reads the same without a network. The manual is set in the TeX Gyre fonts of
`tex-gyre`.

**What the script does, step by step:**

| Step | Action |
| :--- | :--- |
| 0 | Verifies the Git state (tag exists, HEAD on the tag, clean tree), that the examples hold their curves and nothing else that Git ignores, that every expected installer file is present, and that `DYNAWO_DIR` is the build DyCoV is tested with and its models have every Dynawo name the tool uses. |
| 1 | Zips `DYNAWO_DIR` into `Dynawo_omc_v2.0.0.zip` and places it in the output directory. |
| 1b | Zips the examples into `dycov_examples.zip`: the tracked tree from Git, so no local artifact reaches the asset, and the curves from the working tree, which Git does not carry. |
| 2 | Copies `linux_install.sh` to the output directory, pinning `TARGET_RELEASE` to the tag, so that it installs the sources and the assets of this release and not those of the latest one, and setting `DYNAWO_SHA256SUM` and `EXAMPLES_SHA256SUM` to the checksums of the zips from Steps 1 and 1b. |
| 3 | Builds the user manual (`docs/manual`) in a temporary `uv` virtualenv: HTML and PDF. |
| 4 | Builds the Docker image (`dycov:latest` and `dycov:VERSION`) via `docker/build.sh`. |
| 5 | Exports the image to `dycov_rawimage.tar.gz` via `docker/export_image.sh`. |
| 6 | Collects all end-user artifacts into the output directory. |
| 7 | Removes the Docker images `dycov:latest` and `dycov:VERSION` from the local registry. |

**Output directory:** `./release_VERSION/`

**Manuals:** they are *not* release artifacts and are *not* copied into the output directory.
They are built because the image needs them, and they are left under
`docs/manual/build/` (`html/` and `latex/dycov.pdf`), where the Docker build picks them up.
End users get them either inside the image (`~/manual/`) or compiled by `linux_install.sh`
(`<install_dir>/manual/`), so there is nothing to upload.

---

## Release Artifacts

After running `prepare_release.sh`, the output directory contains all files to upload
to the GitHub release:

| File | Used by |
| :--- | :--- |
| `dycov_rawimage.tar.gz` | Methods 1, 2, 4 (WSL and Docker) |
| `import_wsl.bat` | Method 1 (Windows WSL) |
| `import_wsl.ps1` | Method 1 (Windows WSL) |
| `run_dycov_wsl.ps1` | Method 1 (Windows WSL) |
| `import_image.sh` | Method 4 (Linux Docker) |
| `run_dycov_docker.sh` | Method 4 (Linux Docker) |
| `linux_install.sh` | Method 3 (Linux Native) |
| `Dynawo_omc_v2.0.0.zip` | Method 3 (Linux Native, downloaded automatically by `linux_install.sh`) |
| `dycov_examples.zip` | Method 3 (Linux Native, downloaded automatically by `linux_install.sh`); also what a developer fetches with `tools/scripts/fetch_example_curves.sh` |

---

## Post-Release Checklist

1. **Create the GitHub release** from the tag and upload all nine files from `release_VERSION/`.
2. Verify that `linux_install.sh` can download `Dynawo_omc_v2.0.0.zip` and `dycov_examples.zip`
   from the new release URL before announcing the release publicly. Without the second one the
   installation stops: the examples have no other source.
3. Note that `import_image.sh` and `run_dycov_docker.sh` lose their exec bit when downloaded
   from GitHub; end users must run `chmod +x` first, as documented in
   `docs/installation/using_the_provided_image.md` (section 3.2). `linux_install.sh` does not
   need it: the installation docs pipe it straight into `bash`.

---

## Why DyCoV is not on PyPI

Publishing to PyPI is deliberately out of scope for now: the package alone is
not usable without Dynawo and a LaTeX toolchain, so the supported distribution
channels are the prebuilt image and the Linux native installer, both attached
to each GitHub release.
