"""The app's version and build. Read by the release scripts and the packaging files.

__version__ is the release number, changed by hand for a release. BUILD is
written into each build by packaging/stamp_build.py. A source checkout has no
build_info.py, so it shows "dev".
"""

__version__ = "1.1.0"

try:
    from build_info import BUILD
except ImportError:
    BUILD = "dev"


def label():
    """For example "v1.1.0 (a3f9c2e.b12)"."""

    return f"v{__version__} ({BUILD})"
