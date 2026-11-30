from panda3d.core import ModelNode, NodePath, Point3, TransformState, Vec3

from direct.directnotify import DirectNotifyGlobal

from toontown.building import BuildingLayoutGlobals

# Every view for a street or playground that is currently loaded on this client.
_activeViews = []


def getActiveViews(layoutZoneId=None):
    return [view for view in _activeViews if layoutZoneId is None or view.layoutZoneId == layoutZoneId]


class BuildingLayoutView:
    """
    The client's handle on the movable objects of one loaded DNA file:
    buildings, props, tunnels, signs and NPC spots.

    A loader creates one right after its DNA is loaded (and, for playgrounds,
    before the geometry is flattened). The view indexes every movable node,
    remembers where the DNA put it, and applies the layout manager's
    overrides on creation and whenever they change.

    Each object is placed relative to its frame: the nearest movable object
    it sits inside (a chimney on a building, an NPC spot on the party gate),
    or the DNA root. So moving a building carries everything on it along.
    """
    notify = DirectNotifyGlobal.directNotify.newCategory('BuildingLayoutView')

    def __init__(self, layoutZoneId, root, extraRoots=(), preserveTransforms=False):
        self.layoutZoneId = layoutZoneId
        self.root = root
        # {key: [NodePath, ...]}; landmarks have a "tb" and an "sb" node under one key.
        self.nodes = {}
        # {NodePath.getKey(): key}, for finding which object a clicked node belongs to.
        self.nodeKeys = {}
        # {NodePath: frame NodePath} and {key: nesting depth}.
        self.frames = {}
        self.depths = {}
        # {NodePath: TransformState relative to its frame}, the DNA position, used for resets.
        self.originals = {}
        # {NodePath: (mover NodePath, object transform relative to the mover)}.
        # The mover is the node we set transforms on: the object itself, or,
        # in flattened playgrounds, a preserved ModelNode inserted above it.
        self.movers = {}
        self.__index([root] + list(extraRoots), preserveTransforms)
        _activeViews.append(self)
        mgr = getattr(base.cr, 'buildingLayoutMgr', None)
        if mgr:
            self.applyOverrides(mgr.getZoneOverrides(layoutZoneId))

    def destroy(self):
        if self in _activeViews:
            _activeViews.remove(self)
        self.nodes = {}
        self.nodeKeys = {}
        self.frames = {}
        self.depths = {}
        self.originals = {}
        self.movers = {}
        self.root = None

    # Indexing

    def __index(self, roots, preserveTransforms):
        counts = {}
        found = []
        for root in roots:
            for pattern in BuildingLayoutGlobals.MOVABLE_SEARCH_PATTERNS:
                npc = root.findAllMatches(pattern)
                for i in range(npc.getNumPaths()):
                    np = npc.getPath(i)
                    name = np.getName()
                    if np.getKey() in self.nodeKeys or not BuildingLayoutGlobals.isMovableNodeName(name):
                        continue
                    bounds = np.getBounds()
                    if not bounds.isEmpty() and bounds.getRadius() > BuildingLayoutGlobals.MAX_MOVABLE_RADIUS:
                        # Terrain and whole-area models: clicking the ground must not grab them.
                        continue
                    count = counts.get(name, 0)
                    counts[name] = count + 1
                    key = BuildingLayoutGlobals.canonicalizeNodeName(name)
                    if count:
                        key = '%s#%d' % (key, count)
                    self.nodes.setdefault(key, []).append(np)
                    self.nodeKeys[np.getKey()] = key
                    found.append((key, np))

        for key, np in found:
            frame, depth = self.root, 0
            parent = np.getParent()
            while not parent.isEmpty():
                if parent.getKey() in self.nodeKeys:
                    if depth == 0:
                        frame = parent
                    depth += 1
                parent = parent.getParent()
            self.frames[np] = frame
            self.depths[key] = max(self.depths.get(key, 0), depth)
            self.originals[np] = np.getTransform(frame)

        for key, np in found:
            mover, local = np, TransformState.makeIdentity()
            if preserveTransforms:
                # Keep flattenMedium from baking the object's placement into its parent,
                # so it can still be moved live after the playground is flattened.
                if np.node().isOfType(ModelNode.getClassType()):
                    np.node().setPreserveTransform(ModelNode.PTLocal)
                else:
                    mover = np.getParent().attachNewNode(ModelNode(np.getName() + '-mover'))
                    mover.node().setPreserveTransform(ModelNode.PTLocal)
                    local = np.getTransform()
                    np.reparentTo(mover)
            self.movers[np] = (mover, local)

    # Queries

    def hasBuilding(self, key):
        return key in self.nodes

    def getKeys(self):
        return list(self.nodes.keys())

    def getNodePaths(self, key):
        return list(self.nodes.get(key, []))

    def getNodePath(self, key):
        nodes = self.nodes.get(key)
        if nodes:
            return nodes[0]
        return NodePath()

    def findKeyForNodePath(self, nodePath):
        """Returns the key of the innermost movable object that nodePath is part of, or None."""
        np = NodePath(nodePath)
        while not np.isEmpty():
            key = self.nodeKeys.get(np.getKey())
            if key is not None:
                return key
            np = np.getParent()
        return None

    def getTransform(self, key):
        """Returns (x, y, z, h) of an object relative to its frame."""
        np = self.getNodePath(key)
        if np.isEmpty():
            return None
        ts = self.__getCurrentTransform(np)
        pos = ts.getPos()
        return (pos[0], pos[1], pos[2], ts.getHpr()[0])

    def getOriginalTransform(self, key):
        np = self.getNodePath(key)
        if np.isEmpty():
            return None
        ts = self.originals[np]
        pos = ts.getPos()
        return (pos[0], pos[1], pos[2], ts.getHpr()[0])

    def getRootPos(self, key):
        """The object's position in the DNA root's space, for dragging on the ground."""
        np = self.getNodePath(key)
        mover, local = self.movers[np]
        return self.root.getRelativePoint(mover, local.getPos())

    def rootPointToFrame(self, key, point):
        """Converts a point in the DNA root's space into the object's frame."""
        return self.frames[self.getNodePath(key)].getRelativePoint(self.root, point)

    def findNearest(self, nodePath):
        """Returns the key of the object whose origin is closest to nodePath, or None."""
        best, bestDist = None, None
        target = nodePath.getPos(self.root)
        for key in self.nodes:
            if self.getNodePath(key).isStashed():
                continue
            dist = (self.getRootPos(key) - target).lengthSquared()
            if bestDist is None or dist < bestDist:
                best, bestDist = key, dist
        return best

    # Moving

    def __getCurrentTransform(self, np):
        mover, local = self.movers[np]
        return mover.getTransform(self.frames[np]).compose(local)

    def __place(self, np, ts):
        # Puts the object's own frame at ts (relative to its frame) by moving its mover.
        mover, local = self.movers[np]
        mover.setTransform(self.frames[np], ts.compose(local.getInverse()))

    def applyOverrides(self, overrides):
        """Applies {key: (x, y, z, h)}, outer objects first so nested ones land correctly."""
        for key in sorted(overrides, key=lambda k: self.depths.get(k, 0)):
            if key in self.nodes:
                self.applyOverride(key, *overrides[key])

    def applyOverride(self, key, x, y, z, h, live=False):
        nodes = self.nodes.get(key)
        if not nodes:
            self.notify.warning('No object %s in layout zone %s.' % (key, self.layoutZoneId))
            return False
        for np in nodes:
            orig = self.originals[np]
            hpr = orig.getHpr()
            ts = TransformState.makePosHprScaleShear(Point3(x, y, z), Vec3(h, hpr[1], hpr[2]),
                                                     orig.getScale(), orig.getShear())
            self.__place(np, ts)
        return True

    def resetBuilding(self, key, live=False):
        nodes = self.nodes.get(key)
        if not nodes:
            return False
        for np in nodes:
            self.__place(np, self.originals[np])
        return True
