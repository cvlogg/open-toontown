from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI
from direct.task import Task

from toontown.fishing import FishGlobals


class DistributedFishingSpotAI(DistributedObjectAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedFishingSpotAI')
    ExitDelay = 1.5

    def __init__(self, air, pond, x, y, z, h, p, r):
        DistributedObjectAI.__init__(self, air)
        self.pond = pond
        self.posHpr = (x, y, z, h, p, r)
        self.avId = 0
        self.cast = False
        self.movie = [FishGlobals.NoMovie, 0, 0, 0, 0, 0, 0]

    def announceGenerate(self):
        DistributedObjectAI.announceGenerate(self)
        self.pond.addSpot(self)

    def delete(self):
        self.__stopTimeout()
        taskMgr.remove(self.uniqueName('clearSpot'))
        self.ignoreAll()
        if self.pond:
            self.pond.removeSpot(self)
        self.pond = None
        DistributedObjectAI.delete(self)

    # Required fields
    def getPondDoId(self):
        return self.pond.getDoId()

    def getPosHpr(self):
        return self.posHpr

    def getOccupied(self):
        return self.avId

    def getMovie(self):
        return self.movie

    # Broadcasts
    def d_setOccupied(self, avId):
        self.sendUpdate('setOccupied', [avId])

    def d_setMovie(self, mode, code=0, itemDesc1=0, itemDesc2=0, itemDesc3=0, power=0, h=0):
        self.movie = [mode, code, itemDesc1, itemDesc2, itemDesc3, power, h]
        self.sendUpdate('setMovie', self.movie)

    # Timeout: kick an idle toon off the dock, like the original game.
    def __startTimeout(self):
        self.__stopTimeout()
        taskMgr.doMethodLater(FishGlobals.CastTimeout, self.__handleTimeout, self.uniqueName('timeout'))

    def __stopTimeout(self):
        taskMgr.remove(self.uniqueName('timeout'))

    def __handleTimeout(self, task):
        self.notify.debug('avatar %s timed out' % self.avId)
        self.__removeAvatar()
        return Task.done

    # Client requests
    def requestEnter(self):
        avId = self.air.getAvatarIdFromSender()
        if self.avId == avId:
            return
        av = self.air.doId2do.get(avId)
        if self.avId != 0 or not av:
            self.sendUpdateToAvatarId(avId, 'rejectEnter', [])
            return

        taskMgr.remove(self.uniqueName('clearSpot'))
        self.avId = avId
        self.cast = False
        self.acceptOnce(self.air.getAvatarExitEvent(avId), self.__handleUnexpectedExit)
        self.d_setOccupied(avId)
        self.d_setMovie(FishGlobals.EnterMovie)
        self.__startTimeout()

    def requestExit(self):
        avId = self.air.getAvatarIdFromSender()
        if avId != self.avId:
            return
        self.__removeAvatar()

    def doCast(self, power, heading):
        avId = self.air.getAvatarIdFromSender()
        if avId != self.avId:
            self.air.writeServerEvent('suspicious', avId, 'DistributedFishingSpotAI.doCast from wrong avatar')
            return
        av = self.air.doId2do.get(avId)
        if not av:
            return
        if not 0.0 <= power <= 1.0:
            self.air.writeServerEvent('suspicious', avId, 'DistributedFishingSpotAI.doCast bad power %s' % power)
            return

        castCost = FishGlobals.getCastCost(av.getFishingRod())
        if av.getMoney() < castCost:
            # The client shows the "out of jellybeans" dialog by itself.
            return
        if len(av.fishTank) >= av.getMaxFishTank():
            return

        av.b_setMoney(av.getMoney() - castCost)
        self.cast = True
        self.__startTimeout()
        self.d_setMovie(FishGlobals.CastMovie, 0, 0, 0, 0, power, heading)

    def rewardIfValid(self, target):
        """Called by the pond when this spot's toon reports a target hit."""
        if not self.cast:
            return False
        av = self.air.doId2do.get(self.avId)
        if not av:
            return False

        self.cast = False
        code, item1, item2, item3 = self.air.fishManager.generateCatch(av, self.pond.getArea())
        self.d_setMovie(FishGlobals.PullInMovie, code, item1, item2, item3)
        self.__startTimeout()
        return True

    def sellFish(self):
        avId = self.air.getAvatarIdFromSender()
        if avId != self.avId:
            return
        av = self.air.doId2do.get(avId)
        if not av:
            return
        trophyResult = self.air.fishManager.creditFishTank(av)
        self.sendUpdateToAvatarId(avId, 'sellFishComplete', [int(trophyResult), len(av.fishCollection)])
        self.__startTimeout()

    # Leaving
    def __removeAvatar(self):
        if not self.avId:
            return
        self.__stopTimeout()
        self.ignore(self.air.getAvatarExitEvent(self.avId))
        self.cast = False
        self.d_setMovie(FishGlobals.ExitMovie)
        # Let the "put the rod away" animation play before freeing the spot.
        taskMgr.doMethodLater(self.ExitDelay, self.__clearSpot, self.uniqueName('clearSpot'))

    def __clearSpot(self, task=None):
        self.avId = 0
        self.d_setMovie(FishGlobals.NoMovie)
        self.d_setOccupied(0)
        return Task.done

    def __handleUnexpectedExit(self):
        self.__stopTimeout()
        taskMgr.remove(self.uniqueName('clearSpot'))
        self.cast = False
        self.__clearSpot()
