"""
~picture: swaps a toon's whole body for a flat, standing picture.

How it works
------------
The server stores a picture name on the toon (the setPicture DC field). The
field is broadcast, required and saved in the database, so every client sees
it, players who arrive later get it, and it survives logging out.

Each client loads the image itself from a local folder, by default
resources/user_images/ (resources/ is gitignored, so pictures never end up in
the repo). For a picture named "nick" it looks for nick.png, then nick.jpg,
then nick.jpeg. Change the folder with  user-images-dir <path>  in a .prc file.

When the image is found, the toon's body is hidden and a flat card the height
of the toon stands in its place, turning on the spot to face the camera. The
nametag, shadow and chat bubbles stay. If a client can't find the image, it
just shows the normal toon.

Tweak live from the ~in injector, e.g.
    from toontown.toon import UserPicture as P; P.SCALE = 1.3; P.refreshAll()
"""

import os
import re

from panda3d.core import (CardMaker, ConfigVariableString, Filename, NodePath, PNMImageHeader,
                          SamplerState, TransparencyAttrib)

CARD_NODE_NAME = 'userPictureCard'
EXTENSIONS = ('.png', '.jpg', '.jpeg')
NAME_RE = re.compile(r'^[A-Za-z0-9_\-]{1,40}$')

# Card height relative to the toon's height, and extra lift off the ground.
SCALE = 1.0
LIFT = 0.0

_repoRoot = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_textures = {}   # name -> (Texture, aspect) or None when not found


def cleanName(name):
    """Turns what was typed into a picture name ('Nick.PNG' -> 'Nick'), or None if it's not allowed."""
    name = (name or '').strip()
    base, ext = os.path.splitext(name)
    if ext.lower() in EXTENSIONS:
        name = base
    if not NAME_RE.match(name):
        return None
    return name


def getImageDir():
    d = ConfigVariableString('user-images-dir', 'resources/user_images').getValue()
    return d


def findImage(name):
    """Full OS path of the image for this picture name, or None."""
    d = getImageDir()
    dirs = [d]
    if not os.path.isabs(d):
        dirs.append(os.path.join(_repoRoot, d))
    for folder in dirs:
        try:
            files = os.listdir(folder)
        except OSError:
            continue
        # Match ignoring case, so "~picture Nick" finds nick.PNG on any OS.
        byLower = {f.lower(): f for f in files}
        for ext in EXTENSIONS:
            match = byLower.get((name + ext).lower())
            if match and os.path.isfile(os.path.join(folder, match)):
                return os.path.join(folder, match)
    return None


def getTexture(name):
    """(Texture, width/height) for this picture, or None. Cached per name."""
    if name in _textures:
        return _textures[name]
    result = None
    path = findImage(name)
    if path:
        fn = Filename.fromOsSpecific(path)
        header = PNMImageHeader()
        aspect = 1.0
        if header.readHeader(fn) and header.getYSize() > 0:
            aspect = float(header.getXSize()) / header.getYSize()
        tex = loader.loadTexture(fn, okMissing=True)
        if tex:
            tex.setWrapU(SamplerState.WM_clamp)
            tex.setWrapV(SamplerState.WM_clamp)
            tex.setMinfilter(SamplerState.FT_linear_mipmap_linear)
            tex.setMagfilter(SamplerState.FT_linear)
            result = (tex, aspect)
    else:
        print('UserPicture: no image for "%s" in %s (looked for %s)' % (name, getImageDir(), ', '.join(EXTENSIONS)))
    _textures[name] = result
    return result


def clearCache():
    """Forget loaded images, so a replaced file is read again on the next refresh."""
    _textures.clear()


def _toonHeight(toon):
    height = getattr(toon, 'height', 0) or 3.0
    # The card sits under the geom node, which is already scaled by the body scale.
    sz = toon.getGeomNode().getSz() or 1.0
    return height / sz


def _bodyChildren(toon):
    geom = toon.getGeomNode()
    return [c for c in geom.getChildren() if c.getName() != CARD_NODE_NAME]


def removePicture(toon):
    geom = toon.getGeomNode()
    if geom.isEmpty():
        return
    found = geom.findAllMatches(CARD_NODE_NAME)
    if found.getNumPaths():
        found.detach()
        for child in _bodyChildren(toon):
            child.show()


def addPicture(toon, name):
    removePicture(toon)
    info = getTexture(name)
    if info is None:
        return False
    tex, aspect = info
    geom = toon.getGeomNode()
    h = _toonHeight(toon) * SCALE
    w = h * aspect
    anchor = geom.attachNewNode(CARD_NODE_NAME)
    anchor.setZ(LIFT * h)
    # Turn around the vertical axis only, so the picture stays upright like a cardboard standee.
    anchor.setBillboardAxis()
    cm = CardMaker('userPicture')
    cm.setFrame(-w / 2.0, w / 2.0, 0, h)
    card = anchor.attachNewNode(cm.generate())
    card.setTexture(tex, 1)
    anchor.setTransparency(TransparencyAttrib.MDual)
    anchor.setLightOff(1)
    anchor.setTwoSided(True)
    for child in _bodyChildren(toon):
        child.hide()
    return True


def refresh(toon):
    """Called whenever a toon's body is (re)built or its picture changes."""
    try:
        if toon.getGeomNode().isEmpty():
            return
        name = getattr(toon, 'userPicture', '') or ''
        if name:
            addPicture(toon, name)
        else:
            removePicture(toon)
    except Exception:
        # Never let a cosmetic break toon generation.
        import traceback
        traceback.print_exc()


def refreshAll():
    """Re-applies pictures on every toon this client can see (after tweaking SCALE or swapping a file)."""
    from toontown.toon.Toon import Toon
    clearCache()
    seen = set()
    for obj in list(base.cr.doId2do.values()) + [getattr(base, 'localAvatar', None)]:
        if isinstance(obj, Toon) and id(obj) not in seen:
            seen.add(id(obj))
            refresh(obj)
