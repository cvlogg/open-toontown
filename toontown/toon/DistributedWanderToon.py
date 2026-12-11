"""
Client side of a wandering NPC Toon (see DistributedWanderToonAI).

The AI sends one setWalk per leg with a start time; this class lerps the Toon
along it, keeps its feet on the ground with a floor ray, and plays the walk or
run cycle. Emotes and SpeedChat phrases come from the AI so every client sees
the same thing. Bumping into a Toon that is standing still makes it say hi to
you (only you see that).
"""

import random

from panda3d.core import BitMask32, CollisionHandlerQueue, CollisionNode, CollisionRay, CollisionTraverser, Point3
from panda3d.otp import CFSpeech, CFTimeout, NametagGroup

from direct.directnotify import DirectNotifyGlobal
from direct.distributed.ClockDelta import globalClockDelta
from direct.interval.IntervalGlobal import Func, Sequence, Wait
from direct.task import Task

from otp.avatar.DistributedAvatar import DistributedAvatar
from otp.otpbase import OTPLocalizer
from toontown.hood import ZoneUtil
from toontown.toon import WanderToonGlobals
from toontown.toon.DistributedNPCToonBase import DistributedNPCToonBase
from toontown.toonbase import ToontownGlobals


class DistributedWanderToon(DistributedNPCToonBase):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedWanderToon')
    # Lets the toon panel, detail panel and admin menu tell these apart from players.
    isWanderToon = True

    def __init__(self, cr):
        try:
            self.DistributedWanderToon_initialized
        except:
            self.DistributedWanderToon_initialized = 1
            DistributedNPCToonBase.__init__(self, cr)
            self.walkData = None
            self.wanderReady = False
            self.walkFrom = Point3(0, 0, 0)
            self.walkTo = Point3(0, 0, 0)
            self.walkStart = 0.0
            self.walkDuration = 0.0
            self.walkAnim = None
            self.loopAnim = 'neutral'
            self.emoteTrack = None
            self.lastGreet = 0.0
            self.floorTrav = None
            self.hp = 15
            self.maxHp = 15
            self.trackArray = [0] * 7
            self.wanderInvString = None
            self.maxCarry = 20
            self.lastHood = 0

    def announceGenerate(self):
        DistributedNPCToonBase.announceGenerate(self)
        # Show the name tag in player colors so they read like other players.
        self.understandable = 1
        self.setPlayerType(NametagGroup.CCSpeedChat)
        # Clicking the name tag opens the toon panel, like a real player's.
        self.setPickable(1)
        self.defaultShard = getattr(base.localAvatar, 'defaultShard', 0)
        self.__updateLastHood()
        self.__setupFloorRay()
        self.wanderReady = True
        if self.walkData:
            self.__applyWalk(*self.walkData)

    def initToonState(self):
        # NPC Toons normally stand on an npc_origin; wanderers live in the world.
        self.setAnimState('neutral', 1.0, None, None)
        self.loopAnim = 'neutral'
        self.reparentTo(render)

    def setLocation(self, parentId, zoneId):
        DistributedNPCToonBase.setLocation(self, parentId, zoneId)
        self.__updateLastHood()

    def __updateLastHood(self):
        zoneId = self.zoneId or 0
        if zoneId >= 1000:
            self.lastHood = ZoneUtil.getHoodId(zoneId)

    def disable(self):
        self.wanderReady = False
        taskMgr.remove(self.uniqueName('wanderIdle'))
        self.__stopWalk()
        self.__stopEmote()
        DistributedNPCToonBase.disable(self)

    def delete(self):
        try:
            self.DistributedWanderToon_deleted
        except:
            self.DistributedWanderToon_deleted = 1
            if self.floorTrav:
                self.floorRayPath.removeNode()
                self.floorTrav = None
            if self.inventory:
                try:
                    self.inventory.unload()
                    self.inventory.destroy()
                except Exception:
                    pass
                self.inventory = None
            DistributedNPCToonBase.delete(self)

    # Walking

    def setWalk(self, fromX, fromY, fromZ, toX, toY, toZ, duration, run, timestamp):
        self.walkData = (Point3(fromX, fromY, fromZ), Point3(toX, toY, toZ), duration, run, timestamp)
        if self.wanderReady:
            self.__applyWalk(*self.walkData)

    def __applyWalk(self, fromPos, toPos, duration, run, timestamp):
        self.__stopWalk()
        self.__stopEmote()
        taskMgr.remove(self.uniqueName('wanderIdle'))
        elapsed = globalClockDelta.localElapsedTime(timestamp, bits=16)
        if duration <= 0 or elapsed < 0 or elapsed >= duration:
            self.setPos(toPos)
            self.__snapToFloor()
            self.__playIdle()
            return
        self.walkFrom = fromPos
        self.walkTo = toPos
        self.walkDuration = duration
        self.walkStart = globalClock.getFrameTime() - elapsed
        if fromPos != toPos:
            self.setH(render, self.__heading(fromPos, toPos))
        self.walkAnim = 'run' if run else 'walk'
        self.__setCycle(self.walkAnim)
        taskMgr.add(self.__walkTask, self.uniqueName('wanderWalk'))

    @staticmethod
    def __heading(fromPos, toPos):
        import math
        return math.degrees(math.atan2(-(toPos[0] - fromPos[0]), toPos[1] - fromPos[1]))

    def __walkTask(self, task):
        t = (globalClock.getFrameTime() - self.walkStart) / self.walkDuration
        if t >= 1.0:
            self.setPos(render, self.walkTo)
            self.__snapToFloor()
            self.walkAnim = None
            # The next leg usually arrives right away; only stand still if it doesn't.
            taskMgr.doMethodLater(0.5, self.__idleTask, self.uniqueName('wanderIdle'))
            return Task.done
        self.setPos(render, self.walkFrom + (self.walkTo - self.walkFrom) * t)
        self.__snapToFloor()
        return Task.cont

    def __stopWalk(self):
        taskMgr.remove(self.uniqueName('wanderWalk'))
        self.walkAnim = None

    def __idleTask(self, task):
        self.__playIdle()
        return Task.done

    def __playIdle(self):
        self.__setCycle('neutral')

    def __setCycle(self, kind, force=False):
        """Loops the stand, walk or run cycle (the sad ones at 0 laff). Only restarts it when it changes,
        so back-to-back legs don't restart the walk."""
        if self.isSad():
            anim = 'sad-walk' if kind in ('walk', 'run') else 'sad-neutral'
        else:
            anim = kind
        if anim == self.loopAnim and not force:
            return
        self.loopAnim = anim
        if anim == 'sad-walk':
            self.setAnimState('walk', 1.0, None, None)
            self.loop('sad-walk')
            self.setPlayRate(1.2, 'sad-walk')
        elif anim == 'sad-neutral':
            self.setAnimState('neutral', 1.0, None, None)
            self.loop('sad-neutral')
        else:
            self.setAnimState(anim, 1.0, None, None)

    # Laff and gags

    def isSad(self):
        return self.hp is not None and self.hp <= 0

    def setLaff(self, hp, maxHp):
        wasSad = self.isSad()
        DistributedAvatar.setMaxHp(self, maxHp)
        DistributedAvatar.setHp(self, hp)
        if self.isSad() != wasSad and self.wanderReady:
            self.__stopEmote()
            self.__setCycle(self.walkAnim or 'neutral')

    def setGags(self, trackArray, experience, inventory, maxCarry):
        from toontown.toon import Experience
        self.trackArray = list(trackArray)
        self.experience = Experience.Experience(experience, self)
        self.maxCarry = maxCarry
        self.wanderInvString = inventory
        if self.inventory:
            self.inventory.updateInvString(inventory)

    def prepareDetails(self):
        """Called by the detail panel: builds the gag inventory it draws, the first time it's needed."""
        from toontown.toon import InventoryNew
        self.defaultShard = getattr(base.localAvatar, 'defaultShard', 0)
        self.__updateLastHood()
        if not self.inventory and self.wanderInvString is not None:
            self.inventory = InventoryNew.InventoryNew(self, self.wanderInvString)
        return self.inventory is not None and self.experience is not None

    def __setupFloorRay(self):
        self.floorTrav = CollisionTraverser('wanderToonFloor')
        self.floorQueue = CollisionHandlerQueue()
        ray = CollisionRay(0, 0, 0, 0, 0, -1)
        rayNode = CollisionNode(self.uniqueName('wanderFloorRay'))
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

    # Emotes and chat

    def doEmote(self, index, timestamp):
        if not self.wanderReady or self.walkAnim or self.isSad() or not 0 <= index < len(WanderToonGlobals.EMOTES):
            return
        anim = WanderToonGlobals.EMOTES[index]
        if anim == 'bow' and self.style.getGender() == 'f':
            anim = 'curtsy'
        try:
            length = self.getDuration(anim)
        except Exception:
            length = None
        if not length:
            return
        self.__stopEmote()
        taskMgr.remove(self.uniqueName('wanderIdle'))
        self.__playIdle()
        length = min(length, WanderToonGlobals.EMOTE_MAX_TIME)
        self.emoteTrack = Sequence(Func(self.play, anim), Wait(length), Func(self.__endEmote),
                                   name=self.uniqueName('wanderEmote'))
        self.emoteTrack.start()

    def __endEmote(self):
        self.emoteTrack = None
        if not self.walkAnim:
            self.__setCycle('neutral', force=True)

    def __stopEmote(self):
        if self.emoteTrack:
            self.emoteTrack.finish()
            self.emoteTrack = None

    def doSpeedChat(self, phraseId):
        text = OTPLocalizer.SpeedChatStaticText.get(phraseId)
        if text and self.wanderReady:
            self.setChatAbsolute(text, CFSpeech | CFTimeout)

    def handleCollisionSphereEnter(self, collEntry):
        # Say hi to a player who walks up while we're standing around.
        now = globalClock.getFrameTime()
        if self.walkAnim or self.emoteTrack or now - self.lastGreet < WanderToonGlobals.GREET_COOLDOWN:
            return
        self.lastGreet = now
        self.setH(render, self.__heading(self.getPos(render), base.localAvatar.getPos(render)))
        if self.isSad():
            self.doSpeedChat(random.choice(WanderToonGlobals.SAD_PHRASES))
            return
        self.doSpeedChat(random.choice(WanderToonGlobals.GREET_PHRASES))
        if random.random() < 0.5:
            self.doEmote(WanderToonGlobals.EMOTES.index('wave'), 0)
