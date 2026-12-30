# Releasing Scrimmage (for the maintainer)

A release is a version tag. Pushing the tag builds the Windows installer, tests it and attaches it to the release.
Students then download `ScrimmageSetup-<version>.exe` from the
[Releases page](https://github.com/Altainia/scrimmage/releases) ([the install guide](../getting-started/install.md)).

## Cut a release

1. **Bump the version** in both places, to the same number:
   - `version` in `pyproject.toml`
   - `__version__` in `scrimmage/__init__.py` (what `scrimmage --version` prints)

   A pre-release such as `0.2.0rc1` works too: the installer is `ScrimmageSetup-0.2.0rc1.exe`, and its Windows file
   version (which takes only numbers) is `0.2.0`.
2. **If `lockstep/` changed, bump its version** in `lockstep/pyproject.toml`, and the lockstep versions in
   `scrimmage/session.py` (`LOCKSTEP_VERSION`, and `REV_HELPER_VERSION` or `REV_BUS_HELPER_VERSION` for
   the REV helper) when Scrimmage now needs the newer one. The installer builds the lockstep wheel from whatever `lockstep/` holds at the tag.
3. **Update the pinned packages only on purpose.** `tools/installer/constraints.txt` pins every package the installer
   carries (the steps to regenerate it are in its header), and `tools/installer/wheels.sha256` pins each of those
   wheels by its SHA-256: the build stops if a downloaded wheel doesn't match. After changing `constraints.txt`, run
   `python tools/installer/build.py --update-hashes` on Windows with Python 3.13; it rewrites `wheels.sha256` from
   the digests PyPI publishes. `tools/installer/python.txt` pins the private Python (a 3.13 NuGet package and its
   SHA-256). Tests check that every package the installer needs is pinned, and that `wheels.sha256` has exactly one
   wheel per pin. Change them in their own commit, so a release doesn't pick up new versions by accident.
4. **Commit, and let the tests pass.**
5. **Tag and push the tag.** The tag is `v` and the version, exactly: for version `0.2.0`, tag `v0.2.0`.

   ```bash
   git tag v0.2.0
   git push origin v0.2.0
   ```

   The workflow fails if the tag is not `v` plus the version in `pyproject.toml`. If that happens, delete the tag
   (`git push origin :refs/tags/v0.2.0`, `git tag -d v0.2.0`), fix the version and tag again.
6. **Watch the run.** Open the **Windows installer** workflow under the repository's **Actions** tab. It takes a
   while (it downloads every wheel). It installs Inno Setup 7.1.1 (the runner has an older one), stages the
   Python, wheels and app, compiles `tools/installer/scrimmage.iss`, then smoke-tests the installer on the runner:
   a silent install into a folder with a space and an accented letter in its name, `scrimmage bench run` on an
   example, `import scrimmage_lockstep`, `examples`, `scenarios` and `configs` in `Documents\Scrimmage`, the desktop
   shortcut, the Scrimmage shortcut runs the
   private Python; then a silent update with **Robot code** unticked (the Java-build shortcut and `scrimmage_lockstep`
   go, a file in `Documents\Scrimmage\examples` stays, `scrimmage bench run` still works); then a silent uninstall
   that leaves `Documents\Scrimmage`. When all of that passes it attaches `ScrimmageSetup-<version>.exe` to the release.
7. **Check the release.** On the Releases page, the release for the tag has `ScrimmageSetup-<version>.exe` among its
   assets. Then do the [hand checks](#hand-checks-for-each-release) below.

To build without releasing, start the workflow by hand (**Run workflow**, `workflow_dispatch`). It does everything
above except the release: the installer is only an artifact of that run, on its page, for you to download and test.

A silent update (`ScrimmageSetup-<version>.exe /VERYSILENT`) keeps the choices of the install before it, the desktop
shortcut included (the workflow's smoke test checks this); give `/TASKS=...` only to change them.

## Hand checks for each release

The workflow can't do these. Do them for each release on a Windows computer that has Inventor 2025 or newer, with a student-style
account (no administrator):

- **Download** the exe from the Releases page.
- **SmartScreen:** "Windows protected your PC" appears. **More info > Run anyway** gets past it.
- **Install without an administrator password**, with **Robot code** and **Inventor add-in** ticked.
- **The Scrimmage shortcut:** Start menu > **Scrimmage** opens a window that says "Scrimmage is running. Keep this
  window open while you use it; close it to stop Scrimmage." and a browser tab. **Open ▾ > Browse…** starts
  in `Documents\Scrimmage`.
- **Scrimmage terminal:** `scrimmage bench run examples/bench/pinch_car.toml` works there.
- **The Inventor box:** the installer offers it, and it is ticked. After restarting Inventor, **Send to Scrimmage** is on the
  **Assemble** tab and opens the Part tab.
- **Update** with a newer build while Scrimmage is open: the installer asks to close it. Afterwards Scrimmage starts,
  the Inventor add-in is still there and your settings and `Documents\Scrimmage` are unchanged.
- **Uninstall** from Windows **Settings > Apps**: the program folder and shortcuts go, `Documents\Scrimmage` stays,
  and the Inventor add-in is gone.
- **Uninstall while Scrimmage is open:** start Scrimmage from its shortcut, then uninstall from **Settings > Apps**.
  Note whether the uninstaller closes Scrimmage, asks you to, or finishes and leaves files behind in
  `%LOCALAPPDATA%\Programs\Scrimmage` (then close Scrimmage and check whether the folder goes, or delete it).
