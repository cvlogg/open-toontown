from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI

from toontown.building import DoorTypes
from toontown.catalog import CatalogItem
from toontown.catalog import CatalogItemList
from toontown.catalog.CatalogFlooringItem import CatalogFlooringItem
from toontown.catalog.CatalogMouldingItem import CatalogMouldingItem
from toontown.catalog.CatalogWainscotingItem import CatalogWainscotingItem
from toontown.catalog.CatalogWallpaperItem import CatalogWallpaperItem
from toontown.catalog.CatalogWindowItem import CatalogWindowItem
from toontown.estate import HouseGlobals
from toontown.estate.DistributedHouseDoorAI import DistributedHouseDoorAI
from toontown.estate.DistributedHouseInteriorAI import DistributedHouseInteriorAI
from toontown.catalog.CatalogFurnitureItem import CatalogFurnitureItem
from toontown.estate.DistributedClosetAI import DistributedClosetAI
from toontown.estate.DistributedFurnitureManagerAI import DistributedFurnitureManagerAI
from toontown.estate.DistributedTrunkAI import DistributedTrunkAI

# Where the wardrobe and accessory trunk stand inside the house. These are the
# closet and bank spots from the original house_interior3 layout.
WARDROBE_POS_HPR = (-19.45, 24.7018, 0, 0, 0, 0)
TRUNK_POS_HPR = (-21.4932, 5.76027, 0, 120, 0, 0)
# Furniture types: the biggest boy/girl closets and trunks.
WARDROBE_TYPES = {'m': 508, 'f': 518}
TRUNK_TYPES = {'m': 4000, 'f': 4010}


def getDefaultWallpaper():
    # Two rooms, each with a wallpaper, moulding, flooring and wainscoting.
    room = [CatalogWallpaperItem(1110, 0, 1010, 0),
            CatalogMouldingItem(1000, 2),
            CatalogFlooringItem(1000, 4),
            CatalogWainscotingItem(1010, 4)]
    return CatalogItemList.CatalogItemList(room + room, store=CatalogItem.Customization)


def getDefaultWindows():
    return CatalogItemList.CatalogItemList([CatalogWindowItem(20, placement=2), CatalogWindowItem(20, placement=4)],
                                           store=CatalogItem.Customization | CatalogItem.WindowPlacement)


class DistributedHouseAI(DistributedObjectAI):
    """
    One of the six houses on an estate. Houses live in memory for as long as
    their estate is open; nothing about them is saved to the database yet.
    """
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedHouseAI')

    def __init__(self, air, housePos, avatarId=0, name='', color=None, gender='m'):
        DistributedObjectAI.__init__(self, air)
        self.gender = gender if gender in ('m', 'f') else 'm'
        self.furnitureManager = None
        self.furnitureItems = []
        self.housePos = housePos
        self.houseType = HouseGlobals.HOUSE_DEFAULT
        self.gardenPos = housePos
        self.avatarId = avatarId
        self.name = name
        if color is None:
            color = housePos
        self.color = color % len(HouseGlobals.houseColors)
        self.cannonEnabled = 0
        self.interiorZone = None
        self.interior = None
        self.door = None
        self.insideDoor = None
        # DistributedToonAI.checkMailboxFullIndicator looks for this.
        self.mailbox = None

    # Required fields.
    def getHousePos(self):
        return self.housePos

    def getHouseType(self):
        return self.houseType

    def getGardenPos(self):
        return self.gardenPos

    def getAvatarId(self):
        return self.avatarId

    def getName(self):
        return self.name

    def getColor(self):
        return self.color

    def setColor(self, color):
        # The client may try to change its house color; only accept it from the owner.
        avId = self.air.getAvatarIdFromSender()
        if avId and avId == self.avatarId and 0 <= color < len(HouseGlobals.houseColors):
            self.color = color
            self.sendUpdate('setColor', [color])

    def getAtticItems(self):
        return b''

    def getInteriorItems(self):
        return b''

    def getAtticWallpaper(self):
        return b''

    def getInteriorWallpaper(self):
        return b''

    def getAtticWindows(self):
        return b''

    def getInteriorWindows(self):
        return b''

    def getDeletedItems(self):
        return b''

    def getCannonEnabled(self):
        return self.cannonEnabled

    def announceGenerate(self):
        DistributedObjectAI.announceGenerate(self)
        self.createInterior()
        # Tell clients the house is ready to be drawn. This is a ram field, so
        # anyone who arrives later gets it too.
        self.sendUpdate('setHouseReady', [])

    def createInterior(self):
        self.interiorZone = self.air.allocateZone()
        self.interior = DistributedHouseInteriorAI(self.air, self.doId, self.housePos,
                                                   getDefaultWallpaper().getBlob(store=CatalogItem.Customization),
                                                   getDefaultWindows().getBlob(store=CatalogItem.Customization | CatalogItem.WindowPlacement))
        self.interior.generateWithRequired(self.interiorZone)

        self.door = DistributedHouseDoorAI(self.air, self.doId, DoorTypes.EXT_STANDARD)
        self.insideDoor = DistributedHouseDoorAI(self.air, self.doId, DoorTypes.INT_STANDARD)
        self.door.setOtherDoor(self.insideDoor)
        self.insideDoor.setOtherDoor(self.door)
        self.door.zoneId = self.zoneId
        self.insideDoor.zoneId = self.interiorZone
        self.door.generateWithRequired(self.zoneId)
        self.insideDoor.generateWithRequired(self.interiorZone)

        if self.avatarId and simbase.config.GetBool('want-estate-wardrobe', True):
            self.createWardrobe()

    def createWardrobe(self):
        # A wardrobe with every outfit and a trunk with every accessory.
        self.furnitureManager = DistributedFurnitureManagerAI(self.air, self.name, self.interior.doId)
        self.furnitureManager.generateWithRequired(self.interiorZone)
        closet = DistributedClosetAI(self.air, self.furnitureManager, CatalogFurnitureItem(WARDROBE_TYPES[self.gender]),
                                     WARDROBE_POS_HPR, self.avatarId)
        closet.generateWithRequired(self.interiorZone)
        trunk = DistributedTrunkAI(self.air, self.furnitureManager, CatalogFurnitureItem(TRUNK_TYPES[self.gender]),
                                   TRUNK_POS_HPR, self.avatarId)
        trunk.generateWithRequired(self.interiorZone)
        self.furnitureItems = [closet, trunk]

    def delete(self):
        for obj in self.furnitureItems + [self.furnitureManager, self.door, self.insideDoor, self.interior]:
            if obj and not obj.isDeleted():
                obj.requestDelete()
        self.furnitureItems = []
        self.furnitureManager = None
        self.door = None
        self.insideDoor = None
        self.interior = None
        if self.interiorZone is not None:
            self.air.deallocateZone(self.interiorZone)
            self.interiorZone = None
        DistributedObjectAI.delete(self)
