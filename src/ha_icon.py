"""Home Assistant favicon, fetched from the user's own instance.

The file is cached under the cache folder, outside the repo, so
the Home Assistant logo itself is never committed.
"""

import hashlib
import os
import urllib.error
import urllib.request
from pathlib import Path

import ha_client


ICON_PATH = "/static/icons/favicon-192x192.png"

from backends import paths

CACHE_DIR = paths.CACHE_DIR

TIMEOUT_SECONDS = 5

MAX_BYTES = 512 * 1024


def cache_path(url):

    digest = hashlib.sha256(
        url.rstrip("/").encode()
    ).hexdigest()[:16]

    return CACHE_DIR / f"ha-icon-{digest}.png"


def get(url):
    """Return a cached icon path for this instance, fetching it once.

    Returns None when there is no URL or the icon cannot be fetched.
    """

    if not ha_client.is_web_address(url):
        return None

    path = cache_path(url)

    if path.exists():
        return path

    request = urllib.request.Request(
        url.rstrip("/") + ICON_PATH,
    )

    try:

        with urllib.request.urlopen(
            request,
            timeout=TIMEOUT_SECONDS,
        ) as response:

            if response.headers.get_content_type() != "image/png":
                return None

            data = response.read(MAX_BYTES)

    except (urllib.error.URLError, OSError, ValueError):

        return None

    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    path.write_bytes(data)

    return path
