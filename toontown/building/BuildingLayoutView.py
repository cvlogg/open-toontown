from panda3d.core import ModelNode, NodePath, Point3, TransformState, Vec3

from direct.directnotify import DirectNotifyGlobal

from toontown.building import BuildingLayoutGlobals

# Every view for a street or playground that is currently loaded on this client.
_activeViews = []


def getActiveViews(layoutZoneId=None):
    return [view for view in _activeViews if layoutZoneId is None or view.layoutZoneId == layoutZoneId]


class BuildingLayoutView:
    """
    The client's handle on the buildings of one loaded DNA file.

    A loader creates one right after its DNA is loaded (and, for playgrounds,
    before the geometry is flattened). The view indexes every building node,
    remembers where the DNA put it, and applies the layout manager's
    overrides on creation and whenever they change.
    """
    notify = DirectNotifyGlobal.directNotify.newCategory('BuildingLayoutView')

    def __init__(self, layoutZoneId, root, extraRoots=(), preserveTransforms=False):
        self.layoutZoneId = layoutZoneId
        self.root = root
        # {key: [NodePath, ...]}; landmarks have a "tb" and an "sb" node under one key.
        self.nodes = {}
        # {NodePath: TransformState relative to root}, the DNA position, used for resets.
        self.originals = {}
        # {NodePath: (mover NodePath, building transform relative to the mover)}.
        # The mover is the node we set transforms on. It is the building itself, or,
        # in flattened playgrounds, a preserved ModelNode inserted above it.
        self.movers = {}
        # {NodePath.getKey(): key}, for finding which building a clicked node belongs to.
        self.nodeKeys = {}
        self.__index([root] + list(extraRoots), preserveTransforms)
        _activeViews.append(self)
        mgr = getattr(base.cr, 'buildingLayoutMgr', None)
        if mgr:
            for key, transform in mgr.getZoneOverrides(layoutZoneId).items():
                self.applyOverride(key, *transform)

    def destroy(self):
        if self in _activeViews:
            _activeViews.remove(self)
        self.nodes = {}
        self.originals = {}
        self.movers = {}
        self.nodeKeys = {}
        self.root = None

    def __index(self, roots, preserveTransforms):
        counts = {}
        for root in roots:
            npc = root.findAllMatches('**/*_DNARoot;+s')
            for i in range(npc.getNumPaths()):
                np = npc.getPath(i)
                name = np.getName()
                if not BuildingLayoutGlobals.BUILDING_NODE_RE.match(name):
                    continue
                count = counts.get(name, 0)
                counts[name] = count + 1
                key = BuildingLayoutGlobals.canonicalizeNodeName(name)
                if count:
                    key = '%s#%d' % (key, count)
                self.nodes.setdefault(key, []).append(np)
                self.nodeKeys[np.getKey()] = key
                self.originals[np] = np.getTransform(self.root)
                mover, local = np, TransformState.makeIdentity()
                if preserveTransforms:
                    # Keep flattenMedium from baking the building's placement into its parent,
                    # so it can still be moved live after the playground is flattened.
                    if np.node().isOfType(ModelNode.getClassType()):
                        np.node().setPreserveTransform(ModelNode.PTLocal)
                    else:
                        mover = np.getParent().attachNewNode(ModelNode(name + '-mover'))
                        mover.node().setPreserveTransform(ModelNode.PTLocal)
                        local = np.getTransform()
                        np.reparentTo(mover)
                self.movers[np] = (mover, local)

    def hasBuilding(self, key):
        return key in self.nodes

    def getKeys(self):
        return list(self.nodes.keys())

    def getNodePaths(self, key):
        return list(self.nodes.get(key, []))

    def findKeyForNodePath(self, nodePath):
        """Returns the key of the building that nodePath is part of, or None."""
        np = NodePath(nodePath)
        while not np.isEmpty():
            key = self.nodeKeys.get(np.getKey())
            if key is not None:
                return key
            np = np.getParent()
        return None

    def getNodePath(self, key):
        nodes = self.nodes.get(key)
        if nodes:
            return nodes[0]
        return NodePath()

    def getTransform(self, key):
        """Returns (x, y, z, h) of a building relative to the DNA root."""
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

    def findNearest(self, nodePath):
        """Returns the key of the building whose origin is closest to nodePath, or None."""
        best, bestDist = None, None
        for key, nodes in self.nodes.items():
            np = nodes[0]
            if np.isStashed():
                continue
            dist = (self.__getCurrentTransform(np).getPos() - nodePath.getPos(self.root)).lengthSquared()
            if bestDist is None or dist < bestDist:
                best, bestDist = key, dist
        return best

    def __getCurrentTransform(self, np):
        mover, local = self.movers[np]
        return mover.getTransform(self.root).compose(local)

    def __place(self, np, ts):
        # Puts the building's own frame at ts (relative to root) by moving its mover.
        mover, local = self.movers[np]
        mover.setTransform(self.root, ts.compose(local.getInverse()))

    def applyOverride(self, key, x, y, z, h, live=False):
        nodes = self.nodes.get(key)
        if not nodes:
            self.notify.warning('No building %s in layout zone %s.' % (key, self.layoutZoneId))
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
