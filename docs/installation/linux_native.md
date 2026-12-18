# Native Linux installation of DyCoV (advanced)

**Scope:** Native installation of DyCoV on Linux systems without using the
prebuilt distribution image.

> ⚠️ **Important**
>
> This installation method is intended for **advanced users only**.
>
> For most users, the **recommended installation method** is to use the
> **prebuilt distribution image**, which provides a fully self‑contained
> execution environment.

---

## 1. Overview

DyCoV can be installed directly on a native Linux system without using the
prebuilt distribution image.

In this mode:
- DyCoV is installed as a **Python application** inside a user‑level virtual
  environment.
- A compatible version of **Dynawo can be downloaded and installed** by the
  DyCoV installer (it asks for confirmation first; see section 4.2).
- The user is responsible for installing all **system‑level prerequisites**
  required by the installation process.  
  Missing or incompatible dependencies will result in installation failures.

This approach offers greater flexibility but requires manual system preparation
and maintenance by the user.

---

## 2. Supported systems

A recent Linux distribution is required.

Recommended distributions:
- Debian 12 or newer
- Ubuntu 22.04 LTS or newer

Other distributions may work but are not explicitly supported.

---

## 3. System requirements

The following system packages are required to run the **DyCoV native installer**
and, later, the tool itself.

The instructions below assume a Debian‑based system (Debian or Ubuntu).

---

### 3.1 System build tools

```bash
sudo apt install curl unzip make
```

`curl` and `unzip` are used by the installer itself, to download and unpack
the components. `make` is used by the installer to build the bundled
manuals, and at runtime to compile the PDF reports.

---

### 3.2 LaTeX packages

DyCoV generates PDF reports and therefore requires LaTeX to be installed on the
system. The installer also compiles the PDF manual, which is set in the TeX Gyre
fonts of `tex-gyre`.

```bash
sudo apt install \
  texlive-base \
  texlive-latex-base \
  texlive-latex-recommended \
  texlive-latex-extra \
  texlive-science \
  texlive-lang-french \
  tex-gyre \
  latexmk \
  dvisvgm
```

---

### 3.3 Python (3.13 or 3.14) and uv

DyCoV runs on **Python 3.13 and Python 3.14**. The installer below provisions
3.13.

Install Git:

```bash
sudo apt install git
```

Install **uv**, which provisions Python 3.13 and manages the virtual environment
and dependencies:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

> **Note**
>
> `pip` and `venv` are not required directly.
> All Python package management is handled by `uv`.

---

## 4. Installation procedure

### 4.1 Choose an installation directory

Choose a base directory to install from:

```bash
mkdir dycov_install
cd dycov_install
```

The installer does not install into this directory itself: it creates a `dycov/`
subdirectory inside it. Here and in the tutorials, `<install_dir>` means that
subdirectory, that is `dycov_install/dycov` if you followed the commands above.

---

### 4.2 Run the native installer

Run the official native Linux installer:

```bash
curl -L https://github.com/dynawo/dyn-grid-compliance-verification/releases/latest/download/linux_install.sh | bash
```

This installer will:

*   download and install a compatible version of Dynawo (after user confirmation),
*   clone the latest stable DyCoV release,
*   download the examples of that release, curves included,
*   create a Python virtual environment using **Python 3.13** via `uv`,
*   install DyCoV and all its Python dependencies inside that environment, at the versions the
    release was tested with.

The installation is performed under:

```text
$PWD/dycov
```

The Dynawo version is pinned: the installer downloads
`Dynawo_omc_v2.0.0.zip` — a Dynawo Nightly distribution validated by the
DyCoV team and published as an asset of the DyCoV release itself — verifies
its checksum, and unpacks it under `$PWD/dycov/dynawo`.

The examples are pinned the same way: they are published as the
`dycov_examples.zip` asset of the release — their curves are not in the
repository, because they are regenerated for each release — and the installer
verifies its checksum and unpacks it under `$PWD/dycov/examples`.

If you skip the Dynawo download, you can use a Dynawo installation of your
own: either make its launcher (`dynawo.sh`) reachable through `PATH`, or
point the tool at it on each run with `-l`/`--launcher`:

```bash
dycov validate -l /path/to/dynawo/dynawo.sh ...
```

It has to be a recent nightly of Dynawo's master, as the one of the release is:
no stable release of Dynawo has yet the variables of the IEC models the tool
reads at Node2, nor the plant controller REPC-A of the WECC models as the tool
writes it. With an older build, every test of an IEC model warns in the log
that Dynawo did not provide those curves, and the checks that need them fail:
the report then shows Non-compliant or Invalid tests that are not. A WECC model
with a plant controller does not run at all: such a build takes `RefFlag` as a
boolean and knows `VFrzPu` as `VFrz`.

---

## 5. Environment activation

After installation, the generated environment **must be activated** before
using DyCoV.

Activate the environment using the wrapper script (from the installation directory):

```bash
source dycov/activate_dycov
```

This step ensures that:

*   the Python 3.13 virtual environment is active,
*   Dynawo binaries installed by the installer are available in the system `PATH`,
*   `dycov` completes its commands, options and paths with `TAB`, in bash.

For another shell, generate the completion script and install it where that
shell looks for its completions:

```bash
dycov --print-completion zsh
```

---

## 6. Sanity check

Verify that DyCoV is correctly installed:

```bash
dycov --version
```

If the version number is displayed, the installation is complete.

---

## 7. Using DyCoV

Once the environment is activated, DyCoV is available through the command:

```bash
dycov
```

You can now follow:

*   the **Quick start** tutorial,
*   and the workflow‑specific tutorials:
    *   Preparing inputs
    *   RMS model validation
    *   Electrical performance verification
    *   Grid‑Forming analysis

---

## 8. Maintenance and updates

In native installation mode:

*   updates require re‑running the installer,
*   all system dependencies (including Python 3.13) remain the user’s responsibility,
*   multiple DyCoV installations may coexist in different directories.

For easier upgrades and a fully controlled runtime environment, the
**prebuilt distribution image** remains the recommended approach.

---

## 9. When to use this method

Native Linux installation may be appropriate if you:

*   work exclusively on Linux,
*   are comfortable managing system packages and Python versions,
*   specifically require Python 3.13 on the host system,
*   need full control over the execution environment,
*   or are performing advanced debugging or development tasks.

Otherwise, prefer the installation using the **prebuilt distribution image**.

## 10. Next steps

Once DyCoV is running:

1.  Follow the [**Quick start**](../tutorials/quick_start.md) tutorial.
2.  Continue with the workflow‑specific tutorials:
    *   [Preparing inputs](../tutorials/preparing_inputs.md)
    *   [RMS model validation](../tutorials/rms_model_validation.md)
    *   [Electrical performance verification](../tutorials/electrical_performance_verification.md)
    *   [Grid‑Forming analysis](../tutorials/grid_forming_analysis.md)