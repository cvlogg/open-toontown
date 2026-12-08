import random

from direct.directnotify import DirectNotifyGlobal

from toontown.fishing import FishGlobals
from toontown.fishing.FishBase import FishBase


class FishManagerAI:
    """Rolls fishing catches and pays out fish tanks.

    Fish go into the toon's tank when caught. They are added to the Fish Album
    (fishCollection) only when the tank is sold to a Fisherman, which is also
    when fishing trophies (and their laff boosts) are awarded.
    """
    notify = DirectNotifyGlobal.directNotify.newCategory('FishManagerAI')

    def __init__(self, air):
        self.air = air

    def __rollItemType(self):
        roll = random.random() * 100.0
        for cutoff in FishGlobals.SortedProbabilityCutoffs:
            if roll <= cutoff:
                return FishGlobals.ProbabilityDict[cutoff]
        return FishGlobals.BootItem

    def generateCatch(self, av, pondArea):
        """Returns (code, itemDesc1, itemDesc2, itemDesc3) for setMovie."""
        # Fishing quests (recover an item from the water) come first.
        if self.air.questManager:
            itemId = self.air.questManager.findItemInWater(av, pondArea)
            if itemId:
                return FishGlobals.QuestItem, itemId, 0, 0

        rodId = av.getFishingRod()
        itemType = self.__rollItemType()
        if itemType == FishGlobals.FishItem:
            try:
                success, genus, species, weight = FishGlobals.getRandomFishVitals(pondArea, rodId)
            except Exception:
                self.notify.warning('No fish table for pond area %s' % pondArea)
                success = 0
            if not success:
                return FishGlobals.BootItem, 0, 0, 0

            fish = FishBase(genus, species, weight)
            if len(av.fishTank) >= av.getMaxFishTank():
                return FishGlobals.OverTankLimit, 0, 0, 0

            # Compare with what the toon already has (album and tank) so the
            # client can show "New species!" / "New record!".
            result = av.fishCollection.getCollectResult(fish)
            if result == FishGlobals.COLLECT_NEW_ENTRY:
                if av.fishTank.hasFish(genus, species):
                    result = FishGlobals.COLLECT_NO_UPDATE
            elif result == FishGlobals.COLLECT_NEW_RECORD:
                if av.fishTank.hasBiggerFish(genus, species, weight):
                    result = FishGlobals.COLLECT_NO_UPDATE

            if not av.addFishToTank(fish):
                return FishGlobals.OverTankLimit, 0, 0, 0

            if result == FishGlobals.COLLECT_NEW_ENTRY:
                code = FishGlobals.FishItemNewEntry
            elif result == FishGlobals.COLLECT_NEW_RECORD:
                code = FishGlobals.FishItemNewRecord
            else:
                code = FishGlobals.FishItem
            return code, genus, species, weight

        if itemType == FishGlobals.JellybeanItem:
            amount = FishGlobals.Rod2JellybeanDict.get(rodId, 10)
            av.addMoney(amount)
            return FishGlobals.JellybeanItem, amount, 0, 0

        return FishGlobals.BootItem, 0, 0, 0

    def creditFishTank(self, av):
        """Sells everything in the toon's tank. Returns True if a new
        fishing trophy was earned."""
        value = av.fishTank.getTotalValue()
        for fish in av.fishTank.getFish():
            av.fishCollection.collectFish(fish)

        av.b_setFishCollection(*av.fishCollection.getNetLists())
        av.b_setFishTank([], [], [])
        if value > 0:
            av.addMoney(value)

        numTrophies = len(av.fishCollection) // FishGlobals.FISH_PER_BONUS
        curTrophies = len(av.getFishingTrophies())
        if numTrophies > curTrophies:
            # Each trophy is worth one extra laff point.
            av.b_setMaxHp(av.getMaxHp() + (numTrophies - curTrophies))
            av.toonUp(av.getMaxHp())
            av.b_setFishingTrophies(list(range(numTrophies)))
            return True

        return False
