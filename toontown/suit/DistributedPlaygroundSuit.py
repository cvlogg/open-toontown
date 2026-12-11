"""
Client side of a Cog patrolling a Toon playground (see DistributedPlaygroundSuitAI).

The AI sends one setPath per leg with a start time. This class flies the Cog
in, walks it along each leg with its feet on the ground, and flies it away
again. Walking into it asks the AI for a battle, just like a street Cog.
"""

import math

from panda3d.core import BitMask32, CollisionHandlerQueue, CollisionNode, CollisionRay, CollisionTraverser, Point3

from direct.directnotify import DirectNotifyGlobal
from direct.distributed.ClockDelta import globalClockDelta
from direct.fsm import ClassicFSM, State
from direct.interval.IntervalGlobal import Sequence
from direct.task import Task

from toontown.distributed.DelayDeletable import DelayDeletable
from toontown.suit import DistributedSuitBase, PlaygroundSuitGlobals
from toontown.toonbase import ToontownGlobals

# Seconds to ignore bumps after the AI turns down a battle, so we don't ask again every frame.
BATTLE_IGNORE_TIME = 3.0
# Seconds to wait for the AI to answer a battle request before giving up.
BATTLE_ANSWER_TIMEOUT = 8.0
# Place states a Toon can start a battle from.
BATTLE_READY_PLACE_STATES = ('walk',)


class DistributedPlaygroundSuit(DistributedSuitBase.DistributedSuitBase, DelayDeletable):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedPlaygroundSuit')

    def __init__(self, cr):
        try:
            self.DistributedSuit_initialized
            return
        except:
            self.DistributedSuit_initialized = 1

        DistributedSuitBase.DistributedSuitBase.__init__(self, cr)
        self.pathData = None
        self.pathReady = False
        self.mtrack = None
        self.walkFrom = Point3(0, 0, 0)
        self.walkTo = Point3(0, 0, 0)
        self.walkStart = 0.0
        self.walkDuration = 0.0
        self.walkAnim = None
        self.ignoreBattleUntil = 0.0
        self.floorTrav = None
        allStates = ['Off', 'FromSky', 'Walk', 'Stand', 'WaitForBattle', 'Battle', 'FlyAway', 'DanceThenFlyAway']
        self.fsm = ClassicFSM.ClassicFSM('DistributedPlaygroundSuit', [
            State.State('Off', self.enterOff, self.exitOff, allStates),
            State.State('FromSky', self.enterFromSky, self.exitFromSky, allStates),
            State.State('Walk', self.enterWalk, self.exitWalk, allStates),
            State.State('Stand', self.enterStand, self.exitStand, allStates),
            State.State('WaitForBattle', self.enterWaitForBattle, self.exitWaitForBattle, allStates),
            State.State('Battle', self.enterBattle, self.exitBattle, allStates),
            State.State('FlyAway', self.enterFlyAway, self.exitFlyAway, ['Off', 'Battle']),
            State.State('DanceThenFlyAway', self.enterDanceThenFlyAway, self.exitDanceThenFlyAway,
                        ['Off', 'Battle'])],
            'Off', 'Off')
        self.fsm.enterInitialState()

    def announceGenerate(self):
        DistributedSuitBase.DistributedSuitBase.announceGenerate(self)
        self.__setupFloorRay()
        self.pathReady = True
        self.__applyPath()

    def disable(self):
        self.pathReady = False
        taskMgr.remove(self.uniqueName('pgSuitWalk'))
        taskMgr.remove(self.uniqueName('pgSuitIdle'))
        self.fsm.request('Off')
        DistributedSuitBase.DistributedSuitBase.disable(self)

    def delete(self):
        try:
            self.DistributedSuit_deleted
        except:
            self.DistributedSuit_deleted = 1
            if self.floorTrav:
                self.floorRayPath.removeNode()
                self.floorTrav = None
            del self.fsm
            DistributedSuitBase.DistributedSuitBase.delete(self)

    # Path updates from the AI

    def setPath(self, mode, fromX, fromY, fromZ, toX, toY, toZ, duration, timestamp):
        self.pathData = (mode, Point3(fromX, fromY, fromZ), Point3(toX, toY, toZ), duration, timestamp)
        if self.pathReady:
            self.__applyPath()

    def resumePath(self, state=None):
        # Called by DistributedSuitBase.denyBattle: go back to whatever the AI says we're doing.
        if self.pathReady:
            self.__applyPath()

    def __applyPath(self):
        if not self.pathData:
            return
        mode, fromPos, toPos, duration, timestamp = self.pathData
        elapsed = max(0.0, globalClockDelta.localElapsedTime(timestamp, bits=16))
        current = self.fsm.getCurrentState().getName()
        if current == 'Battle' and mode not in (PlaygroundSuitGlobals.MODE_DANCE_FLY,
                                                PlaygroundSuitGlobals.MODE_FLY_AWAY,
                                                PlaygroundSuitGlobals.MODE_OFF):
            # The battle owns us; it puts us where we need to be.
            return
        if mode == PlaygroundSuitGlobals.MODE_OFF:
            self.fsm.request('Off')
        elif mode == PlaygroundSuitGlobals.MODE_FROM_SKY:
            if elapsed >= duration:
                self.fsm.request('Stand', [toPos])
            else:
                self.__restartState('FromSky', [toPos, elapsed])
        elif mode == PlaygroundSuitGlobals.MODE_WALK:
            if current == 'WaitForBattle':
                # We asked for a battle; wait for the answer (a battle, or denyBattle) before moving on.
                return
            if current == 'Walk':
                self.__startLeg(fromPos, toPos, duration, elapsed)
            else:
                self.fsm.request('Walk', [fromPos, toPos, duration, elapsed])
        elif mode == PlaygroundSuitGlobals.MODE_BATTLE:
            if current != 'WaitForBattle':
                self.fsm.request('Stand', [toPos])
        elif mode == PlaygroundSuitGlobals.MODE_FLY_AWAY:
            self.__restartState('FlyAway', [elapsed])
        elif mode == PlaygroundSuitGlobals.MODE_DANCE_FLY:
            self.__restartState('DanceThenFlyAway', [elapsed])

    def stopPathNow(self):
        # Used by the admin menu's Cog death effect.
        taskMgr.remove(self.uniqueName('pgSuitWalk'))
        taskMgr.remove(self.uniqueName('pgSuitIdle'))

    def __restartState(self, state, args):
        if self.fsm.getCurrentState().getName() == state:
            return
        self.fsm.request(state, args)

    # Battles

    def d_requestBattle(self, pos, hpr):
        self.cr.playGame.getPlace().setState('WaitForBattle')
        self.sendUpdate('requestBattle', [pos[0], pos[1], pos[2], hpr[0], hpr[1], hpr[2]])

    def __handleToonCollision(self, collEntry):
        if not base.localAvatar.wantBattles or base.localAvatar.hp <= 0:
            # Sad Toons are safe in the playground until they heal.
            return
        if globalClock.getFrameTime() < self.ignoreBattleUntil:
            return
        place = self.cr.playGame.getPlace()
        if not place or not hasattr(place, 'fsm') or \
                place.fsm.getCurrentState().getName() not in BATTLE_READY_PLACE_STATES:
            return
        self.d_requestBattle(self.getPos(render), self.getHpr(render))
        self.fsm.request('WaitForBattle')

    def denyBattle(self):
        self.notify.debug('denyBattle()')
        place = self.cr.playGame.getPlace()
        if place and place.fsm.getCurrentState().getName() == 'WaitForBattle':
            place.setState('walk')
        self.__stopWaiting()

    def __stopWaiting(self):
        # Walk on from where we stand, picking up the AI's latest leg.
        self.ignoreBattleUntil = globalClock.getFrameTime() + BATTLE_IGNORE_TIME
        if self.fsm.getCurrentState().getName() == 'WaitForBattle':
            self.fsm.request('Stand', [Point3(self.getPos(render))])
        self.resumePath()

    def setState(self, state):
        # The battle calls this with 'Battle' (and sometimes others); keep path args out of it.
        if self.fsm is None:
            return 0
        if self.fsm.getCurrentState().getName() == state:
            return 0
        if state in ('Walk', 'FromSky', 'Stand', 'FlyAway', 'DanceThenFlyAway'):
            self.resumePath()
            return 1
        return self.fsm.request(state)

    def setAnimState(self, state):
        self.setState(state)

    # States

    def __setPosOnFloor(self, pos):
        self.setPos(render, pos)
        self.__snapToFloor()

    def enterFromSky(self, pos, elapsed):
        self.enableBattleDetect('pgFromSky', self.__handleToonCollision)
        self.loop('neutral', 0)
        self.__setPosOnFloor(pos)
        self.mtrack = self.beginSupaFlyMove(self.getPos(render), 1, 'pgFromSky')
        self.mtrack.start(elapsed)

    def exitFromSky(self):
        self.disableBattleDetect()
        self.__finishTrack()
        self.detachPropeller()

    def enterWalk(self, fromPos, toPos, duration, elapsed):
        self.enableBattleDetect('pgWalk', self.__handleToonCollision)
        self.walkAnim = None
        self.__startLeg(fromPos, toPos, duration, elapsed)

    def exitWalk(self):
        self.disableBattleDetect()
        taskMgr.remove(self.uniqueName('pgSuitWalk'))
        taskMgr.remove(self.uniqueName('pgSuitIdle'))
        self.walkAnim = None

    def __startLeg(self, fromPos, toPos, duration, elapsed):
        taskMgr.remove(self.uniqueName('pgSuitWalk'))
        taskMgr.remove(self.uniqueName('pgSuitIdle'))
        if duration <= 0 or elapsed >= duration or fromPos == toPos:
            self.__setPosOnFloor(toPos)
            self.__playAnim('neutral')
            return
        self.walkFrom = Point3(fromPos)
        self.walkTo = Point3(toPos)
        self.walkDuration = duration
        self.walkStart = globalClock.getFrameTime() - elapsed
        self.setH(render, math.degrees(math.atan2(-(toPos[0] - fromPos[0]), toPos[1] - fromPos[1])))
        self.__playAnim('walk')
        taskMgr.add(self.__walkTask, self.uniqueName('pgSuitWalk'))

    def __walkTask(self, task):
        t = (globalClock.getFrameTime() - self.walkStart) / self.walkDuration
        if t >= 1.0:
            self.__setPosOnFloor(self.walkTo)
            # The next leg usually arrives right away; only stand still if it doesn't.
            taskMgr.doMethodLater(1.0, self.__idleTask, self.uniqueName('pgSuitIdle'))
            return Task.done
        self.__setPosOnFloor(self.walkFrom + (self.walkTo - self.walkFrom) * t)
        return Task.cont

    def __idleTask(self, task):
        self.__playAnim('neutral')
        return Task.done

    def __playAnim(self, anim):
        if self.walkAnim != anim:
            self.walkAnim = anim
            self.loop(anim, 0)

    def enterStand(self, pos):
        self.loop('neutral', 0)
        self.__setPosOnFloor(pos)

    def exitStand(self):
        pass

    def enterWaitForBattle(self):
        DistributedSuitBase.DistributedSuitBase.enterWaitForBattle(self)
        # If the AI never answers, don't leave the Toon stuck.
        taskMgr.doMethodLater(BATTLE_ANSWER_TIMEOUT, self.__battleAnswerTimeout, self.uniqueName('pgSuitBattleWait'))

    def exitWaitForBattle(self):
        taskMgr.remove(self.uniqueName('pgSuitBattleWait'))
        DistributedSuitBase.DistributedSuitBase.exitWaitForBattle(self)

    def __battleAnswerTimeout(self, task):
        self.notify.warning('No answer to our battle request from Cog %s; walking on.' % self.doId)
        place = self.cr.playGame.getPlace()
        if place and place.fsm.getCurrentState().getName() == 'WaitForBattle':
            place.setState('walk')
        self.__stopWaiting()
        return Task.done

    def enterFlyAway(self, elapsed=0.0):
        self.enableBattleDetect('pgFlyAway', self.__handleToonCollision)
        self.mtrack = self.beginSupaFlyMove(Point3(self.getPos(render)), 0, 'pgFlyAway')
        self.mtrack.start(elapsed)

    def exitFlyAway(self):
        self.disableBattleDetect()
        self.__finishTrack()
        self.detachPropeller()

    def enterDanceThenFlyAway(self, elapsed=0.0):
        self.enableBattleDetect('pgDanceThenFlyAway', self.__handleToonCollision)
        danceTrack = self.actorInterval('victory')
        flyTrack = self.beginSupaFlyMove(Point3(self.getPos(render)), 0, 'pgFlyAway')
        self.mtrack = Sequence(danceTrack, flyTrack, name=self.taskName('pgDanceThenFlyAway'))
        self.mtrack.start(elapsed)

    def exitDanceThenFlyAway(self):
        self.disableBattleDetect()
        self.__finishTrack()
        self.detachPropeller()

    def __finishTrack(self):
        if self.mtrack:
            self.mtrack.finish()
            self.mtrack = None

    # Keeping our feet on the ground (playgrounds have hills, ramps and bridges)

    def __setupFloorRay(self):
        if self.floorTrav:
            return
        self.floorTrav = CollisionTraverser('playgroundSuitFloor')
        self.floorQueue = CollisionHandlerQueue()
        ray = CollisionRay(0, 0, 0, 0, 0, -1)
        rayNode = CollisionNode(self.uniqueName('pgSuitFloorRay'))
        rayNode.addSolid(ray)
        rayNode.setFromCollideMask(ToontownGlobals.FloorBitmask)
        rayNode.setIntoCollideMask(BitMask32.allOff())
        self.floorRayPath = render.attachNewNode(rayNode)
        self.floorTrav.addCollider(self.floorRayPath, self.floorQueue)

    def __snapToFloor(self):
        if not self.floorTrav:
            return
        pos = self.getPos(render)
        self.floorRayPath.setPos(render, pos[0], pos[1], pos[2] + 6)
        self.floorTrav.traverse(render)
        best = None
        for i in range(self.floorQueue.getNumEntries()):
            z = self.floorQueue.getEntry(i).getSurfacePoint(render)[2]
            # Take the floor closest to where the path says we are, so bridges and ramps work.
            if best is None or abs(z - pos[2]) < abs(best - pos[2]):
                best = z
        if best is not None:
            self.setZ(render, best)
