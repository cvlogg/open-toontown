from panda3d.core import ModelNode, NodePath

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
        # Keys whose nodes cannot be moved after the geometry is flattened.
        self.loadOnlyKeys = set()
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
                self.originals[np] = np.getTransform(self.root)
                if preserveTransforms:
                    node = np.node()
                    if node.isOfType(ModelNode.getClassType()):
                        # Keep flattenMedium from baking this node's transform into its vertices.
                        node.setPreserveTransform(ModelNode.PTLocal)
                    else:
                        self.loadOnlyKeys.add(key)

    def hasBuilding(self, key):
        return key in self.nodes

    def getKeys(self):
        return list(self.nodes.keys())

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
        pos = np.getPos(self.root)
        return (pos[0], pos[1], pos[2], np.getH(self.root))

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
            dist = (np.getPos(nodePath)).lengthSquared()
            if bestDist is None or dist < bestDist:
                best, bestDist = key, dist
        return best

    def canMoveLive(self, key):
        return key not in self.loadOnlyKeys

    def applyOverride(self, key, x, y, z, h, live=False):
        nodes = self.nodes.get(key)
        if not nodes:
            self.notify.warning('No building %s in layout zone %s.' % (key, self.layoutZoneId))
            return False
        if live and not self.canMoveLive(key):
            self.notify.info('%s will move the next time zone %s loads.' % (key, self.layoutZoneId))
            return False
        for np in nodes:
            np.setPos(self.root, x, y, z)
            np.setH(self.root, h)
        return True

    def resetBuilding(self, key, live=False):
        nodes = self.nodes.get(key)
        if not nodes or (live and not self.canMoveLive(key)):
            return False
        for np in nodes:
            np.setTransform(self.root, self.originals[np])
        return True
