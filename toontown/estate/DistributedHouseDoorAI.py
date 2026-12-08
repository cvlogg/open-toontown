from direct.directnotify import DirectNotifyGlobal

from toontown.building.DistributedDoorAI import DistributedDoorAI


class DistributedHouseDoorAI(DistributedDoorAI):
    """
    A door on an estate house. The "block" a house door carries is the doId of
    its DistributedHouse, which is how the client finds the house model to hang
    the door on.
    """
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedHouseDoorAI')
