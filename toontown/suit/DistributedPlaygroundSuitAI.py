"""
A Cog that patrols a Toon playground (see PlaygroundSuitManagerAI).

It flies in, walks the playground's path graph one leg at a time, and flies off
again after a while. Toons can bump into it to start a battle, just like a
street Cog. Every leg is one setPath update with a timestamp, so clients that
arrive late pick it up mid-walk.
"""

import random

from direct.directnotify import DirectNotifyGlobal
from direct.distributed.ClockDelta import globalClockDelta
from direct.task import Task
from panda3d.core import Point3, Vec3

from toontown.suit import DistributedSuitBaseAI, PlaygroundSuitGlobals, SuitDialog, SuitTimings
from toontown.toonbase import ToontownGlobals


class DistributedPlaygroundSuitAI(DistributedSuitBaseAI.DistributedSuitBaseAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedPlaygroundSuitAI')

    def __init__(self, air, area, node):
        DistributedSuitBaseAI.DistributedSuitBaseAI.__init__(self, air, area)
        self.area = area
        self.node = node
        self.lastNode = None
        self.mode = PlaygroundSuitGlobals.MODE_OFF
        pos = area.getNodePos(node)
        self.legFrom = Point3(*pos)
        self.legTo = Point3(*pos)
        self.legStart = 0.0
        self.legDuration = 0.0
        self.legTimestamp = 0
        self.patrolEnd = 0.0
        self.declinedBattles = set()
        self.confrontPos = Point3(*pos)
        self.confrontHpr = Vec3(0, 0, 0)

    # Network state

    def getPath(self):
        return [self.mode,
                self.legFrom[0], self.legFrom[1], self.legFrom[2],
                self.legTo[0], self.legTo[1], self.legTo[2],
                self.legDuration, self.legTimestamp]

    def b_setPath(self, mode, fromPos, toPos, duration):
        self.mode = mode
        self.legFrom = Point3(fromPos)
        self.legTo = Point3(toPos)
        self.legDuration = duration
        self.legStart = globalClock.getFrameTime()
        self.legTimestamp = globalClockDelta.getRealNetworkTime()
        if hasattr(self, 'doId') and self.doId:
            self.sendUpdate('setPath', self.getPath())

    def getCurrentPos(self):
        """Where the Cog is right now (partway along its leg if it is walking)."""
        if self.mode != PlaygroundSuitGlobals.MODE_WALK or self.legDuration <= 0:
            return Point3(self.legTo)
        t = (globalClock.getFrameTime() - self.legStart) / self.legDuration
        t = max(0.0, min(1.0, t))
        return self.legFrom + (self.legTo - self.legFrom) * t

    # Life cycle

    def start(self):
        """Fly in at our starting point. Call right after generate."""
        self.patrolEnd = globalClock.getFrameTime() + random.uniform(PlaygroundSuitGlobals.PATROL_TIME_MIN,
                                                                     PlaygroundSuitGlobals.PATROL_TIME_MAX)
        here = self.area.getNodePos(self.node)
        self.b_setPath(PlaygroundSuitGlobals.MODE_FROM_SKY, here, here, SuitTimings.fromSky)
        self.__schedule(SuitTimings.fromSky, self.__nextHop)

    def stopTasks(self):
        taskMgr.remove(self.uniqueName('patrol'))

    def delete(self):
        self.stopTasks()
        self.area = None
        DistributedSuitBaseAI.DistributedSuitBaseAI.delete(self)

    def __schedule(self, delay, method):
        taskMgr.remove(self.uniqueName('patrol'))
        taskMgr.doMethodLater(delay, self.__run, self.uniqueName('patrol'), extraArgs=[method])

    def __run(self, method):
        if self.area is None:
            return Task.done
        try:
            method()
        except Exception:
            # One Cog tripping over a bad path point shouldn't break the rest; send it home.
            self.notify.warning('Playground Cog %s in zone %s hit an error; flying it away.' % (self.doId, self.zoneId))
            import traceback
            traceback.print_exc()
            self.flyAwayNow()
        return Task.done

    # Walking

    def __nextHop(self):
        here = self.getCurrentPos()
        if globalClock.getFrameTime() >= self.patrolEnd:
            self.flyAwayNow()
            return
        if self.area.tryJoinNearbyBattle(self, here):
            return
        choices = [n for n in self.area.getNeighbors(self.node) if not self.area.isNearBattle(self.area.getNodePos(n))]
        if not choices:
            # Boxed in by battles (or a lone point): wait a moment and look again.
            self.b_setPath(PlaygroundSuitGlobals.MODE_WALK, here, here, 0.0)
            self.__schedule(2.0, self.__nextHop)
            return
        forward = [n for n in choices if n != self.lastNode]
        nextNode = random.choice(forward or choices)
        toPos = Point3(*self.area.getNodePos(nextNode))
        distance = (toPos - here).length()
        duration = min(600.0, max(0.1, distance / ToontownGlobals.SuitWalkSpeed))
        self.b_setPath(PlaygroundSuitGlobals.MODE_WALK, here, toPos, duration)
        self.lastNode, self.node = self.node, nextNode
        self.__schedule(duration, self.__nextHop)

    # Battles

    def requestBattle(self, x, y, z, h, p, r):
        toonId = self.air.getAvatarIdFromSender()
        if self.air.doId2do.get(toonId) is None:
            return
        if self.mode != PlaygroundSuitGlobals.MODE_WALK or self.area is None:
            if self.mode in (PlaygroundSuitGlobals.MODE_FLY_AWAY, PlaygroundSuitGlobals.MODE_DANCE_FLY,
                             PlaygroundSuitGlobals.MODE_FROM_SKY):
                self.b_setBrushOff(SuitDialog.getBrushOffIndex(self.getStyleName()))
            self.d_denyBattle(toonId)
            return
        self.confrontPos = Point3(x, y, z)
        self.confrontHpr = Vec3(h, p, r)
        if not self.area.requestBattle(self, toonId):
            self.b_setBrushOff(SuitDialog.getBrushOffIndex(self.getStyleName()))
            self.d_denyBattle(toonId)

    def getConfrontPosHpr(self):
        return (self.confrontPos, self.confrontHpr)

    def __stopForBattle(self):
        self.stopTasks()
        here = self.getCurrentPos()
        self.b_setPath(PlaygroundSuitGlobals.MODE_BATTLE, here, here, 0.0)

    def stopForAdmin(self):
        # An admin is defeating us where we stand (~destroyCogs); stand still for the animation.
        self.__stopForBattle()

    def releaseControl(self):
        # The battle that just started with us takes over.
        self.__stopForBattle()

    def prepareToJoinBattle(self):
        # We're walking into someone else's battle.
        self.__stopForBattle()

    def resume(self):
        # The battle is over. Dead Cogs go away; the rest dance and fly off, like on streets.
        if self.currHP <= 0:
            DistributedSuitBaseAI.DistributedSuitBaseAI.resume(self)
        else:
            self.danceNowFlyAwayLater()

    def flyAwayNow(self):
        self.stopTasks()
        here = self.getCurrentPos()
        self.b_setPath(PlaygroundSuitGlobals.MODE_FLY_AWAY, here, here, SuitTimings.toSky)
        self.__schedule(SuitTimings.toSky, self.requestRemoval)

    def danceNowFlyAwayLater(self):
        self.stopTasks()
        here = self.getCurrentPos()
        duration = SuitTimings.victoryDance + SuitTimings.toSky
        self.b_setPath(PlaygroundSuitGlobals.MODE_DANCE_FLY, here, here, duration)
        self.__schedule(duration, self.requestRemoval)

    def isWalking(self):
        return self.mode == PlaygroundSuitGlobals.MODE_WALK

    def canLeave(self):
        # Patrolling (or still landing), not busy in a battle or already leaving.
        return self.mode in (PlaygroundSuitGlobals.MODE_WALK, PlaygroundSuitGlobals.MODE_FROM_SKY) and \
            not getattr(self, 'adminDying', False)

    def isLeaving(self):
        return self.mode in (PlaygroundSuitGlobals.MODE_FLY_AWAY, PlaygroundSuitGlobals.MODE_DANCE_FLY) or \
            getattr(self, 'adminDying', False)
