import math
import random

from direct.directnotify import DirectNotifyGlobal
from direct.distributed.ClockDelta import globalClockDelta
from direct.distributed.DistributedNodeAI import DistributedNodeAI
from direct.task import Task

from toontown.fishing import FishingTargetGlobals


class DistributedFishingTargetAI(DistributedNodeAI):
    """A bubbling fish shadow that swims around a pond. A toon catches
    something when their bob lands close to one of these."""
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedFishingTargetAI')

    def __init__(self, air, pond):
        DistributedNodeAI.__init__(self, air)
        self.pond = pond
        self.area = pond.getArea()
        self.maxRadius = FishingTargetGlobals.getTargetRadius(self.area)
        self.stateIndex = FishingTargetGlobals.OFF
        self.angle = 0.0
        self.radius = 0.0
        self.time = 0.0
        self.timeStamp = 0

    def announceGenerate(self):
        DistributedNodeAI.announceGenerate(self)
        self.moveFish()

    def delete(self):
        taskMgr.remove(self.uniqueName('moveFish'))
        self.pond = None
        DistributedNodeAI.delete(self)

    def getPondDoId(self):
        return self.pond.getDoId()

    def getState(self):
        return [self.stateIndex, self.angle, self.radius, self.time, self.timeStamp]

    def d_setState(self):
        self.sendUpdate('setState', self.getState())

    def moveFish(self, task=None):
        taskMgr.remove(self.uniqueName('moveFish'))
        self.stateIndex = FishingTargetGlobals.MOVING
        self.angle = random.random() * 2.0 * math.pi
        self.radius = random.random() * self.maxRadius
        self.time = FishingTargetGlobals.StepTime + random.random() * FishingTargetGlobals.StepTime
        self.timeStamp = globalClockDelta.getRealNetworkTime()
        self.d_setState()
        taskMgr.doMethodLater(self.time + random.random() * 3.0, self.moveFish, self.uniqueName('moveFish'))
        return Task.done
