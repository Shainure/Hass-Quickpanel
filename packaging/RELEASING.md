# Releasing HASS Quickpanel

The version is in `src/version.py`. Every package and installer reads it from there.

Every build also gets a build identifier, shown after the version in Settings and in the tray tooltip, for example `v1.1.0 (a3f9c2e.b12)`. The part before the dot is a hash of the shipped files (`src/` and `assets/`), so it changes with the code whether or not anything is committed. The part after the dot is a counter kept in `build/build-counter.txt`, so two builds of the same code still differ. A source checkout shows `dev`. Only `src/version.py` changes for a release; builds need no edit.

## Steps

1. Update `src/version.py`, the `pkgver` in `packaging/arch/PKGBUILD`, and the README if the features changed.
2. When PySide6 or Python changes: update the pinned versions and hashes in `requirements-windows.txt`, and the checksums of the Python embed zip and `get-pip.py` in both `packaging/windows/build.ps1` and `packaging/windows/setup-runtime.ps1`. Downloads that do not match are refused.
3. Run the tests: `.venv/bin/python -m unittest discover -s tests`, and on Windows `.venv\Scripts\python.exe -m unittest discover -s tests`.
4. Commit, then tag: `git tag -a vX.Y.Z -m "HASS Quickpanel X.Y.Z"` and `git push origin vX.Y.Z`.
5. Linux source archive: `packaging/linux/make-release.sh` (writes `dist/Hass-Quickpanel-X.Y.Z.tar.gz` and its `.sha256`).
6. Arch package: copy `packaging/arch/PKGBUILD` to a clean folder, run `updpkgsums`, then `makepkg -s` (installs nothing; `sudo pacman -U` installs it).
7. Windows installers: on Windows, run `powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1` (needs Inno Setup 6). Output in `dist\`: `HASS-Quickpanel-Setup-X.Y.Z.exe` (everything included) and `HASS-Quickpanel-Online-Setup-X.Y.Z.exe` (downloads Python and PySide6 during setup), each with its `.sha256`.
8. Publish: `gh release create vX.Y.Z dist/* --title "HASS Quickpanel X.Y.Z" --notes-file <notes>` with the checksums in the notes.

## What is checked by hand before publishing

- Windows: a fresh install, then an update over the previous installer with settings and login present (both must survive), then an uninstall with data kept.
- Linux: the package builds, the menu entry starts the app, and shortcuts register.
- Import and export between the two systems (no token in the file).

## Signing

The installers are not code-signed, so Windows SmartScreen warns on first run. This is expected until a signing certificate is in place.
