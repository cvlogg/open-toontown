from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI


class DistributedHouseInteriorAI(DistributedObjectAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedHouseInteriorAI')

    def __init__(self, air, houseId, houseIndex, wallpaper, windows):
        DistributedObjectAI.__init__(self, air)
        self.houseId = houseId
        self.houseIndex = houseIndex
        self.wallpaper = wallpaper
        self.windows = windows

    def getHouseId(self):
        return self.houseId

    def getHouseIndex(self):
        return self.houseIndex

    def getWallpaper(self):
        return self.wallpaper

    def getWindows(self):
        return self.windows
