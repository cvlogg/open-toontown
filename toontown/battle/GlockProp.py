"""Glock mod: the Squirt Gun gag becomes a black polymer handgun that fires
bullets instead of a water stream.

Config (client): squirt-gun-is-glock #t (default on). Set #f for the
original water pistol. Damage and accuracy are unchanged; this is visual only.

The game's resources aren't needed: the pistol, bullets, muzzle flash and hit
sparks are all built from plain boxes and cards in code.
"""
import random

from panda3d.core import (ConfigVariableBool, Filename, GeomVertexFormat, GeomVertexData, GeomVertexWriter,
                          GeomTriangles, Geom, GeomNode, NodePath, Point3, Vec3, CardMaker,
                          TransparencyAttrib)

SquirtGunIsGlock = ConfigVariableBool('squirt-gun-is-glock', True).getValue()

GLOCK_BLACK = (0.08, 0.08, 0.09, 1.0)
GLOCK_SLIDE = (0.14, 0.14, 0.15, 1.0)
GLOCK_METAL = (0.32, 0.32, 0.34, 1.0)

# Overall size of the gun in world units. A toon's hand is tiny, so this is
# toon-sized rather than real-life sized.
GLOCK_SCALE = 0.55

GUNSHOT_SOUND = 'phase_4/audio/sfx/MG_cannon_fire_alt.ogg'
GUNSHOT_PLAY_RATE = 2.2
GUNSHOT_VOLUME = 0.7


def _makeBox(name, sx, sy, sz, color):
    """A solid box centred on the origin, sx wide (X), sy long (Y), sz tall (Z)."""
    fmt = GeomVertexFormat.getV3n3c4()
    vdata = GeomVertexData(name, fmt, Geom.UHStatic)
    vertex = GeomVertexWriter(vdata, 'vertex')
    normal = GeomVertexWriter(vdata, 'normal')
    col = GeomVertexWriter(vdata, 'color')
    hx, hy, hz = sx / 2.0, sy / 2.0, sz / 2.0
    faces = (
        ((1, 0, 0), [(hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz), (hx, -hy, hz)]),
        ((-1, 0, 0), [(-hx, hy, -hz), (-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz)]),
        ((0, 1, 0), [(hx, hy, -hz), (-hx, hy, -hz), (-hx, hy, hz), (hx, hy, hz)]),
        ((0, -1, 0), [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz)]),
        ((0, 0, 1), [(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]),
        ((0, 0, -1), [(-hx, hy, -hz), (hx, hy, -hz), (hx, -hy, -hz), (-hx, -hy, -hz)]),
    )
    tris = GeomTriangles(Geom.UHStatic)
    i = 0
    for n, corners in faces:
        # Simple fake shading so the shape reads even without scene lights.
        shade = 1.0 + 0.25 * n[2] - 0.1 * abs(n[0])
        c = (min(1.0, color[0] * shade), min(1.0, color[1] * shade), min(1.0, color[2] * shade), color[3])
        for v in corners:
            vertex.addData3(*v)
            normal.addData3(*n)
            col.addData4(*c)
        tris.addVertices(i, i + 1, i + 2)
        tris.addVertices(i, i + 2, i + 3)
        i += 4
    geom = Geom(vdata)
    geom.addPrimitive(tris)
    node = GeomNode(name)
    node.addGeom(geom)
    return NodePath(node)


def _addBox(parent, name, size, pos, color, hpr=(0, 0, 0)):
    box = _makeBox(name, size[0], size[1], size[2], color)
    box.reparentTo(parent)
    box.setPos(*pos)
    box.setHpr(*hpr)
    return box


def makeGlock():
    """Builds the pistol. The origin is the grip (where the hand goes), the
    barrel points down +Y and the top of the slide is +Z. The node named
    'muzzle' sits at the end of the barrel."""
    root = NodePath('glock')
    gun = root.attachNewNode('glock-model')
    # Grip, raked back like the real thing.
    _addBox(gun, 'grip', (0.22, 0.36, 0.62), (0, -0.02, -0.18), GLOCK_BLACK, hpr=(0, -18, 0))
    # Grip texture panels (slightly lighter stipple strip on each side).
    _addBox(gun, 'grip-panel-l', (0.01, 0.26, 0.4), (0.115, -0.03, -0.2), GLOCK_SLIDE, hpr=(0, -18, 0))
    _addBox(gun, 'grip-panel-r', (0.01, 0.26, 0.4), (-0.115, -0.03, -0.2), GLOCK_SLIDE, hpr=(0, -18, 0))
    # Magazine base plate.
    _addBox(gun, 'mag-plate', (0.24, 0.38, 0.05), (0, -0.12, -0.5), GLOCK_BLACK, hpr=(0, -18, 0))
    # Frame (lower receiver) running forward under the slide.
    _addBox(gun, 'frame', (0.21, 1.0, 0.14), (0, 0.38, 0.14), GLOCK_BLACK)
    # Accessory rail bumps under the dust cover.
    _addBox(gun, 'rail', (0.17, 0.26, 0.04), (0, 0.72, 0.05), GLOCK_BLACK)
    # Slide: the boxy top that makes it look like a Glock.
    _addBox(gun, 'slide', (0.23, 1.18, 0.2), (0, 0.4, 0.31), GLOCK_SLIDE)
    # Ejection port and serrations, small metal details.
    _addBox(gun, 'eject-port', (0.02, 0.22, 0.08), (0.115, 0.52, 0.34), GLOCK_METAL)
    for k in range(5):
        _addBox(gun, 'serration-%d' % k, (0.235, 0.018, 0.16), (0, -0.1 + k * 0.045, 0.31), GLOCK_BLACK)
    # Sights.
    _addBox(gun, 'front-sight', (0.04, 0.05, 0.05), (0, 0.95, 0.43), GLOCK_BLACK)
    _addBox(gun, 'rear-sight', (0.12, 0.05, 0.05), (0, -0.14, 0.43), GLOCK_BLACK)
    # Barrel crown poking out the front of the slide.
    _addBox(gun, 'barrel', (0.09, 0.06, 0.09), (0, 1.0, 0.32), GLOCK_METAL)
    # Trigger guard (square-ish loop) and trigger.
    _addBox(gun, 'guard-bottom', (0.1, 0.36, 0.04), (0, 0.32, -0.12), GLOCK_BLACK)
    _addBox(gun, 'guard-front', (0.1, 0.04, 0.2), (0, 0.5, -0.03), GLOCK_BLACK)
    _addBox(gun, 'trigger', (0.05, 0.04, 0.14), (0, 0.26, -0.02), GLOCK_METAL, hpr=(0, 12, 0))
    muzzle = root.attachNewNode('muzzle')
    muzzle.setPos(0, 1.05, 0.32)
    gun.flattenStrong()
    root.setScale(GLOCK_SCALE)
    return root


def makeMuzzleFlash():
    """A bright yellow-orange star of cards at the muzzle, shown for a frame
    or two per shot."""
    root = NodePath('muzzle-flash')
    cm = CardMaker('flash')
    cm.setFrame(-0.5, 0.5, -0.5, 0.5)
    for i, color in enumerate(((1.0, 0.95, 0.5, 0.95), (1.0, 0.6, 0.1, 0.8), (1.0, 0.85, 0.3, 0.85))):
        card = root.attachNewNode(cm.generate())
        card.setColor(*color)
        card.setR(i * 30)
        card.setScale(1.0 - i * 0.2)
        card.setTwoSided(True)
    # Always face the camera so the flash reads from any battle camera angle.
    root.setBillboardPointEye()
    root.setTransparency(TransparencyAttrib.MAlpha)
    root.setLightOff()
    root.setDepthWrite(False)
    root.setBin('fixed', 10)
    return root


def makeBullet():
    """A brass slug with a glowing tracer streak behind it, pointing down +Y."""
    root = NodePath('bullet')
    _addBox(root, 'slug', (0.1, 0.26, 0.1), (0, 0, 0), (0.85, 0.65, 0.25, 1.0))
    tracer = _addBox(root, 'tracer', (0.05, 1.6, 0.05), (0, -0.9, 0), (1.0, 0.9, 0.45, 0.7))
    tracer.setTransparency(TransparencyAttrib.MAlpha)
    root.setLightOff()
    return root


def makeHitSpark():
    """Little burst of sparks where a bullet hits a Cog's metal suit."""
    root = NodePath('hit-spark')
    cm = CardMaker('spark')
    cm.setFrame(-0.5, 0.5, -0.5, 0.5)
    for i in range(4):
        card = root.attachNewNode(cm.generate())
        card.setColor(1.0, 0.75 + random.random() * 0.25, 0.3, 0.9)
        card.setR(i * 22.5 + random.random() * 10)
        card.setScale(0.15, 1, 1.0)
        card.setTwoSided(True)
    root.setTransparency(TransparencyAttrib.MAlpha)
    root.setLightOff()
    root.setDepthWrite(False)
    root.setBillboardPointEye()
    return root


# --- Gag icon -------------------------------------------------------------
# The gag icons all come from one model, phase_3.5/models/gui/inventory_icons,
# which every screen that shows gag icons (inventory, battle menu, quests,
# rewards, gag trees, toon details...) loads with loader.loadModel. We wrap
# loader.loadModel so each copy of that model gets the Squirt Gun icon swapped
# for a Glock before anyone looks inside it.

ICON_MODEL = 'phase_3.5/models/gui/inventory_icons'
ICON_NODE = 'inventory_water_gun'
ICON_MARKER = 'glock-icon'

# Flat icon shapes in a box roughly 2.0 wide by 1.5 tall, barrel pointing right:
# (left, right, bottom, top, roll in degrees, color)
_ICON_OUTLINE = (0.78, 0.8, 0.86, 1.0)
_ICON_SHAPES = (
    (-0.78, -0.22, -0.75, 0.05, -18, GLOCK_BLACK),     # grip
    (-0.72, -0.28, -0.7, -0.05, -18, GLOCK_SLIDE),     # grip panel
    (-0.95, 0.95, 0.05, 0.42, 0, GLOCK_SLIDE),         # slide
    (-0.85, 0.85, -0.15, 0.08, 0, GLOCK_BLACK),        # frame
    (-0.2, 0.25, -0.5, -0.4, 0, GLOCK_BLACK),          # trigger guard bottom
    (0.17, 0.27, -0.5, -0.12, 0, GLOCK_BLACK),         # trigger guard front
    (-0.1, -0.02, -0.4, -0.12, 10, GLOCK_METAL),       # trigger
    (0.3, 0.62, 0.17, 0.3, 0, GLOCK_METAL),            # ejection port
    (0.95, 1.02, 0.16, 0.3, 0, GLOCK_METAL),           # barrel crown
    (0.78, 0.86, 0.42, 0.5, 0, GLOCK_BLACK),           # front sight
    (-0.9, -0.74, 0.42, 0.5, 0, GLOCK_BLACK),          # rear sight
)
_ICON_SERRATIONS = 5


def _iconCard(parent, l, r, b, t, roll, color):
    cm = CardMaker('glock-icon-part')
    cx, cz = (l + r) / 2.0, (b + t) / 2.0
    cm.setFrame(l - cx, r - cx, b - cz, t - cz)
    card = parent.attachNewNode(cm.generate())
    card.setPos(cx, 0, cz)
    card.setR(roll)
    card.setColor(*color)
    card.setTwoSided(True)
    return card


def makeGlockIcon():
    """A flat side-view Glock for 2D GUI use, in the XZ plane, centred on 0."""
    root = NodePath(ICON_MARKER)
    pad = 0.07
    for l, r, b, t, roll, color in _ICON_SHAPES:
        _iconCard(root, l - pad, r + pad, b - pad, t + pad, roll, _ICON_OUTLINE)
    for l, r, b, t, roll, color in _ICON_SHAPES:
        _iconCard(root, l, r, b, t, roll, color)
    for k in range(_ICON_SERRATIONS):
        x = -0.85 + k * 0.08
        _iconCard(root, x, x + 0.035, 0.1, 0.38, 0, GLOCK_BLACK)
    root.setLightOff()
    root.flattenStrong()
    return root


def _isIconModelPath(modelPath):
    if not isinstance(modelPath, (str, Filename)):
        return False
    path = str(modelPath).replace('\\', '/').lstrip('/')
    for ext in ('.bam', '.egg', '.pz'):
        if path.endswith(ext):
            path = path[:-len(ext)]
    return path.endswith(ICON_MODEL)


_iconTemplate = []


def patchIconModel(model):
    """Swap the Squirt Gun icon inside one loaded copy of inventory_icons."""
    if model is None or not isinstance(model, NodePath) or model.isEmpty():
        return
    for icon in model.findAllMatches('**/' + ICON_NODE):
        if not icon.find('**/' + ICON_MARKER).isEmpty():
            continue
        bounds = icon.getTightBounds(icon)
        icon.getChildren().detach()
        if isinstance(icon.node(), GeomNode):
            icon.node().removeAllGeoms()
        if not _iconTemplate:
            _iconTemplate.append(makeGlockIcon())
        glock = _iconTemplate[0].copyTo(icon)
        if bounds:
            lo, hi = bounds
            width, height = hi[0] - lo[0], hi[2] - lo[2]
            scale = min(width / 2.1, height / 1.6) if width > 0 and height > 0 else 1.0
            glock.setScale(scale)
            glock.setPos((lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0, (lo[2] + hi[2]) / 2.0)


def installGlockIcon():
    """Make every later load of the gag icon model show the Glock icon.
    Safe to call more than once. Does nothing when the mod is off."""
    if not SquirtGunIsGlock:
        return
    import builtins
    ldr = getattr(builtins, 'loader', None)
    if ldr is None or getattr(ldr, '_glockIconWrapped', False):
        return
    originalLoadModel = ldr.loadModel

    def loadModel(modelPath, *args, **kw):
        result = originalLoadModel(modelPath, *args, **kw)
        try:
            if _isIconModelPath(modelPath):
                patchIconModel(result)
        except Exception:
            import traceback
            traceback.print_exc()
        return result

    ldr.loadModel = loadModel
    ldr._glockIconWrapped = True
