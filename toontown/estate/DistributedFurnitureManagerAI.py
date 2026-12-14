from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI

from toontown.toonbase import ToontownGlobals


class DistributedFurnitureManagerAI(DistributedObjectAI):
    """
    A bare-bones furniture manager for a house interior. It exists so that
    furniture items (the wardrobe and accessory trunk) have a manager to hang
    off on the client. Moving, buying and deleting furniture is not supported
    yet: every such request is politely refused.
    """
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedFurnitureManagerAI')

    def __init__(self, air, ownerName, interiorId):
        DistributedObjectAI.__init__(self, air)
        self.ownerName = ownerName
        self.interiorId = interiorId

    # Required fields.
    def getOwnerId(self):
        # Left at 0 on purpose: a real owner id makes the owner's client build
        # the furniture-arranging GUI, which needs AI support we don't have yet.
        return 0

    def getOwnerName(self):
        return self.ownerName

    def getInteriorId(self):
        return self.interiorId

    def getAtticItems(self):
        return b''

    def getAtticWallpaper(self):
        return b''

    def getAtticWindows(self):
        return b''

    def getDeletedItems(self):
        return b''

    def getDirector(self):
        return 0

    # Furniture arranging is not implemented; refuse everything.
    def suggestDirector(self, avId):
        pass

    def avatarEnter(self):
        pass

    def avatarExit(self):
        pass

    def __refuse(self, response, context, extra=()):
        avId = self.air.getAvatarIdFromSender()
        self.sendUpdateToAvatarId(avId, response, [ToontownGlobals.FM_NotOwner] + list(extra) + [context])

    def moveItemToAtticMessage(self, doId, context):
        self.__refuse('moveItemToAtticResponse', context)

    def moveItemFromAtticMessage(self, index, x, y, z, h, p, r, context):
        self.__refuse('moveItemFromAtticResponse', context, (0,))

    def deleteItemFromAtticMessage(self, blob, index, context):
        self.__refuse('deleteItemFromAtticResponse', context)

    def deleteItemFromRoomMessage(self, blob, doId, context):
        self.__refuse('deleteItemFromRoomResponse', context)

    def moveWallpaperFromAtticMessage(self, index, room, context):
        self.__refuse('moveWallpaperFromAtticResponse', context)

    def deleteWallpaperFromAtticMessage(self, blob, index, context):
        self.__refuse('deleteWallpaperFromAtticResponse', context)

    def moveWindowToAtticMessage(self, slot, context):
        self.__refuse('moveWindowToAtticResponse', context)

    def moveWindowFromAtticMessage(self, index, slot, context):
        self.__refuse('moveWindowFromAtticResponse', context)

    def moveWindowMessage(self, fromSlot, toSlot, context):
        self.__refuse('moveWindowResponse', context)

    def deleteWindowFromAtticMessage(self, blob, index, context):
        self.__refuse('deleteWindowFromAtticResponse', context)

    def recoverDeletedItemMessage(self, blob, index, context):
        self.__refuse('recoverDeletedItemResponse', context)
