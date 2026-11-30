"""
A wandering NPC Toon: a real Toon avatar with a random name and look that
walks around a playground or street, stops now and then, emotes and chats.

The WanderToonManagerAI creates these. Each one walks along its area's path
graph (see WanderToonManagerAI's area classes). Every leg is one setWalk
update with a timestamp, so clients that arrive late pick up mid-walk.
"""

import random

from direct.directnotify import DirectNotifyGlobal
from direct.distributed.ClockDelta import globalClockDelta
from direct.task import Task

from toontown.toon import WanderToonGlobals
from toontown.toon.DistributedNPCToonBaseAI import DistributedNPCToonBaseAI


class DistributedWanderToonAI(DistributedNPCToonBaseAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedWanderToonAI')

    def __init__(self, air, area, node):
        DistributedNPCToonBaseAI.__init__(self, air, 0)
        self.givesQuests = 0
        self.posIndex = 0
        self.area = area
        self.node = node
        self.lastNode = None
        self.hops = []
        self.wanderRun = False
        self.pos = area.getNodePos(node)

    def getPositionIndex(self):
        return 0

    def start(self):
        self.d_setWalk(self.pos, self.pos, 0, 0)
        self.__schedule(random.uniform(0.5, WanderToonGlobals.IDLE_MAX), self.__idle)

    def stop(self):
        taskMgr.remove(self.uniqueName('wander'))
        self.area = None

    def delete(self):
        self.stop()
        DistributedNPCToonBaseAI.delete(self)

    def d_setWalk(self, fromPos, toPos, duration, run):
        timestamp = globalClockDelta.getRealNetworkTime()
        self.sendUpdate('setWalk', [fromPos[0], fromPos[1], fromPos[2], toPos[0], toPos[1], toPos[2],
                                    duration, run, timestamp])

    def d_doEmote(self, index):
        self.sendUpdate('doEmote', [index, globalClockDelta.getRealNetworkTime()])

    def d_doSpeedChat(self, phraseId):
        self.sendUpdate('doSpeedChat', [phraseId])

    def __schedule(self, delay, method):
        taskMgr.remove(self.uniqueName('wander'))
        taskMgr.doMethodLater(delay, self.__run, self.uniqueName('wander'), extraArgs=[method])

    def __run(self, method):
        if self.area is None:
            return Task.done
        try:
            method()
        except Exception:
            # One Toon tripping over a bad path point shouldn't stop the others; stand still and try later.
            self.notify.warning('Wander Toon %s in zone %s hit an error; it will try again.' % (self.doId, self.zoneId))
            import traceback
            traceback.print_exc()
            self.hops = []
            self.__schedule(WanderToonGlobals.IDLE_MAX, self.__idle)
        return Task.done

    def __idle(self):
        # Just stopped (or just spawned): maybe emote or chat, then wait a bit before walking on.
        roll = random.random()
        wait = random.uniform(WanderToonGlobals.IDLE_MIN, WanderToonGlobals.IDLE_MAX)
        if roll < WanderToonGlobals.EMOTE_CHANCE:
            self.d_doEmote(random.randrange(len(WanderToonGlobals.EMOTES)))
            wait += WanderToonGlobals.EMOTE_MAX_TIME
        elif roll < WanderToonGlobals.EMOTE_CHANCE + WanderToonGlobals.CHAT_CHANCE:
            self.d_doSpeedChat(random.choice(WanderToonGlobals.CHAT_PHRASES))
        self.__schedule(wait, self.__startWalk)

    def __startWalk(self):
        self.hops = self.__planHops(random.randint(WanderToonGlobals.HOPS_MIN, WanderToonGlobals.HOPS_MAX))
        self.wanderRun = random.random() < WanderToonGlobals.RUN_CHANCE
        self.__nextHop()

    def __planHops(self, count):
        hops = []
        node, last = self.node, self.lastNode
        for _ in range(count):
            choices = [(n, zone) for n, zone in self.area.getNeighbors(node) if not self.area.isBlocked(zone)]
            if not choices:
                break
            forward = [c for c in choices if c[0] != last]
            nextNode, zone = random.choice(forward or choices)
            hops.append((nextNode, zone))
            last, node = node, nextNode
        return hops

    def __nextHop(self):
        if not self.hops:
            self.__idle()
            return
        node, zone = self.hops.pop(0)
        if self.area.isBlocked(zone):
            # A battle started on the way; stop here instead of walking through it.
            self.hops = []
            self.__idle()
            return
        if zone and zone != self.zoneId:
            self.air.sendSetZone(self, zone)
        toPos = self.area.getNodePos(node)
        speed = WanderToonGlobals.RUN_SPEED if self.wanderRun else WanderToonGlobals.WALK_SPEED
        dx, dy = toPos[0] - self.pos[0], toPos[1] - self.pos[1]
        duration = min(600.0, max(0.1, (dx * dx + dy * dy) ** 0.5 / speed))
        self.d_setWalk(self.pos, toPos, duration, int(self.wanderRun))
        self.lastNode, self.node, self.pos = self.node, node, toPos
        self.__schedule(duration, self.__nextHop)
