"""
Shared constants and helpers for the building layout editor.

A building override moves one DNA building node to a new position and
heading. Overrides are keyed by:

  * a layout zone: the canonical branch zone that owns the DNA file
    (e.g. 2100 for every zone on Silly Street, 2000 for the playground), and
  * a building key: the DNA node name, e.g. "tb12:toon_landmark_TT_A1_DNARoot".
    When several nodes in one DNA file share a name, the second and later
    ones get "#1", "#2"... appended, in scene graph order.

Landmark buildings exist in the scene graph more than once (a "tb" toon
building and a hidden "sb" placeholder that cog buildings are placed on),
so a key is always stored with a "t" prefix and applies to every node whose
name differs only in that first letter.

Positions and headings are relative to the loader's top level DNA node.
"""

import re

from toontown.hood import ZoneUtil

# Matches DNA building nodes ending in _DNARoot: street blocks "tb12:...", "sb12:...", "cb12:...",
# and playground buildings "sz13:..." (e.g. Toontown Central uses only "sz").
BUILDING_NODE_RE = re.compile(r'^(?:[a-z]b|sz)\d+:.+_DNARoot$')

# Street block prefixes that are twins of the same building and share one key.
BLOCK_TWIN_RE = re.compile(r'^[a-z]b\d+:')

# A building key is a node name plus an optional "#n" duplicate index.
BUILDING_KEY_RE = re.compile(r'^(?:tb|sz)\d+:[A-Za-z0-9_:.\-]+_DNARoot(#\d{1,3})?$')

MAX_KEY_LENGTH = 128

# No street or playground is anywhere near this large; anything outside it is a typo or abuse.
MAX_COORDINATE = 5000.0

# Hard cap on how many overrides a single layout zone may hold.
MAX_OVERRIDES_PER_ZONE = 512

# Default minimum access level for moving buildings. Overridable with the
# "building-editor-access-level" PRC variable on the AI.
DEFAULT_ACCESS_LEVEL = 'ADMIN'

# Name of the persisted layout file inside the AI's server-data-folder.
LAYOUT_FILE_NAME = 'building_layout.json'

# Client event sent whenever an override is set or cleared. Args: layoutZoneId, key.
OVERRIDE_CHANGED_EVENT = 'buildingLayoutOverrideChanged'


def getLayoutZoneId(zoneId):
    """
    Returns the layout zone for any street or playground zone, or None for
    zones the editor does not support (interiors, estates, Cog HQs, dynamic zones).
    """
    if zoneId is None or zoneId <= 0 or ZoneUtil.isDynamicZone(zoneId) or ZoneUtil.tutorialDict:
        return None
    if ZoneUtil.isCogHQZone(zoneId) or ZoneUtil.isInterior(zoneId):
        return None
    canonical = ZoneUtil.getCanonicalZoneId(zoneId)
    if canonical % 1000 == 0:
        return canonical
    if canonical % 1000 >= 100:
        return ZoneUtil.getCanonicalBranchZone(zoneId)
    return None


def canonicalizeNodeName(nodeName):
    """Maps "sb12:..." and "cb12:..." onto the shared "tb12:..." key."""
    if BLOCK_TWIN_RE.match(nodeName) and BUILDING_NODE_RE.match(nodeName):
        return 't' + nodeName[1:]
    return nodeName


def isValidKey(key):
    return isinstance(key, str) and len(key) <= MAX_KEY_LENGTH and BUILDING_KEY_RE.match(key) is not None


def isValidTransform(x, y, z, h):
    for value in (x, y, z):
        if value != value or abs(value) > MAX_COORDINATE:
            return False
    return h == h and abs(h) <= 3600.0


def normalizeHeading(h):
    h = h % 360.0
    if h > 180.0:
        h -= 360.0
    return h
