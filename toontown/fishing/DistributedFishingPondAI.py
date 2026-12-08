from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI

from toontown.fishing import FishingTargetGlobals
from toontown.fishing.DistributedFishingTargetAI import DistributedFishingTargetAI


class DistributedFishingPondAI(DistributedObjectAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedFishingPondAI')

    def __init__(self, air):
        DistributedObjectAI.__init__(self, air)
        self.area = None
        self.targets = {}
        self.spots = {}

    def setArea(self, area):
        self.area = area

    def getArea(self):
        return self.area

    def announceGenerate(self):
        DistributedObjectAI.announceGenerate(self)
        for _ in range(FishingTargetGlobals.getNumTargets(self.area)):
            target = DistributedFishingTargetAI(self.air, self)
            target.generateWithRequired(self.zoneId)
            self.targets[target.getDoId()] = target

    def delete(self):
        for target in list(self.targets.values()):
            target.requestDelete()
        self.targets = {}
        self.spots = {}
        DistributedObjectAI.delete(self)

    def addSpot(self, spot):
        self.spots[spot.getDoId()] = spot

    def removeSpot(self, spot):
        self.spots.pop(spot.getDoId(), None)

    def hitTarget(self, targetId):
        avId = self.air.getAvatarIdFromSender()
        target = self.targets.get(targetId)
        if not target:
            self.air.writeServerEvent('suspicious', avId, 'DistributedFishingPondAI.hitTarget unknown target %s' % targetId)
            return

        for spot in self.spots.values():
            if spot.avId == avId:
                if spot.rewardIfValid(target):
                    # Send the fish somewhere else so it can't be farmed.
                    target.moveFish()
                return

        self.air.writeServerEvent('suspicious', avId, 'DistributedFishingPondAI.hitTarget not at a spot')
