"""
Client side of moving Mickey-style characters.

A classic character walks a fixed route (CCharPaths): the AI only says which
waypoints to walk between and every client works out the positions. So a
character's route can be moved as a whole by putting the character under a
"route node" and giving that node an offset. A rigid move keeps every
distance the same, so the AI's walk timings stay correct.

The override for a character is stored like any other layout override,
under the key "cchar_<Name>" (e.g. "cchar_Mickey"): x, y, z is where the
route's start waypoint should be and h is how far the route is turned
around that point.
"""

from panda3d.core import NodePath, Point3, TransformState, Vec3

from toontown.building import BuildingLayoutGlobals

# {(layoutZoneId, key): CharacterRoute}
_routes = {}


def getCharacterKey(character):
    name = character.dclass.getName()
    if name.startswith('Distributed'):
        name = name[len('Distributed'):]
    return BuildingLayoutGlobals.CHARACTER_KEY_PREFIX + name


def getRoute(layoutZoneId, key):
    return _routes.get((layoutZoneId, key))


def getRoutes(layoutZoneId=None):
    return [route for (zoneId, key), route in _routes.items() if layoutZoneId is None or zoneId == layoutZoneId]


def findRouteForNodePath(nodePath):
    """Returns the route whose character nodePath is part of, or None."""
    np = NodePath(nodePath)
    while not np.isEmpty():
        for route in _routes.values():
            if not route.node.isEmpty() and route.node.node() == np.node():
                return route
        np = np.getParent()
    return None


class CharacterRoute:
    """
    Exposes the same calls as BuildingLayoutView for one character, so the
    admin drag tool can move it the same way as a building. The key argument
    is accepted for that reason and ignored.
    """

    def __init__(self, character, startPos):
        self.character = character
        self.layoutZoneId = BuildingLayoutGlobals.getLayoutZoneId(character.zoneId)
        self.key = getCharacterKey(character)
        # The route's start waypoint, in render space (the playground's DNA space).
        self.startPos = Point3(startPos)
        self.root = render
        self.node = render.attachNewNode('characterRoute-%s' % self.key)
        character.reparentTo(self.node)
        if self.layoutZoneId is None:
            return
        old = _routes.get((self.layoutZoneId, self.key))
        if old:
            old.destroy()
        _routes[(self.layoutZoneId, self.key)] = self
        mgr = getattr(base.cr, 'buildingLayoutMgr', None)
        if mgr:
            transform = mgr.getZoneOverrides(self.layoutZoneId).get(self.key)
            if transform:
                self.applyOverride(self.key, *transform)

    def destroy(self):
        if _routes.get((self.layoutZoneId, self.key)) is self:
            del _routes[(self.layoutZoneId, self.key)]
        if self.character and not self.character.isEmpty() and self.character.getParent() == self.node:
            self.character.wrtReparentTo(render)
        self.character = None
        if not self.node.isEmpty():
            self.node.removeNode()

    # BuildingLayoutView-style interface

    def hasBuilding(self, key):
        return key == self.key

    def getKeys(self):
        return [self.key]

    def getNodePaths(self, key):
        return [self.node]

    def getTransform(self, key):
        pos = render.getRelativePoint(self.node, self.startPos)
        return (pos[0], pos[1], pos[2], self.node.getH(render))

    def getRootPos(self, key):
        return render.getRelativePoint(self.node, self.startPos)

    def rootPointToFrame(self, key, point):
        return Point3(point)

    def applyOverride(self, key, x, y, z, h, live=False):
        ts = TransformState.makePosHpr(Point3(x, y, z), Vec3(h, 0, 0)).compose(
            TransformState.makePos(-Vec3(self.startPos)))
        self.node.setTransform(render, ts)
        return True

    def resetBuilding(self, key, live=False):
        self.node.clearTransform()
        return True
