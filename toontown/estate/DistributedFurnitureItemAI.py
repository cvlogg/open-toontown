from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedSmoothNodeAI import DistributedSmoothNodeAI

from toontown.catalog import CatalogItem
from toontown.estate import HouseGlobals


class DistributedFurnitureItemAI(DistributedSmoothNodeAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedFurnitureItemAI')

    def __init__(self, air, furnitureMgr, catalogItem, posHpr):
        DistributedSmoothNodeAI.__init__(self, air)
        self.furnitureMgr = furnitureMgr
        self.catalogItem = catalogItem
        self.posHpr = tuple(posHpr)

    def announceGenerate(self):
        DistributedSmoothNodeAI.announceGenerate(self)
        self.b_setPosHpr(*self.posHpr)

    # Required fields.
    def getItem(self):
        return (self.furnitureMgr.doId, self.catalogItem.getBlob(store=CatalogItem.Customization))

    def getMode(self):
        return (HouseGlobals.FURNITURE_MODE_OFF, 0)

    def requestPosHpr(self, final, x, y, z, h, p, r, t):
        # Moving furniture is not supported yet.
        pass

    def delete(self):
        self.furnitureMgr = None
        DistributedSmoothNodeAI.delete(self)
