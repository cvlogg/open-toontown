"""
The "Magic Cat" face badge: a flat, camera-facing logo that covers a toon's head.

How it works
------------
~magicCat (server side) gives a toon the Magic Cat DNA: black cat, plain blue
shirt and shorts, and black gloves. Black gloves (glove color 26) can't be
picked anywhere in the normal game, so they double as the marker for "this
toon wears the badge". Every client that has this code draws the badge on any
toon with those gloves, so other players on your server see it too, and it
survives logging out because the DNA is saved in the database.

The badge uses magic_cat_badge.png next to this file. If that file is
missing, it falls back to a drawing made at runtime: a white disc with a navy
ring, a smiling face with a cap, and "MAGIC CAT" written around the edge.
"""

import math
import os

from panda3d.core import (CardMaker, Filename, NodePath, PNMImage, SamplerState, Texture, TextNode,
                          TransparencyAttrib, Vec3)

# allColorsList index of the game's "black" (0.3, 0.3, 0.35).
BLACK = 26
# ClothesColors index of the game's plain blue (0.285, 0.328, 0.726).
BLUE = 10
# Glove color that marks a toon as wearing the badge.
MARKER_GLOVE_COLOR = BLACK

# Everything ~magicCat changes, as ToonDNA attribute -> value.
MAGIC_CAT_DNA = {
    'head': 'cls',     # cat, long head, short muzzle (hidden under the badge anyway)
    'torso': 'ls',     # long boy torso (shirt + shorts)
    'legs': 'l',       # long legs
    'gender': 'm',
    'armColor': BLACK,
    'legColor': BLACK,
    'headColor': BLACK,
    'gloveColor': MARKER_GLOVE_COLOR,
    'topTex': 0,       # desat_shirt_1: plain shirt
    'topTexColor': BLUE,
    'sleeveTex': 0,    # desat_sleeve_1: plain short sleeves
    'sleeveTexColor': BLUE,
    'botTex': 0,       # desat_shorts_1: plain shorts
    'botTexColor': BLUE,
}

NAVY = (0.11, 0.16, 0.42)
BADGE_NODE_NAME = 'magicCatBadge'
RING_TEXT = 'MAGIC CAT • ' * 5

# Badge size and placement, relative to the head's size. Tweak live from the
# ~in injector with e.g.  from toontown.toon import MagicCatFace as M; M.SCALE = 1.2; M.refreshAll()
SCALE = 1.0
FORWARD = 0.9   # how far in front of the head (toward the camera) the badge floats
LIFT = 0.0      # extra height, in head radii

# The texture covers x in [-1, X_MAX] and y in [-1, 1]; the extra room on the
# right is for the cap's brim, which sticks out past the disc.
X_MAX = 1.4
TEX_H = 256

# Nick's badge image (transparent around the disc). Cropped so the disc fills
# the image height and the brim sticks out on the right; IMAGE_X_MAX is where
# the right edge lands in disc radii. If the file is missing we fall back to
# the drawing below.
IMAGE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'magic_cat_badge.png')
IMAGE_X_MAX = 1.178

_texture = None
_usingImage = False


def _smooth(d, aa):
    """Coverage of a shape at signed distance d (negative inside)."""
    if d <= -aa:
        return 1.0
    if d >= aa:
        return 0.0
    return 0.5 - d / (2.0 * aa)


def _boxDist(x, y, x0, x1, y0, y1):
    dx = max(x0 - x, 0.0, x - x1)
    dy = max(y0 - y, 0.0, y - y1)
    if dx > 0 or dy > 0:
        return math.hypot(dx, dy)
    return -min(x - x0, x1 - x, y - y0, y1 - y)


def _navyDist(x, y):
    """Signed distance to the nearest navy stroke of the badge drawing."""
    r = math.hypot(x, y)
    d = abs(r - 0.965) - 0.035                       # outer rim
    d = min(d, abs(r - 0.76) - 0.03)                 # inner ring line

    # Cap: the top of a circle, sitting above the brim.
    if y > 0.16:
        d = min(d, abs(math.hypot(x, y - 0.12) - 0.5) - 0.055)
    # Brim: a long bar that runs out past the right edge of the badge.
    brim = _boxDist(x, y, -0.6, X_MAX - 0.12, 0.08, 0.17) - 0.02
    d = min(d, brim)

    # Smile: a wide "D" lying on its back, a flat top and a round bottom.
    my = -0.08
    if y < my:
        d = min(d, abs(math.hypot(x, (y - my) * 1.05) - 0.42) - 0.045)
    d = min(d, _boxDist(x, y, -0.46, 0.46, my - 0.035, my + 0.035))

    # Happy eyes: two little upside-down "U"s inside the smile.
    for ex in (-0.19, 0.19):
        ey = -0.22
        if y > ey:
            d = min(d, abs(math.hypot(x - ex, y - ey) - 0.08) - 0.025)
    return d


def _loadImageTexture():
    if not os.path.exists(IMAGE_PATH):
        return None
    img = PNMImage()
    if not img.read(Filename.fromOsSpecific(IMAGE_PATH)):
        return None
    if not img.hasAlpha():
        img.addAlpha()
        img.alphaFill(1)
    tex = Texture('magicCatBadge')
    tex.load(img)
    return tex


def getBadgeTexture():
    global _texture, _usingImage
    if _texture is not None:
        return _texture
    tex = _loadImageTexture()
    if tex is not None:
        _usingImage = True
        tex.setWrapU(SamplerState.WM_clamp)
        tex.setWrapV(SamplerState.WM_clamp)
        tex.setMinfilter(SamplerState.FT_linear_mipmap_linear)
        tex.setMagfilter(SamplerState.FT_linear)
        _texture = tex
        return tex
    # Power-of-two size (some renderers ignore other sizes); pixels are just
    # a little wider than tall, which the card's frame stretches back.
    w = TEX_H * 2
    h = TEX_H
    img = PNMImage(w, h, 4)
    aa = 2.0 / h
    for py in range(h):
        y = 1.0 - 2.0 * (py + 0.5) / h
        for px in range(w):
            x = -1.0 + (1.0 + X_MAX) * (px + 0.5) / w
            disc = _smooth(math.hypot(x, y) - 1.0, aa)
            ink = _smooth(_navyDist(x, y), aa)
            alpha = max(disc, ink)
            if alpha <= 0.0:
                img.setXelA(px, py, 1, 1, 1, 0)
                continue
            # Mix navy ink over white paper.
            img.setXelA(px, py,
                        1.0 + (NAVY[0] - 1.0) * ink,
                        1.0 + (NAVY[1] - 1.0) * ink,
                        1.0 + (NAVY[2] - 1.0) * ink,
                        alpha)
    tex = Texture('magicCatBadge')
    tex.load(img)
    tex.setWrapU(SamplerState.WM_clamp)
    tex.setWrapV(SamplerState.WM_clamp)
    tex.setMinfilter(SamplerState.FT_linear_mipmap_linear)
    tex.setMagfilter(SamplerState.FT_linear)
    _texture = tex
    return tex


def _getFont():
    try:
        from toontown.toonbase import ToontownGlobals
        return ToontownGlobals.getInterfaceFont()
    except Exception:
        return None


def makeBadge():
    """Builds the badge, 2 units tall, centered on the disc, facing -Y."""
    root = NodePath(BADGE_NODE_NAME)
    tex = getBadgeTexture()
    cm = CardMaker('magicCatDisc')
    cm.setFrame(-1, IMAGE_X_MAX if _usingImage else X_MAX, -1, 1)
    card = root.attachNewNode(cm.generate())
    card.setTexture(tex, 1)
    if _usingImage:
        # The image already has its own ring text.
        return _finishBadge(root)

    # "MAGIC CAT" all the way around the ring, reading clockwise from the top.
    font = _getFont()
    textRoot = root.attachNewNode('magicCatRingText')
    textRoot.setY(-0.01)
    n = len(RING_TEXT)
    for i, ch in enumerate(RING_TEXT):
        if ch == ' ':
            continue
        tn = TextNode('c')
        if font:
            tn.setFont(font)
        tn.setText(ch)
        tn.setAlign(TextNode.ACenter)
        tn.setTextColor(NAVY[0], NAVY[1], NAVY[2], 1)
        # Offset so a gap between words lands where the brim crosses the ring.
        angle = 26.0 + 360.0 * i / n
        if 80.0 <= angle <= 92.0:
            continue
        pivot = textRoot.attachNewNode('pivot')
        pivot.setR(angle)
        letter = pivot.attachNewNode(tn.generate())
        letter.setScale(0.115)
        letter.setPos(0, 0, 0.862 - 0.04)

    textRoot.flattenStrong()
    return _finishBadge(root)


def _finishBadge(root):
    root.setTransparency(TransparencyAttrib.MDual)
    root.setLightOff(1)
    root.setTwoSided(True)
    root.setDepthOffset(1)
    return root


def wantsBadge(toon):
    style = getattr(toon, 'style', None)
    return style is not None and getattr(style, 'gloveColor', 0) == MARKER_GLOVE_COLOR


def _headParts(toon):
    try:
        if toon.hasLOD():
            return [toon.getPart('head', lod) for lod in toon.getLODNames()]
        return [toon.getPart('head')]
    except Exception:
        return []


def removeBadge(toon):
    for head in _headParts(toon):
        if head and not head.isEmpty():
            head.findAllMatches(BADGE_NODE_NAME).detach()


def addBadge(toon):
    removeBadge(toon)
    for head in _headParts(toon):
        if not head or head.isEmpty():
            continue
        bounds = head.getTightBounds()
        if bounds:
            lo, hi = bounds
            size = hi - lo
            center = (lo + hi) * 0.5
            radius = 0.5 * max(size[0], size[1], size[2])
        else:
            center = Vec3(0, 0, 0.5)
            radius = 0.6
        if radius <= 0.01:
            center = Vec3(0, 0, 0.5)
            radius = 0.6
        anchor = head.attachNewNode(BADGE_NODE_NAME)
        anchor.setPos(center[0], center[1], center[2] + LIFT * radius)
        anchor.setBillboardPointEye()
        badge = makeBadge()
        badge.reparentTo(anchor)
        badge.setY(-FORWARD * radius)
        badge.setScale(radius * 1.15 * SCALE)


def refresh(toon):
    """Called whenever a toon's look is (re)built. Adds or removes the badge."""
    try:
        if wantsBadge(toon):
            addBadge(toon)
        else:
            removeBadge(toon)
    except Exception:
        # Never let a cosmetic break toon generation.
        import traceback
        traceback.print_exc()


def refreshAll():
    """Re-applies the badge on every toon this client can see (after tweaking SCALE etc.)."""
    from toontown.toon.Toon import Toon
    for obj in list(base.cr.doId2do.values()):
        if isinstance(obj, Toon):
            refresh(obj)
    if isinstance(getattr(base, 'localAvatar', None), Toon):
        refresh(base.localAvatar)


def applyDNA(dna, on=True):
    """Turns a ToonDNA into Magic Cat's (on=True) or takes the badge off (on=False)."""
    if on:
        for key, value in MAGIC_CAT_DNA.items():
            setattr(dna, key, value)
    else:
        dna.gloveColor = 0
    return dna
