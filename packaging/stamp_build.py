"""Stamp a copy of the app with its build identifier, for example a3f9c2e.b12.

The identifier has two parts:
  a3f9c2e  a short hash of the shipped files (src/ and assets/). It changes
           when the code changes, whether or not anything is committed.
  b12      a build counter, kept in a file on the build machine. It goes up
           with every build, so two builds of the same code still differ.

Usage: stamp_build.py <root> <counter-file>
<root> is a folder that holds src/ and assets/ (a staging copy, not the
working tree). The identifier is written to <root>/src/build_info.py.

build.ps1 computes the same hash in PowerShell. Keep the two in step.
"""

import hashlib
import pathlib
import sys

FOLDERS = ("src", "assets")

# The file this script writes. It is never part of the hash.
STAMP_FILE = "build_info.py"

# Made by build.ps1 from the logo, not kept in the repo. Left out of the hash
# so the Windows build and the source archive give the same identifier.
GENERATED = {"hass-quickpanel.ico"}


def shipped_files(root):
    """(relative path with forward slashes, path) for every shipped file, sorted."""

    root = pathlib.Path(root)
    found = []

    for folder in FOLDERS:
        for path in (root / folder).rglob("*"):
            if not path.is_file() or "__pycache__" in path.parts or path.name in {STAMP_FILE, *GENERATED}:
                continue
            found.append((path.relative_to(root).as_posix(), path))

    return sorted(found)


def content_hash(root):
    """Seven hex digits from the names and contents of the shipped files."""

    lines = []

    for relative, path in shipped_files(root):
        lines.append(f"{relative} {hashlib.sha256(path.read_bytes()).hexdigest()}\n")

    return hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()[:7]


def next_counter(counter_file):
    """Add one to the counter in the file (creating it at 1) and return the new value."""

    path = pathlib.Path(counter_file)
    path.parent.mkdir(parents=True, exist_ok=True)

    value = int(path.read_text().strip() or 0) if path.exists() else 0
    value += 1

    path.write_text(f"{value}\n")

    return value


def stamp(root, counter_file):
    """Write the build identifier into root/src/build_info.py and return it."""

    build = f"{content_hash(root)}.b{next_counter(counter_file)}"

    target = pathlib.Path(root) / "src" / STAMP_FILE
    target.write_text(f'BUILD = "{build}"\n', encoding="utf-8")

    return build


if __name__ == "__main__":
    print(stamp(sys.argv[1], sys.argv[2]))
