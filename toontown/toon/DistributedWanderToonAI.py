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

from direct.distributed.PyDatagram import PyDatagram
from direct.distributed.PyDatagramIterator import PyDatagramIterator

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
        self.sadUntil = 0.0
        self.rollStats()

    def getPositionIndex(self):
        return 0

    def start(self):
        self.d_setWalk(self.pos, self.pos, 0, 0)
        self.d_setLaff()
        self.d_setGags()
        self.__schedule(random.uniform(0.5, WanderToonGlobals.IDLE_MAX), self.__idle)
        taskMgr.doMethodLater(WanderToonGlobals.HEAL_INTERVAL, self.__healTask, self.uniqueName('wanderHeal'))

    def stop(self):
        taskMgr.remove(self.uniqueName('wander'))
        taskMgr.remove(self.uniqueName('wanderHeal'))
        self.area = None

    # Laff and gags

    def rollStats(self):
        """Random laff, gag tracks, experience and gags, all scaled to one random progress value."""
        from toontown.toonbase import ToontownBattleGlobals as BG
        G = WanderToonGlobals
        progress = random.random() ** 0.8
        self.maxHp = G.MIN_LAFF + int(round(progress * (G.MAX_LAFF - G.MIN_LAFF)))
        if random.random() < G.FULL_LAFF_CHANCE:
            self.hp = self.maxHp
        else:
            self.hp = random.randint(max(1, self.maxHp // 3), self.maxHp)
        numTracks = max(G.MIN_TRACKS, min(G.MAX_TRACKS, G.MIN_TRACKS + int(round(progress * 4))))
        tracks = [BG.THROW_TRACK, BG.SQUIRT_TRACK]
        others = [t for t in range(BG.NUM_GAG_TRACKS) if t not in tracks]
        random.shuffle(others)
        tracks += others[:numTracks - len(tracks)]
        self.wanderTracks = [int(t in tracks) for t in range(BG.NUM_GAG_TRACKS)]
        # Gag level 1-5 (index); never 6, the one-of-a-kind top gags.
        topLevel = 1 + min(4, int(progress * 5))
        self.wanderExp = []
        levels = []
        for track in range(BG.NUM_GAG_TRACKS):
            if not self.wanderTracks[track]:
                self.wanderExp.append(0)
                levels.append(-1)
                continue
            level = topLevel if track in (BG.THROW_TRACK, BG.SQUIRT_TRACK) else \
                random.randint(max(0, topLevel - 2), topLevel)
            low = BG.Levels[track][level]
            high = BG.Levels[track][level + 1] - 1
            self.wanderExp.append(random.randint(low, high))
            levels.append(level)
        self.wanderMaxCarry = min(G.MAX_CARRY, G.MIN_CARRY + 5 * int(round(progress * (G.MAX_CARRY - G.MIN_CARRY) / 5.0)))
        self.wanderGags = []
        for track in range(BG.NUM_GAG_TRACKS):
            row = [0] * (BG.MAX_LEVEL_INDEX + 1)
            if levels[track] >= 0:
                limits = BG.CarryLimits[track][levels[track]]
                for gag in range(levels[track] + 1):
                    row[gag] = random.randint(limits[gag] // 3, limits[gag])
            self.wanderGags.append(row)
        # Fit the pouch: drop random gags until the total is under the carry limit.
        total = sum(sum(row) for row in self.wanderGags)
        while total > self.wanderMaxCarry:
            track = random.choice([t for t in range(BG.NUM_GAG_TRACKS) if sum(self.wanderGags[t])])
            gag = random.choice([g for g, n in enumerate(self.wanderGags[track]) if n])
            self.wanderGags[track][gag] -= 1
            total -= 1

    def getInventoryNetString(self):
        dg = PyDatagram()
        for row in self.wanderGags:
            for count in row:
                dg.addUint8(count)
        return PyDatagramIterator(dg).getRemainingBytes()

    def getExperienceNetString(self):
        dg = PyDatagram()
        for exp in self.wanderExp:
            dg.addUint16(exp)
        return PyDatagramIterator(dg).getRemainingBytes()

    def d_setLaff(self):
        self.sendUpdate('setLaff', [self.hp, self.maxHp])

    def d_setGags(self):
        self.sendUpdate('setGags', [self.wanderTracks, self.getExperienceNetString(), self.getInventoryNetString(),
                                    self.wanderMaxCarry])

    def isSad(self):
        return self.hp <= 0

    def makeSad(self):
        """Down to 0 laff, like a Toon that just lost a Cog battle."""
        if self.isSad():
            return False
        self.hp = 0
        self.sadUntil = globalClock.getRealTime() + random.uniform(WanderToonGlobals.SAD_MIN_TIME,
                                                                     WanderToonGlobals.SAD_MAX_TIME)
        self.d_setLaff()
        if random.random() < 0.6:
            self.d_doSpeedChat(random.choice(WanderToonGlobals.SAD_PHRASES))
        return True

    def cheerUp(self):
        """Back to full laff."""
        if self.hp >= self.maxHp:
            return False
        wasSad = self.isSad()
        self.hp = self.maxHp
        self.sadUntil = 0.0
        self.d_setLaff()
        if wasSad:
            self.d_doSpeedChat(random.choice(WanderToonGlobals.CHEER_PHRASES))
        return True

    def __healTask(self, task):
        if self.hp < self.maxHp and globalClock.getRealTime() >= self.sadUntil:
            self.hp = min(self.maxHp, self.hp + WanderToonGlobals.HEAL_AMOUNT)
            self.d_setLaff()
        return task.again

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
        if self.isSad():
            if roll < WanderToonGlobals.SAD_CHAT_CHANCE:
                self.d_doSpeedChat(random.choice(WanderToonGlobals.SAD_PHRASES))
        elif roll < WanderToonGlobals.EMOTE_CHANCE:
            self.d_doEmote(random.randrange(len(WanderToonGlobals.EMOTES)))
            wait += WanderToonGlobals.EMOTE_MAX_TIME
        elif roll < WanderToonGlobals.EMOTE_CHANCE + WanderToonGlobals.CHAT_CHANCE:
            self.d_doSpeedChat(random.choice(WanderToonGlobals.CHAT_PHRASES))
        self.__schedule(wait, self.__startWalk)

    def __startWalk(self):
        self.hops = self.__planHops(random.randint(WanderToonGlobals.HOPS_MIN, WanderToonGlobals.HOPS_MAX))
        self.wanderRun = not self.isSad() and random.random() < WanderToonGlobals.RUN_CHANCE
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
        if self.isSad():
            speed = WanderToonGlobals.SAD_WALK_SPEED
        elif self.wanderRun:
            speed = WanderToonGlobals.RUN_SPEED
        else:
            speed = WanderToonGlobals.WALK_SPEED
        dx, dy = toPos[0] - self.pos[0], toPos[1] - self.pos[1]
        duration = min(600.0, max(0.1, (dx * dx + dy * dy) ** 0.5 / speed))
        self.d_setWalk(self.pos, toPos, duration, int(self.wanderRun))
        self.lastNode, self.node, self.pos = self.node, node, toPos
        self.__schedule(duration, self.__nextHop)
