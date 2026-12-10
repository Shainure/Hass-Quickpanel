"""Minimal Home Assistant REST client (stdlib only)."""

import ipaddress
import json
import urllib.error
import urllib.request
from urllib.parse import urlparse


TIMEOUT_SECONDS = 10


# Category (entity domain) -> label shown in Settings.
CATEGORIES = {
    "light": "Lights",
    "switch": "Switches",
    "input_boolean": "Input booleans",
    "fan": "Fans",
    "climate": "Climate",
    "script": "Scripts",
    "scene": "Scenes",
    "automation": "Automations",
    "button": "Buttons",
    "input_button": "Input buttons",
}


# Category -> {action key: (service domain, service, label)}.
# The first action of a category is the default for new bindings.
ON_OFF_ACTIONS = {
    "toggle": ("homeassistant", "toggle", "Toggle"),
    "turn_on": ("homeassistant", "turn_on", "Turn on"),
    "turn_off": ("homeassistant", "turn_off", "Turn off"),
}

ACTIONS = {
    "light": ON_OFF_ACTIONS,
    "switch": ON_OFF_ACTIONS,
    "input_boolean": ON_OFF_ACTIONS,
    "fan": ON_OFF_ACTIONS,
    "climate": ON_OFF_ACTIONS,
    "script": {
        "run": ("script", "turn_on", "Run"),
    },
    "scene": {
        "activate": ("scene", "turn_on", "Activate"),
    },
    "automation": {
        "trigger": ("automation", "trigger", "Trigger"),
        "toggle": ("automation", "toggle", "Toggle"),
        "turn_on": ("automation", "turn_on", "Turn on"),
        "turn_off": ("automation", "turn_off", "Turn off"),
    },
    "button": {
        "press": ("button", "press", "Press"),
    },
    "input_button": {
        "press": ("input_button", "press", "Press"),
    },
}


# Pseudo-domain for the "show or hide the panel" shortcut.
PANEL_DOMAIN = "panel"

# position name -> (vertical, horizontal)
POSITION_CODES = {
    "top-left": ("top", "left"),
    "top-center": ("top", "center"),
    "top-right": ("top", "right"),
    "middle-left": ("middle", "left"),
    "center": ("middle", "center"),
    "middle-right": ("middle", "right"),
    "bottom-left": ("bottom", "left"),
    "bottom-center": ("bottom", "center"),
    "bottom-right": ("bottom", "right"),
}

POSITION_LABELS = {
    "top-left": "top left",
    "top-center": "top centre",
    "top-right": "top right",
    "middle-left": "middle left",
    "center": "centre",
    "middle-right": "middle right",
    "bottom-left": "bottom left",
    "bottom-center": "bottom centre",
    "bottom-right": "bottom right",
}


class HAError(Exception):
    pass


PLAIN_HTTP_WARNING = (
    "This address uses http://, so your access token travels unencrypted "
    "and anyone on the network path can read it. Use https:// if you can."
)


ADDRESS_ERROR = "Enter a full address starting with http:// or https://"


def is_web_address(url):
    """True for an http:// or https:// address with a host.

    Any other scheme (file:, ftp:, javascript: ...) is refused everywhere the
    address is used: the token is only ever sent over HTTP(S), and the panel
    only ever loads a web page.
    """

    parsed = urlparse(url or "")

    return parsed.scheme in ("http", "https") and bool(parsed.hostname)


def plain_http_risk(url):
    """True for an http:// address that is not clearly on a private network.

    Private and loopback addresses, single-label names (for example
    "homeassistant") and the usual local suffixes count as private. A
    public address over http sends the token across the internet.
    """

    parsed = urlparse(url)

    if parsed.scheme != "http" or not parsed.hostname:
        return False

    host = parsed.hostname.lower()

    try:

        address = ipaddress.ip_address(host)

        return not (
            address.is_private or address.is_loopback or address.is_link_local
        )

    except ValueError:
        pass

    if "." not in host:
        return False

    return not host.endswith(
        (".local", ".lan", ".home", ".home.arpa", ".internal")
    )


class _RefuseRedirects(urllib.request.HTTPRedirectHandler):
    """Stop a redirect instead of re-sending the token to the new address."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):

        target = urlparse(newurl)

        raise HAError(
            f"Home Assistant redirected the request to "
            f"{target.scheme}://{target.netloc}. It was not followed, because "
            "your access token would be sent there. Use the final address in "
            "Settings, or allow redirects there if you trust it."
        )


_STRICT_OPENER = urllib.request.build_opener(_RefuseRedirects)


def _open(request, follow_redirects):
    """Open a request that carries the token.

    Redirects are refused unless follow_redirects is set: urllib would
    otherwise send the Authorization header to wherever the answer points.
    """

    if follow_redirects:
        return urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS)

    return _STRICT_OPENER.open(request, timeout=TIMEOUT_SECONDS)


def _request(base_url, token, method, path, body=None, follow_redirects=False):

    if not is_web_address(base_url):
        raise HAError(ADDRESS_ERROR)

    data = None

    if body is not None:
        data = json.dumps(body).encode()

    request = urllib.request.Request(
        base_url.rstrip("/") + path,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )

    try:

        with _open(request, follow_redirects) as response:

            body = response.read()

        try:
            return json.loads(body or b"null")
        except ValueError as exc:
            # For example a login page from a proxy, sent with status 200.
            raise HAError(
                "Home Assistant sent an answer that is not JSON"
            ) from exc

    except urllib.error.HTTPError as exc:

        raise HAError(
            f"HTTP {exc.code} from {path}"
        ) from exc

    except urllib.error.URLError as exc:

        if isinstance(exc.reason, TimeoutError):
            raise HAError(_no_answer_text()) from exc

        raise HAError(
            f"cannot reach Home Assistant: {exc.reason}"
        ) from exc

    # A read that stalls after the connection is made is not wrapped in
    # URLError, so it arrives here. Without this it would escape the
    # worker thread and nothing would be reported.
    except TimeoutError as exc:

        raise HAError(_no_answer_text()) from exc

    except OSError as exc:

        raise HAError(f"connection failed: {exc}") from exc


def _no_answer_text():

    return (
        f"Home Assistant did not answer within {TIMEOUT_SECONDS} seconds"
    )


def domain_of(entity_id):

    return entity_id.split(".", 1)[0]


def action_label(domain, action):

    if domain == PANEL_DOMAIN:

        position = action.split(":", 1)[-1]

        return f"Show or hide at {POSITION_LABELS[position]}"

    return ACTIONS[domain][action][2]


def default_action(domain):

    return next(iter(ACTIONS[domain]))


def list_entities(base_url, token, follow_redirects=False):
    """Return [{"entity_id", "name", "domain"}] for supported entities."""

    states = _request(
        base_url,
        token,
        "GET",
        "/api/states",
        follow_redirects=follow_redirects,
    )

    entities = []

    for state in states:

        entity_id = state.get("entity_id", "")
        domain = domain_of(entity_id)

        if domain not in CATEGORIES:
            continue

        entities.append({
            "entity_id": entity_id,
            "name": (
                state.get("attributes", {}).get("friendly_name")
                or entity_id
            ),
            "domain": domain,
        })

    return sorted(entities, key=lambda item: item["name"].lower())


def call_action(base_url, token, entity_id, action, follow_redirects=False):
    """Run one action on one entity."""

    domain = domain_of(entity_id)

    if action not in ACTIONS.get(domain, {}):

        raise HAError(
            f"{action} is not available for {domain}"
        )

    service_domain, service, _label = ACTIONS[domain][action]

    _request(
        base_url,
        token,
        "POST",
        f"/api/services/{service_domain}/{service}",
        {"entity_id": entity_id},
        follow_redirects=follow_redirects,
    )


def check_connection(base_url, token, follow_redirects=False):
    """Check the URL, then the token. Returns (ok, message).

    Step 1 sends no token: any HTTP answer means the server is reachable
    (redirects are followed there, since nothing secret is sent).
    Step 2 sends the token to /api/, which answers 200 when it is valid.
    """

    if not is_web_address(base_url):

        return False, "The URL must start with http:// or https://"

    url = base_url.rstrip("/") + "/api/"

    try:

        urllib.request.urlopen(
            urllib.request.Request(url),
            timeout=TIMEOUT_SECONDS,
        ).close()

    except urllib.error.HTTPError:

        # Any HTTP status (401 included) means the server answered.
        pass

    except (urllib.error.URLError, OSError, ValueError) as exc:

        reason = getattr(exc, "reason", exc)

        return False, f"Cannot reach the URL: {reason}"

    request = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {token}"},
    )

    try:

        with _open(request, follow_redirects) as response:

            body = json.loads(response.read() or b"{}")

    except HAError as exc:

        return False, str(exc)

    except urllib.error.HTTPError as exc:

        if exc.code in (401, 403):

            return False, "The server is reachable, but the token was rejected."

        return False, f"Unexpected answer from the server: HTTP {exc.code}"

    except (urllib.error.URLError, OSError, ValueError) as exc:

        return False, f"Token check failed: {exc}"

    message = body.get("message", "API running.")

    if plain_http_risk(base_url):
        message += " Warning: " + PLAIN_HTTP_WARNING

    return True, f"Connected: {message}"
