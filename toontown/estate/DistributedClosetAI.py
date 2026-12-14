from direct.directnotify import DirectNotifyGlobal
from direct.distributed.ClockDelta import globalClockDelta

from toontown.estate import ClosetGlobals
from toontown.estate import WardrobeGlobals
from toontown.estate.DistributedFurnitureItemAI import DistributedFurnitureItemAI
from toontown.toon import ToonDNA


class DistributedClosetAI(DistributedFurnitureItemAI):
    """
    An estate wardrobe that holds every shirt, pair of shorts and skirt in the
    game. Opening it shows the full catalog for your toon's gender; nothing is
    taken from or added to your own clothes list, so it never fills up. Only
    the house's owner can keep an outfit; anyone else can just try things on.
    """
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedClosetAI')

    def __init__(self, air, furnitureMgr, catalogItem, posHpr, ownerId):
        DistributedFurnitureItemAI.__init__(self, air, furnitureMgr, catalogItem, posHpr)
        self.ownerId = ownerId
        self.customerId = 0

    def getOwnerId(self):
        return self.ownerId

    def delete(self):
        self.__clearCustomer()
        DistributedFurnitureItemAI.delete(self)

    # Customer handling.

    def enterAvatar(self):
        avId = self.air.getAvatarIdFromSender()
        av = self.air.doId2do.get(avId)
        if not av:
            return
        if self.customerId and self.customerId != avId:
            # Someone else is using it.
            self.sendUpdateToAvatarId(avId, 'freeAvatar', [])
            return
        self.__clearCustomer()
        self.customerId = avId
        self.accept(self.air.getAvatarExitEvent(avId), self.__handleCustomerExit)
        taskMgr.doMethodLater(ClosetGlobals.TIMEOUT_TIME, self.__handleTimeout, self.uniqueName('closetTimeout'))
        self.d_setMovie(ClosetGlobals.CLOSET_MOVIE_CLEAR, avId)
        self.sendOpenState(av)

    def sendOpenState(self, av):
        gender = av.dna.gender
        dna = av.dna
        topList = WardrobeGlobals.flatten(WardrobeGlobals.getAllTops(gender),
                                          (dna.topTex, dna.topTexColor, dna.sleeveTex, dna.sleeveTexColor))
        botList = WardrobeGlobals.flatten(WardrobeGlobals.getAllBottoms(gender), (dna.botTex, dna.botTexColor))
        self.sendUpdate('setState', [ClosetGlobals.OPEN, av.doId, self.ownerId, gender, topList, botList])

    def sendClosedState(self):
        self.sendUpdate('setState', [ClosetGlobals.CLOSED, 0, self.ownerId, 'm', [], []])

    def __handleCustomerExit(self, *args):
        self.notify.debug('customer %s left while using the closet' % self.customerId)
        self._finish(ClosetGlobals.CLOSET_MOVIE_CLEAR)

    def __handleTimeout(self, task):
        av = self.air.doId2do.get(self.customerId)
        if av:
            self.sendCustomerLook(av)
        self._finish(ClosetGlobals.CLOSET_MOVIE_TIMEOUT)
        return task.done

    def __clearCustomer(self):
        if self.customerId:
            self.ignore(self.air.getAvatarExitEvent(self.customerId))
        taskMgr.remove(self.uniqueName('closetTimeout'))
        self.customerId = 0

    def _finish(self, movie):
        avId = self.customerId
        self.__clearCustomer()
        self.d_setMovie(movie, avId)
        self.sendClosedState()
        self.d_setMovie(ClosetGlobals.CLOSET_MOVIE_CLEAR, 0)

    def d_setMovie(self, mode, avId):
        self.sendUpdate('setMovie', [mode, avId, globalClockDelta.getRealNetworkTime()])

    def freeAvatar(self):
        pass

    # Clothes.

    def removeItem(self, *args):
        # The wardrobe always holds everything, so there is nothing to throw
        # away; the client already hid the item for this visit.
        pass

    def sendCustomerLook(self, av):
        """Shows everyone what the customer is really wearing."""
        self.sendUpdate('setCustomerDNA', [av.doId, av.dna.makeNetString()])

    def buildDNA(self, av, dnaString, which):
        """
        Returns the customer's real DNA with only the clothes changed to what
        they picked, or None if what they sent isn't valid.
        """
        # (ToonDNA.isValidNetString can't be used here: it calls a helper
        # that no longer exists. Only the clothes are read from the client's
        # DNA, and each one is checked against the full catalog below.)
        picked = ToonDNA.ToonDNA()
        try:
            if len(dnaString) != 15:
                return None
            picked.makeFromNetString(dnaString)
        except Exception:
            return None

        dna = ToonDNA.ToonDNA()
        dna.makeFromNetString(av.dna.makeNetString())
        gender = dna.gender
        if which & ClosetGlobals.SHIRT:
            top = (picked.topTex, picked.topTexColor, picked.sleeveTex, picked.sleeveTexColor)
            current = (dna.topTex, dna.topTexColor, dna.sleeveTex, dna.sleeveTexColor)
            if top != current and top not in WardrobeGlobals.getAllTops(gender):
                return None
            dna.topTex, dna.topTexColor, dna.sleeveTex, dna.sleeveTexColor = top
        if which & ClosetGlobals.SHORTS:
            bottom = (picked.botTex, picked.botTexColor)
            current = (dna.botTex, dna.botTexColor)
            if bottom != current and bottom not in WardrobeGlobals.getAllBottoms(gender):
                return None
            dna.botTex, dna.botTexColor = bottom
            if gender == 'f':
                # Skirts and shorts use different torsos.
                if ToonDNA.GirlBottoms[dna.botTex][1] == ToonDNA.SKIRT:
                    dna.torso = dna.torso[0] + 'd'
                else:
                    dna.torso = dna.torso[0] + 's'
        return dna

    def setDNA(self, dnaString, finished, which):
        avId = self.air.getAvatarIdFromSender()
        if avId != self.customerId:
            return
        av = self.air.doId2do.get(avId)
        if not av:
            self._finish(ClosetGlobals.CLOSET_MOVIE_CLEAR)
            return

        if finished == 0:
            # Trying something on: show it to everyone else in the room.
            dna = self.buildDNA(av, dnaString, ClosetGlobals.SHIRT | ClosetGlobals.SHORTS)
            if dna:
                self.sendUpdate('setCustomerDNA', [avId, dna.makeNetString()])
            return

        if finished == 2 and avId == self.ownerId:
            dna = self.buildDNA(av, dnaString, which)
            if dna is None:
                self.air.writeServerEvent('suspicious', avId, 'DistributedClosetAI: invalid outfit from closet')
                self.notify.warning('%d picked an invalid outfit; ignoring it.' % avId)
            elif dna.makeNetString() != av.dna.makeNetString():
                av.b_setDNAString(dna.makeNetString())

        # Cancelled, not the owner, or done: everyone sees the real outfit.
        self.sendCustomerLook(av)
        self._finish(ClosetGlobals.CLOSET_MOVIE_COMPLETE)
