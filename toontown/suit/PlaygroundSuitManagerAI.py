"""
Sends Cogs to patrol the Toon playgrounds, and runs their battles.

Playground DNA has no Cog paths, so each playground gets a walk graph made of:
  - the classic character's walk paths (Mickey's in Toontown Central, Minnie's
    in Minnie's Melodyland, ...), which follow the open walkways, and
  - the treasure spawn points (spots Toons can reach), each linked to its
    nearest few neighbors so Cogs reach every corner of the playground.

Which Cogs show up, and how often others join a battle, comes from the
playground's own streets (the same tables street Cogs use), and Cog invasions
send their Cogs here too.

Config (AI Configrc.prc):
  want-playground-cogs #t
  playground-cogs-per-playground 4

Admins can change it while the server runs with ~playgroundCogs (or the admin
menu's Fun tab, Cogs > Playground Cogs).
"""

import random

from direct.directnotify import DirectNotifyGlobal
from panda3d.core import Point3

from toontown.battle import BattleManagerAI
from toontown.battle import SuitBattleGlobals
from toontown.hood import ZoneUtil
from toontown.suit import PlaygroundSuitGlobals, SuitDNA
from toontown.toonbase import ToontownGlobals, TTLocalizer

# Playground -> the classic character whose walk paths we borrow (None: treasure points only).
PLAYGROUND_PATH_CHARS = {
    ToontownGlobals.ToontownCentral: 'Mickey',
    ToontownGlobals.DonaldsDock: None,
    ToontownGlobals.MinniesMelodyland: 'Minnie',
    ToontownGlobals.DaisyGardens: 'Daisy',
    ToontownGlobals.TheBrrrgh: 'Pluto',
    ToontownGlobals.DonaldsDreamland: 'Donald',
    ToontownGlobals.OutdoorZone: 'Chip',
}


class PlaygroundCogArea:
    """One playground: its walk graph, its Cogs and its battles. Acts as the Cogs' suit planner."""
    notify = DirectNotifyGlobal.directNotify.newCategory('PlaygroundCogArea')

    def __init__(self, air, zoneId, treasurePoints, streetPlanners):
        self.air = air
        self.zoneId = zoneId
        self.streetPlanners = streetPlanners
        self.suits = []
        self.positions = []
        self.neighbors = {}
        self.battleMgr = BattleManagerAI.BattleManagerAI(air)
        self.nextCellId = 1
        self.onSuitRemoved = None
        self.__buildGraph(treasurePoints)

    # Walk graph

    def __addNode(self, pos):
        self.positions.append((float(pos[0]), float(pos[1]), float(pos[2])))
        index = len(self.positions) - 1
        self.neighbors[index] = []
        return index

    def __link(self, a, b):
        if a == b:
            return
        if b not in self.neighbors[a]:
            self.neighbors[a].append(b)
        if a not in self.neighbors[b]:
            self.neighbors[b].append(a)

    def __distance(self, a, b):
        return (Point3(*self.positions[a]) - Point3(*self.positions[b])).length()

    def __buildGraph(self, treasurePoints):
        charKey = PLAYGROUND_PATH_CHARS.get(ZoneUtil.getCanonicalHoodId(self.zoneId))
        if charKey:
            try:
                self.__addCharPaths(getattr(TTLocalizer, charKey))
            except Exception:
                self.notify.warning("Couldn't read %s's walk paths for playground %s; using treasure spots only."
                                    % (charKey, self.zoneId))
        pathNodes = list(self.neighbors.keys())
        spots = [self.__addNode(point) for point in treasurePoints]
        for spot in spots:
            others = sorted((n for n in self.neighbors if n != spot), key=lambda n: self.__distance(spot, n))
            near = [n for n in others if self.__distance(spot, n) <= PlaygroundSuitGlobals.LINK_MAX_DISTANCE]
            near = near[:PlaygroundSuitGlobals.LINK_NEIGHBORS]
            if pathNodes:
                # Always tie each spot to the walkways, so the graph stays in one piece.
                closestPath = min(pathNodes, key=lambda n: self.__distance(spot, n))
                if closestPath not in near:
                    near.append(closestPath)
            if len(near) < 2:
                near = others[:2]
            for n in near:
                self.__link(spot, n)

    def __addCharPaths(self, charName):
        from toontown.classicchars import CCharPaths
        paths = CCharPaths.getPaths(charName)
        if not paths or len(paths) < 2:
            return
        ids = {}
        for name in paths:
            ids[name] = self.__addNode(CCharPaths.getNodePos(name, paths))
        done = set()
        for name in paths:
            for other in CCharPaths.getAdjacentNodes(name, paths):
                if other not in ids or (other, name) in done:
                    continue
                done.add((name, other))
                previous = ids[name]
                for point in CCharPaths.getWayPoints(name, other, paths):
                    waypoint = self.__addNode(point)
                    self.__link(previous, waypoint)
                    previous = waypoint
                self.__link(previous, ids[other])

    def getNodePos(self, node):
        return self.positions[node]

    def getNeighbors(self, node):
        return self.neighbors.get(node, [])

    def randomNode(self):
        usable = [n for n in self.neighbors if self.neighbors[n] and not self.isNearBattle(self.positions[n])]
        return random.choice(usable) if usable else None

    def getNumNodes(self):
        return len(self.positions)

    # Picking Cogs, using the playground's streets

    def __pickStreetPlanner(self):
        return random.choice(self.streetPlanners) if self.streetPlanners else None

    def __hoodInfo(self, planner, index, default):
        if planner is None or getattr(planner, 'hoodInfoIdx', -1) < 0:
            return default
        return planner.SuitHoodInfo[planner.hoodInfoIdx][index]

    def makeSuit(self):
        from toontown.suit.DistributedPlaygroundSuitAI import DistributedPlaygroundSuitAI
        node = self.randomNode()
        if node is None:
            return None
        planner = self.__pickStreetPlanner()
        suitName, skelecog = None, 0
        invasionMgr = getattr(self.air, 'suitInvasionManager', None)
        if invasionMgr is not None:
            suitName, skelecog = invasionMgr.getInvadingCog()
        if suitName is None and planner is not None:
            suitName = planner.defaultSuitName
        suitType = suitTrack = None
        if suitName:
            suitType = SuitDNA.getSuitType(suitName)
            suitTrack = SuitDNA.getSuitDept(suitName)
        if planner is not None:
            level, suitType, suitTrack = planner.pickLevelTypeAndTrack(None, suitType, suitTrack)
        else:
            level = random.choice((1, 2, 3))
            if suitType is None:
                suitType = random.randint(1, level)
            else:
                level = min(max(level, suitType), suitType + 4)
            if suitTrack is None:
                suitTrack = random.choice(SuitDNA.suitDepts)
        suit = DistributedPlaygroundSuitAI(self.air, self, node)
        suit.setupSuitDNA(level, suitType, suitTrack)
        if skelecog:
            suit.setSkelecog(skelecog)
        suit.generateWithRequired(self.zoneId)
        suit.start()
        self.suits.append(suit)
        return suit

    def removeSuit(self, suit):
        # Called when a Cog flies off or is defeated.
        if suit in self.suits:
            self.suits.remove(suit)
        suit.requestDelete()
        if self.onSuitRemoved:
            self.onSuitRemoved(self)

    def clear(self):
        for suit in list(self.suits):
            if suit.canLeave():
                suit.flyAwayNow()

    # Battles

    def isNearBattle(self, pos, radius=PlaygroundSuitGlobals.BATTLE_AVOID_RADIUS):
        here = Point3(*pos)
        for battle in list(self.battleMgr.cellId2battle.values()):
            if (Point3(*battle.pos) - here).length() <= radius:
                return True
        return False

    def requestBattle(self, suit, toonId):
        toon = self.air.doId2do.get(toonId)
        if toon is None or toon.getBattleId() > 0 or toon.getHp() <= 0:
            return 0
        planner = self.__pickStreetPlanner()
        maxSuits = self.__hoodInfo(planner, 6, 4)
        cellId = self.nextCellId
        self.nextCellId += 1
        pos = suit.getConfrontPosHpr()[0]
        toon.b_setBattleId(toonId)
        self.battleMgr.newBattle(cellId, self.zoneId, Point3(pos), suit, toonId, None, maxSuits)
        # Cogs walking close by may come help, the way street Cogs walk into battles.
        for other in list(self.suits):
            if other is not suit and other.isWalking():
                self.tryJoinNearbyBattle(other, other.getCurrentPos())
        return 1

    def tryJoinNearbyBattle(self, suit, pos):
        here = Point3(*pos)
        for battle in list(self.battleMgr.cellId2battle.values()):
            if battle.doId in suit.declinedBattles:
                continue
            if (Point3(*battle.pos) - here).length() > PlaygroundSuitGlobals.BATTLE_JOIN_RADIUS:
                continue
            # Roll once per battle; a Cog that decides not to help walks around it.
            suit.declinedBattles.add(battle.doId)
            if len(battle.suits) >= battle.maxSuits or not self.__wantsToJoin(battle):
                continue
            if battle.suitRequestJoin(suit):
                return True
        return False

    def __wantsToJoin(self, battle):
        if simbase.config.GetBool('suits-always-join', 0):
            return True
        jChanceList = self.__hoodInfo(self.__pickStreetPlanner(), 7, (1, 5, 10, 40, 60, 80))
        ratioIdx = len(battle.toons) - battle.numSuitsEver + 2
        if ratioIdx < 0:
            return False
        if ratioIdx >= len(jChanceList):
            return True
        return random.randint(0, 99) < jChanceList[ratioIdx]


class PlaygroundSuitManagerAI:
    notify = DirectNotifyGlobal.directNotify.newCategory('PlaygroundSuitManagerAI')

    def __init__(self, air):
        self.air = air
        config = simbase.config
        self.enabled = config.GetBool(PlaygroundSuitGlobals.CONFIG_WANT, PlaygroundSuitGlobals.DEFAULT_WANT)
        self.count = self.__clamp(config.GetInt(PlaygroundSuitGlobals.CONFIG_COUNT,
                                                PlaygroundSuitGlobals.DEFAULT_COUNT))
        self.areas = []

    @staticmethod
    def __clamp(count):
        return max(0, min(PlaygroundSuitGlobals.MAX_PER_PLAYGROUND, int(count)))

    def setup(self):
        """Finds the playgrounds. Call after the hoods and street suit planners exist."""
        self.areas = []
        for hood in self.air.hoods:
            planner = getattr(hood, 'treasurePlanner', None)
            hoodId = ZoneUtil.getCanonicalHoodId(hood.zoneId)
            if planner is None or hoodId not in PLAYGROUND_PATH_CHARS or hood.zoneId != hoodId:
                continue
            points = getattr(planner, 'spawnPoints', None) or []
            streets = [sp for zoneId, sp in sorted(self.air.suitPlanners.items())
                       if ZoneUtil.getCanonicalHoodId(zoneId) == hoodId and ZoneUtil.getCanonicalZoneId(zoneId) % 1000 != 0]
            area = PlaygroundCogArea(self.air, hood.zoneId, points, streets)
            if area.randomNode() is not None:
                area.onSuitRemoved = self.__handleCogRemoved
                self.areas.append(area)
        self.notify.info('Playground Cogs: %d playgrounds found; %s, %d per playground.'
                         % (len(self.areas), 'on' if self.enabled else 'off', self.count))
        # Wait for the rest of the AI (invasions, quests) to start before the first Cogs land.
        taskMgr.doMethodLater(5.0, self.__firstPopulate, 'playgroundCogsFirstPopulate')

    def __firstPopulate(self, task):
        self.populate()
        return task.done

    # Controls (used by ~playgroundCogs)

    def setEnabled(self, enabled):
        self.enabled = bool(enabled)
        self.populate()

    def setCount(self, count):
        self.count = self.__clamp(count)
        self.enabled = True
        self.populate()

    def getTotal(self):
        return sum(len(area.suits) for area in self.areas)

    def getAreaCount(self):
        return len(self.areas)

    def getBattleCount(self):
        return sum(len(area.battleMgr.cellId2battle) for area in self.areas)

    def getArea(self, zoneId):
        for area in self.areas:
            if area.zoneId == zoneId:
                return area
        return None

    def populate(self):
        for area in self.areas:
            target = self.count if self.enabled else 0
            # Only patrolling Cogs leave when the count drops; Cogs in battles finish their fight.
            # Cogs already flying off still count until they are gone.
            active = [s for s in area.suits if s.canLeave()]
            extra = len([s for s in area.suits if not s.isLeaving()]) - target
            while extra > 0 and active:
                active.pop().flyAwayNow()
                extra -= 1
            current = len([s for s in area.suits if not s.isLeaving()])
            while current < target:
                if area.makeSuit() is None:
                    break
                current += 1

    def __handleCogRemoved(self, area):
        if not self.enabled or area not in self.areas:
            return
        name = 'playgroundCogRespawn-%d' % area.zoneId
        taskMgr.doMethodLater(random.uniform(PlaygroundSuitGlobals.RESPAWN_DELAY_MIN,
                                             PlaygroundSuitGlobals.RESPAWN_DELAY_MAX),
                              self.__respawn, name + '-%d' % random.randrange(1 << 30), extraArgs=[area])

    def __respawn(self, area):
        if self.enabled and len([s for s in area.suits if not s.isLeaving()]) < self.count:
            area.makeSuit()

    def shutdown(self):
        enabled = self.enabled
        self.enabled = False
        for area in self.areas:
            area.clear()
        self.enabled = enabled
