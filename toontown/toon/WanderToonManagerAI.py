"""
Keeps wandering NPC Toons walking around every Toon playground and street.

Each playground and street is an "area" with a path graph:
  - playgrounds use the treasure spawn points (known walkable spots), each
    linked to its nearest few neighbors;
  - streets use the Cog walk paths from the street DNA (the same sidewalk
    graph Cogs use), and the Toon changes zone as it crosses visgroups.

Config (AI Configrc.prc):
  want-wander-toons #t
  wander-toons-per-playground 8
  wander-toons-per-street 6

Admins can change it while the server runs with ~npcToons (or the admin
menu's Fun tab, World > NPC toons).
"""

import random

from direct.directnotify import DirectNotifyGlobal
from panda3d.core import Point3

from toontown.hood import ZoneUtil
from toontown.toon import ToonDNA, WanderToonGlobals
from toontown.toonbase import ToontownGlobals

TOON_HOODS = (ToontownGlobals.ToontownCentral, ToontownGlobals.DonaldsDock, ToontownGlobals.MinniesMelodyland,
              ToontownGlobals.DaisyGardens, ToontownGlobals.TheBrrrgh, ToontownGlobals.DonaldsDreamland,
              ToontownGlobals.OutdoorZone)

FALLBACK_FIRSTS = ['Buttons', 'Daffodil', 'Flapjack', 'Gizmo', 'Jellybean', 'Lucky', 'Noodles', 'Pickles',
                   'Pudding', 'Scooter', 'Sparky', 'Sprinkles', 'Taffy', 'Twinkle', 'Waddles', 'Ziggy']
FALLBACK_LASTS = ['Bumblebee', 'Fiddlesticks', 'Giggleberry', 'McDoodle', 'Puddlejumper', 'Snickerdoodle',
                  'Tinkletoes', 'Wigglenose']


class WanderArea:
    """A place Toons wander: a zone to spawn in and a graph of walkable points."""
    kind = 'area'

    def __init__(self, zoneId):
        self.zoneId = zoneId
        self.toons = []
        self.nodes = []
        self.positions = {}
        self.neighbors = {}
        self.startZones = {}

    def getNodePos(self, node):
        return self.positions[node]

    def getNeighbors(self, node):
        return self.neighbors.get(node, [])

    def getStartZone(self, node):
        return self.startZones.get(node, self.zoneId)

    def isBlocked(self, zoneId):
        return False

    def randomNode(self):
        usable = [n for n in self.nodes if self.neighbors.get(n)]
        return random.choice(usable) if usable else None


class PlaygroundArea(WanderArea):
    kind = 'playground'

    def __init__(self, zoneId, points):
        WanderArea.__init__(self, zoneId)
        for i, point in enumerate(points):
            self.nodes.append(i)
            self.positions[i] = (float(point[0]), float(point[1]), float(point[2]))
        for i in self.nodes:
            here = Point3(*self.positions[i])
            others = sorted((n for n in self.nodes if n != i),
                            key=lambda n: (Point3(*self.positions[n]) - here).lengthSquared())
            near = [n for n in others if (Point3(*self.positions[n]) - here).length() <= WanderToonGlobals.PLAYGROUND_MAX_HOP]
            # Always keep at least two links so no point is a dead end.
            near = near[:WanderToonGlobals.PLAYGROUND_NEIGHBORS] or others[:2]
            if len(near) < 2:
                near = others[:2]
            for n in near:
                self.neighbors.setdefault(i, [])
                self.neighbors.setdefault(n, [])
                if (n, None) not in self.neighbors[i]:
                    self.neighbors[i].append((n, None))
                if (i, None) not in self.neighbors[n]:
                    self.neighbors[n].append((i, None))


class StreetArea(WanderArea):
    kind = 'street'

    def __init__(self, suitPlanner):
        from panda3d.toontown import DNASuitPoint
        WanderArea.__init__(self, suitPlanner.zoneId)
        self.suitPlanner = suitPlanner
        dnaStore = suitPlanner.dnaStore
        for point in suitPlanner.streetPointList:
            index = point.getIndex()
            pos = point.getPos()
            self.nodes.append(index)
            self.positions[index] = (pos[0], pos[1], pos[2])
        for index in self.nodes:
            adjacent = dnaStore.getAdjacentPoints(suitPlanner.pointIndexes[index])
            links = []
            for i in range(adjacent.getNumPoints()):
                other = adjacent.getPointIndex(i)
                otherPoint = suitPlanner.pointIndexes.get(other)
                if otherPoint is None or otherPoint.getPointType() != DNASuitPoint.STREETPOINT:
                    continue
                zoneName = dnaStore.getSuitEdgeZone(index, other)
                try:
                    zoneId = int(suitPlanner.extractGroupName(zoneName))
                except ValueError:
                    continue
                zoneId = ZoneUtil.getTrueZoneId(zoneId, self.zoneId)
                links.append((other, zoneId))
            if links:
                self.neighbors[index] = links
                self.startZones[index] = links[0][1]

    def isBlocked(self, zoneId):
        battleMgr = getattr(self.suitPlanner, 'battleMgr', None)
        if not zoneId or battleMgr is None:
            return False
        try:
            return bool(battleMgr.cellHasBattle(zoneId))
        except Exception:
            return False


class WanderToonManagerAI:
    notify = DirectNotifyGlobal.directNotify.newCategory('WanderToonManagerAI')

    def __init__(self, air):
        self.air = air
        config = simbase.config
        self.enabled = config.GetBool(WanderToonGlobals.CONFIG_WANT, WanderToonGlobals.DEFAULT_WANT)
        self.playgroundCount = self.__clamp(config.GetInt(WanderToonGlobals.CONFIG_PLAYGROUND_COUNT,
                                                          WanderToonGlobals.DEFAULT_PLAYGROUND_COUNT))
        self.streetCount = self.__clamp(config.GetInt(WanderToonGlobals.CONFIG_STREET_COUNT,
                                                      WanderToonGlobals.DEFAULT_STREET_COUNT))
        self.areas = []
        self.nameGenerator = None
        self.nameGeneratorFailed = False

    @staticmethod
    def __clamp(count):
        return max(0, min(WanderToonGlobals.MAX_PER_AREA, int(count)))

    # Setup

    def setup(self):
        """Finds the playgrounds and streets. Call after the hoods are generated."""
        self.areas = []
        for hood in self.air.hoods:
            planner = getattr(hood, 'treasurePlanner', None)
            if planner is None or ZoneUtil.getCanonicalHoodId(hood.zoneId) not in TOON_HOODS:
                continue
            points = getattr(planner, 'spawnPoints', None) or []
            if len(points) >= 3:
                self.areas.append(PlaygroundArea(hood.zoneId, points))
        for zoneId, suitPlanner in sorted(self.air.suitPlanners.items()):
            canonical = ZoneUtil.getCanonicalZoneId(zoneId)
            if canonical % 1000 == 0 or ZoneUtil.getCanonicalHoodId(canonical) not in TOON_HOODS:
                continue
            try:
                area = StreetArea(suitPlanner)
            except Exception:
                self.notify.warning('Could not read the Cog paths for street %s; no wandering Toons there.' % zoneId)
                continue
            if area.randomNode() is not None:
                self.areas.append(area)
        self.notify.info('Wandering Toons: %d playgrounds and %d streets found; %s, %d per playground, %d per street.'
                         % (len([a for a in self.areas if a.kind == 'playground']),
                            len([a for a in self.areas if a.kind == 'street']),
                            'on' if self.enabled else 'off', self.playgroundCount, self.streetCount))
        self.populate()

    # Controls (used by ~npcToons)

    def setEnabled(self, enabled):
        self.enabled = bool(enabled)
        self.populate()

    def setCounts(self, playgroundCount, streetCount=None):
        self.playgroundCount = self.__clamp(playgroundCount)
        self.streetCount = self.__clamp(self.playgroundCount if streetCount is None else streetCount)
        self.enabled = True
        self.populate()

    def getToons(self, zoneId=None, doId=None):
        """Every wandering Toon, or just the ones in a zone, or just one by its id."""
        toons = [toon for area in self.areas for toon in area.toons if not toon.isDeleted()]
        if doId is not None:
            return [toon for toon in toons if toon.doId == doId]
        if zoneId is not None:
            return [toon for toon in toons if toon.zoneId == zoneId]
        return toons

    def setMood(self, toons, sad):
        """Makes Toons sad (0 laff) or cheers them up (full laff). Returns how many changed."""
        changed = 0
        for toon in toons:
            if toon.makeSad() if sad else toon.cheerUp():
                changed += 1
        return changed

    def getTotal(self):
        return sum(len(area.toons) for area in self.areas)

    def getAreaCount(self):
        return len(self.areas)

    def populate(self):
        for area in self.areas:
            target = 0
            if self.enabled:
                target = self.playgroundCount if area.kind == 'playground' else self.streetCount
            while len(area.toons) > target:
                toon = area.toons.pop()
                toon.stop()
                toon.requestDelete()
            while len(area.toons) < target:
                toon = self.__spawn(area)
                if toon is None:
                    break
                area.toons.append(toon)

    def shutdown(self):
        enabled = self.enabled
        self.enabled = False
        self.populate()
        self.enabled = enabled

    # Making Toons

    def __spawn(self, area):
        from toontown.toon.DistributedWanderToonAI import DistributedWanderToonAI
        node = area.randomNode()
        if node is None:
            return None
        gender = random.choice(['m', 'f'])
        dna = ToonDNA.ToonDNA()
        dna.newToonRandom(gender=gender)
        toon = DistributedWanderToonAI(self.air, area, node)
        toon.setName(self.__randomName(gender))
        toon.setDNAString(dna.makeNetString())
        toon.setPositionIndex(0)
        toon.generateWithRequired(area.getStartZone(node))
        toon.start()
        return toon

    def __randomName(self, gender):
        if self.nameGenerator is None and not self.nameGeneratorFailed:
            try:
                from toontown.makeatoon import NameGenerator
                self.nameGenerator = NameGenerator.NameGenerator()
            except Exception:
                self.nameGeneratorFailed = True
                self.notify.warning("Couldn't load the Toon name list; using a short built-in one.")
        if self.nameGenerator is not None:
            try:
                return self.nameGenerator.randomName(boy=int(gender == 'm'), girl=int(gender == 'f'))
            except Exception:
                pass
        return '%s %s' % (random.choice(FALLBACK_FIRSTS), random.choice(FALLBACK_LASTS))
