from direct.directnotify import DirectNotifyGlobal

from toontown.estate import ClosetGlobals
from toontown.estate import WardrobeGlobals
from toontown.estate.DistributedClosetAI import DistributedClosetAI
from toontown.toon import ToonDNA

ALL_ACCESSORIES = ToonDNA.HAT | ToonDNA.GLASSES | ToonDNA.BACKPACK | ToonDNA.SHOES
ACCESSORY_ORDER = (ToonDNA.HAT, ToonDNA.GLASSES, ToonDNA.BACKPACK, ToonDNA.SHOES)


def getWorn(av):
    return {ToonDNA.HAT: tuple(av.getHat()),
            ToonDNA.GLASSES: tuple(av.getGlasses()),
            ToonDNA.BACKPACK: tuple(av.getBackpack()),
            ToonDNA.SHOES: tuple(av.getShoes())}


class DistributedTrunkAI(DistributedClosetAI):
    """
    An estate accessory trunk that holds every hat, pair of glasses, backpack
    and pair of shoes in the game (plus "none" for each).
    """
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedTrunkAI')

    def sendOpenState(self, av):
        worn = getWorn(av)
        allItems = WardrobeGlobals.getAllAccessories()
        lists = [WardrobeGlobals.flatten(allItems[which], worn[which]) for which in ACCESSORY_ORDER]
        self.sendUpdate('setState', [ClosetGlobals.OPEN, av.doId, self.ownerId, av.dna.gender] + lists)

    def sendClosedState(self):
        self.sendUpdate('setState', [ClosetGlobals.CLOSED, 0, self.ownerId, 'm', [], [], [], []])

    def sendCustomerLook(self, av):
        worn = getWorn(av)
        values = []
        for which in ACCESSORY_ORDER:
            values.extend(worn[which])
        self.sendUpdate('setCustomerDNA', [av.doId] + values + [ALL_ACCESSORIES])

    def buildAccessories(self, av, values, which):
        worn = getWorn(av)
        allItems = WardrobeGlobals.getAllAccessories()
        result = dict(worn)
        for i, kind in enumerate(ACCESSORY_ORDER):
            if not which & kind:
                continue
            item = tuple(values[i * 3:i * 3 + 3])
            if item != worn[kind] and item not in allItems[kind]:
                return None
            result[kind] = item
        return result

    def removeItem(self, *args):
        pass

    def setDNA(self, hatIdx, hatTexture, hatColor, glassesIdx, glassesTexture, glassesColor,
               backpackIdx, backpackTexture, backpackColor, shoesIdx, shoesTexture, shoesColor,
               finished, which):
        avId = self.air.getAvatarIdFromSender()
        if avId != self.customerId:
            return
        av = self.air.doId2do.get(avId)
        if not av:
            self._finish(ClosetGlobals.CLOSET_MOVIE_CLEAR)
            return

        values = [hatIdx, hatTexture, hatColor, glassesIdx, glassesTexture, glassesColor,
                  backpackIdx, backpackTexture, backpackColor, shoesIdx, shoesTexture, shoesColor]

        if finished == 0:
            picked = self.buildAccessories(av, values, which)
            if picked:
                flat = []
                for kind in ACCESSORY_ORDER:
                    flat.extend(picked[kind])
                self.sendUpdate('setCustomerDNA', [avId] + flat + [which])
            return

        if finished == 2 and avId == self.ownerId:
            picked = self.buildAccessories(av, values, which)
            if picked is None:
                self.air.writeServerEvent('suspicious', avId, 'DistributedTrunkAI: invalid accessory from trunk')
                self.notify.warning('%d picked an invalid accessory; ignoring it.' % avId)
            else:
                worn = getWorn(av)
                setters = {ToonDNA.HAT: av.b_setHat,
                           ToonDNA.GLASSES: av.b_setGlasses,
                           ToonDNA.BACKPACK: av.b_setBackpack,
                           ToonDNA.SHOES: av.b_setShoes}
                for kind in ACCESSORY_ORDER:
                    if picked[kind] != worn[kind]:
                        setters[kind](*picked[kind])

        self.sendCustomerLook(av)
        self._finish(ClosetGlobals.CLOSET_MOVIE_COMPLETE)
