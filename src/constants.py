"""Layout and application constants shared by the tray and panel processes."""

# Empty means the primary screen.
TARGET_SCREEN = ""

# Distance from the top edge of the screen to the panel and tray menu.
# The top bar is floating, so this must clear it. Tune for your bar.
PANEL_TOP_OFFSET = 56

# Gap from the screen edge for panel positions that are not under the bar.
EDGE_MARGIN = 20

# Width of the edge strips that start a resize.
RESIZE_BORDER = 24

MENU_WIDTH = 240

DEFAULT_WIDTH = 900
DEFAULT_HEIGHT = 650

MIN_WIDTH = 400
MIN_HEIGHT = 300

# Shown to the user (menus, windows, installer).
APP_NAME = "HASS Quickpanel"

# Name of the WebEngine profile. It only names the profile in Qt; the
# storage folder is set explicitly (see panel.py), so this can stay.
PROFILE_NAME = "HASSCompanion"
