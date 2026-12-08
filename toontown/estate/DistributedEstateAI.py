import time

from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI

from toontown.estate import HouseGlobals


class DistributedEstateAI(DistributedObjectAI):
    """
    The estate grounds. Gardens, rentals and pets are not run yet, so the
    garden and slot fields are all empty.
    """
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedEstateAI')

    def __init__(self, air, ownerId, avIdList=None):
        DistributedObjectAI.__init__(self, air)
        self.ownerId = ownerId
        self.avIdList = list(avIdList or [0] * 6)
        self.estateType = 0
        self.dawnTime = int(time.time() % HouseGlobals.DAY_NIGHT_PERIOD)
        self.lastEpochTimeStamp = int(time.time())
        self.clouds = 0

    # Required fields.
    def getEstateType(self):
        return self.estateType

    def getDawnTime(self):
        return self.dawnTime

    def getDecorData(self):
        return []

    def getLastEpochTimeStamp(self):
        return self.lastEpochTimeStamp

    def getRentalTimeStamp(self):
        return 0

    def getRentalType(self):
        return 0

    def getClouds(self):
        return self.clouds

    def getSlotToonId(self, index):
        if index < len(self.avIdList):
            return self.avIdList[index]
        return 0

    # Messages from clients.
    def setClientReady(self):
        pass

    def setClosestHouse(self, index):
        pass

    def requestServerTime(self):
        avId = self.air.getAvatarIdFromSender()
        self.sendUpdateToAvatarId(avId, 'setServerTime', [int(time.time() % HouseGlobals.DAY_NIGHT_PERIOD)])

    def completeFlowerSale(self, sell):
        if not sell:
            return
        avId = self.air.getAvatarIdFromSender()
        av = self.air.doId2do.get(avId)
        if not av or not hasattr(av, 'flowerBasket'):
            return
        value = av.flowerBasket.getTotalValue()
        if value <= 0:
            return
        av.addMoney(value)
        av.b_setFlowerBasket([], [])
        self.air.writeServerEvent('flowerSold', avId, value)

    # Setters the database side would call; kept so field updates don't fail.
    def setDecorData(self, data):
        pass

    def setLastEpochTimeStamp(self, ts):
        self.lastEpochTimeStamp = ts

    def setRentalTimeStamp(self, ts):
        pass

    def setRentalType(self, rentalType):
        pass


def _addSlotGetters():
    # getSlot0ToonId/getSlot0Items ... getSlot5ToonId/getSlot5Items
    for index in range(6):
        setattr(DistributedEstateAI, 'getSlot%dToonId' % index, lambda self, i=index: self.getSlotToonId(i))
        setattr(DistributedEstateAI, 'getSlot%dItems' % index, lambda self: [])
        setattr(DistributedEstateAI, 'setSlot%dToonId' % index, lambda self, avId: None)
        setattr(DistributedEstateAI, 'setSlot%dItems' % index, lambda self, items: None)


_addSlotGetters()
