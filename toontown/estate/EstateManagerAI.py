from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI
from panda3d.core import Filename
from panda3d.toontown import DNAStorage, loadDNAFileAI

from toontown.estate.DistributedEstateAI import DistributedEstateAI
from toontown.estate.DistributedHouseAI import DistributedHouseAI
from toontown.fishing.DistributedFishingPondAI import DistributedFishingPondAI
from toontown.toon import ToonDNA
from toontown.toonbase import ToontownGlobals

ESTATE_DNA_FILE = 'estate_1.dna'

# How long to wait for the database before building an estate with only the
# owner's house.
ACCOUNT_QUERY_TIMEOUT = 10.0


class EstateManagerAI(DistributedObjectAI):
    """
    Hands out estate zones and builds each estate the first time its owner
    goes home. An estate stays open while anyone is in it (on the grounds or
    in a house) and is torn down once the last Toon leaves.

    Estates are kept in memory only: houses are rebuilt from the owner's
    account each time the estate opens.
    """
    notify = DirectNotifyGlobal.directNotify.newCategory('EstateManagerAI')

    def __init__(self, air):
        DistributedObjectAI.__init__(self, air)
        # ownerId -> DistributedEstateAI. Other AI code reads this directly.
        self.estate = {}
        # ownerId -> [DistributedHouseAI] in house position order.
        self.houses = {}
        # ownerId -> estate zone.
        self.estateZone = {}
        # zoneId (grounds or a house interior) -> ownerId. Other AI code reads this directly.
        self.zone2owner = {}
        # ownerId -> other objects to delete with the estate (fishing ponds and spots).
        self.estateObjects = {}
        # ownerId -> set of avIds inside that estate.
        self.visitors = {}
        # avId -> ownerId of the estate they're in.
        self.av2owner = {}
        # ownerId -> avIds waiting for that estate to finish building.
        self.pending = {}
        # ownerId -> {petId: DistributedPetAI} for the household's Doodles.
        self.estatePets = {}
        self.estateDNA = None
        self.estateDNALoaded = False

    def delete(self):
        for ownerId in list(self.estate.keys()):
            self.closeEstate(ownerId)
        for ownerId in list(self.pending.keys()):
            taskMgr.remove(self.uniqueName('accountTimeout-%d' % ownerId))
        self.pending = {}
        self.ignoreAll()
        DistributedObjectAI.delete(self)

    # Queries other AI code makes.
    def getOwnerFromZone(self, zoneId):
        return self.zone2owner.get(zoneId, 0)

    def getEstateZones(self, ownerId):
        zones = []
        if ownerId in self.estateZone:
            zones.append(self.estateZone[ownerId])
        zones.extend(self.getEstateHouseZones(ownerId))
        return zones

    def getEstateHouseZones(self, ownerId):
        return [house.interiorZone for house in self.houses.get(ownerId, []) if house.interiorZone is not None]

    # Messages from clients.
    def getEstateZone(self, avId, name):
        senderId = self.air.getAvatarIdFromSender()
        if not senderId:
            return

        ownerId = avId or senderId
        if ownerId in self.estate:
            self.admit(senderId, ownerId)
            return

        if ownerId in self.pending:
            if senderId not in self.pending[ownerId]:
                self.pending[ownerId].append(senderId)
            return

        if ownerId != senderId:
            # Only the owner can open an estate. Their friends can visit once
            # they're home.
            self.sendUpdateToAvatarId(senderId, 'setEstateZone', [0, 0])
            return

        self.pending[ownerId] = [senderId]
        self.loadAccount(ownerId, self.air.getAccountIdFromSender())

    def exitEstate(self):
        self.removeVisitor(self.air.getAvatarIdFromSender())

    def removeFriend(self, ownerId, avId):
        # Visitors aren't kicked out when a friendship ends; they just won't
        # be able to come back.
        pass

    # Building an estate.
    def loadAccount(self, ownerId, accountId):
        """
        Looks up the owner's account so every Toon on it gets a house.
        """
        taskMgr.doMethodLater(ACCOUNT_QUERY_TIMEOUT, self.__accountTimeout, self.uniqueName('accountTimeout-%d' % ownerId),
                              extraArgs=[ownerId])
        if not accountId or not hasattr(self.air, 'dbInterface'):
            self.createEstate(ownerId, [ownerId], {})
            return

        def gotAccount(dclass, fields):
            if ownerId not in self.pending:
                return
            avSet = (fields or {}).get('ACCOUNT_AV_SET') or []
            if isinstance(avSet, tuple) and len(avSet) == 1 and isinstance(avSet[0], (list, tuple)):
                avSet = avSet[0]
            avSet = list(avSet)
            if ownerId not in avSet:
                # Shouldn't happen, but don't leave the owner without a house.
                self.notify.warning('Toon %d is not on account %d (%s); using it alone.' % (ownerId, accountId, avSet))
                avSet = [ownerId]
            self.loadNames(ownerId, avSet)

        self.air.dbInterface.queryObject(self.air.dbId, accountId, gotAccount)

    def loadNames(self, ownerId, avSet):
        names = {}
        genders = {}
        toQuery = [avId for avId in avSet if avId]
        for avId in list(toQuery):
            av = self.air.doId2do.get(avId)
            if av and hasattr(av, 'getName'):
                names[avId] = av.getName()
                if hasattr(av, 'dna'):
                    genders[avId] = av.dna.gender
                toQuery.remove(avId)

        if not toQuery:
            self.createEstate(ownerId, avSet, names, genders)
            return

        remaining = set(toQuery)

        def gotAvatar(avId, dclass, fields):
            if ownerId not in self.pending:
                return
            if fields and 'setName' in fields:
                names[avId] = fields['setName'][0]
            if fields and 'setDNAString' in fields:
                try:
                    genders[avId] = ToonDNA.ToonDNA(fields['setDNAString'][0]).gender
                except Exception:
                    pass
            remaining.discard(avId)
            if not remaining:
                self.createEstate(ownerId, avSet, names, genders)

        for avId in toQuery:
            self.air.dbInterface.queryObject(self.air.dbId, avId,
                                             lambda dclass, fields, avId=avId: gotAvatar(avId, dclass, fields))

    def __accountTimeout(self, ownerId):
        if ownerId in self.pending:
            self.notify.warning('Account lookup for %d timed out; opening the estate with just its owner.' % ownerId)
            self.createEstate(ownerId, [ownerId], {})

    def createEstate(self, ownerId, avSet, names, genders=None):
        genders = genders or {}
        taskMgr.remove(self.uniqueName('accountTimeout-%d' % ownerId))
        waiting = self.pending.pop(ownerId, [])
        if ownerId in self.estate:
            for avId in waiting:
                self.admit(avId, ownerId)
            return

        avSet = (list(avSet) + [0] * 6)[:6]
        owner = self.air.doId2do.get(ownerId)
        if owner and ownerId not in names:
            names[ownerId] = owner.getName()
        if owner and ownerId not in genders and hasattr(owner, 'dna'):
            genders[ownerId] = owner.dna.gender

        zoneId = self.air.allocateZone()
        self.estateZone[ownerId] = zoneId
        self.zone2owner[zoneId] = ownerId
        self.visitors[ownerId] = set()
        self.estateObjects[ownerId] = []

        estate = DistributedEstateAI(self.air, ownerId, avSet)
        estate.generateWithRequired(zoneId)
        self.estate[ownerId] = estate

        houses = []
        for housePos, avId in enumerate(avSet):
            house = DistributedHouseAI(self.air, housePos, avId, names.get(avId, '') if avId else '', housePos,
                                       gender=genders.get(avId, 'm'))
            house.generateWithRequired(zoneId)
            self.zone2owner[house.interiorZone] = ownerId
            houses.append(house)
            if avId:
                av = self.air.doId2do.get(avId)
                if av and hasattr(av, 'b_setHouseId'):
                    av.b_setHouseId(house.doId)
        self.houses[ownerId] = houses

        self.createFishing(ownerId, zoneId)
        self.loadEstatePets(ownerId, estate, zoneId, avSet)
        self.notify.info('Opened estate for %d in zone %d.' % (ownerId, zoneId))

        for avId in waiting:
            self.admit(avId, ownerId)

    def loadEstateDNA(self):
        if not self.estateDNALoaded:
            self.estateDNALoaded = True
            try:
                fileName = self.air.lookupDNAFileName(ESTATE_DNA_FILE)
                if fileName:
                    self.estateDNA = loadDNAFileAI(DNAStorage(), fileName)
            except Exception as e:
                self.notify.warning('Could not load %s, estates will have no fishing: %s' % (ESTATE_DNA_FILE, e))
                self.estateDNA = None
        return self.estateDNA

    def findPondGroups(self, dnaGroup):
        if 'fishing_pond' in dnaGroup.getName():
            return [dnaGroup]
        groups = []
        for i in range(dnaGroup.getNumChildren()):
            groups.extend(self.findPondGroups(dnaGroup.at(i)))
        return groups

    def createFishing(self, ownerId, zoneId):
        dnaData = self.loadEstateDNA()
        if not dnaData:
            return
        try:
            for pondGroup in self.findPondGroups(dnaData):
                pond = DistributedFishingPondAI(self.air)
                pond.setArea(ToontownGlobals.MyEstate)
                pond.generateWithRequired(zoneId)
                self.estateObjects[ownerId].append(pond)
                self.estateObjects[ownerId].extend(self.air.findFishingSpots(pondGroup, pond))
        except Exception as e:
            self.notify.warning('Could not set up fishing for estate %d: %s' % (ownerId, e))

    def loadEstatePets(self, ownerId, estate, zoneId, avSet):
        """
        Brings out the Doodle of every Toon in the household.
        """
        self.estatePets.setdefault(ownerId, {})
        if not getattr(simbase, 'wantPets', False) or not getattr(self.air, 'petMgr', None):
            return

        def petLoaded(pet):
            if pet is None:
                return
            if self.estate.get(ownerId) is not estate:
                # The estate closed while the Doodle was loading.
                if not pet.isDeleted():
                    pet.requestDelete()
                return
            self.estatePets[ownerId][pet.doId] = pet

        def spawn(petId):
            if petId and self.estate.get(ownerId) is estate and petId not in self.estatePets[ownerId]:
                self.air.petMgr.generatePet(petId, zoneId, petLoaded)

        for avId in avSet:
            if not avId:
                continue
            av = self.air.doId2do.get(avId)
            if av and hasattr(av, 'getPetId'):
                spawn(av.getPetId())
            elif hasattr(self.air, 'dbInterface'):
                def gotToon(dclass, fields, avId=avId):
                    petId = (fields or {}).get('setPetId', (0,))
                    spawn(petId[0] if isinstance(petId, (list, tuple)) else petId)

                self.air.dbInterface.queryObject(self.air.dbId, avId, gotToon)

    def addEstatePet(self, avId):
        """
        Brings out avId's Doodle if their household's estate is open, such as
        when a friend is still visiting it while they adopt one.
        """
        av = self.air.doId2do.get(avId)
        if not av or not av.getPetId():
            return
        for ownerId, houses in list(self.houses.items()):
            if any(house.avatarId == avId for house in houses):
                estate = self.estate.get(ownerId)
                zoneId = self.estateZone.get(ownerId)
                if estate and zoneId is not None:
                    self.loadEstatePets(ownerId, estate, zoneId, [avId])
                return

    def removeEstatePet(self, petId):
        for pets in self.estatePets.values():
            pets.pop(petId, None)

    def closeEstate(self, ownerId):
        estate = self.estate.pop(ownerId, None)
        for pet in list(self.estatePets.pop(ownerId, {}).values()):
            if not pet.isDeleted():
                pet.requestDelete()
        for obj in self.estateObjects.pop(ownerId, []):
            if not obj.isDeleted():
                obj.requestDelete()
        for house in self.houses.pop(ownerId, []):
            self.zone2owner.pop(house.interiorZone, None)
            house.requestDelete()
        if estate:
            estate.requestDelete()
        zoneId = self.estateZone.pop(ownerId, None)
        if zoneId is not None:
            self.zone2owner.pop(zoneId, None)
            self.air.deallocateZone(zoneId)
        for avId in self.visitors.pop(ownerId, set()):
            self.av2owner.pop(avId, None)
            self.ignore(self.air.getAvatarExitEvent(avId))
        self.notify.info('Closed estate for %d.' % ownerId)

    # Who's in which estate.
    def admit(self, avId, ownerId):
        oldOwnerId = self.av2owner.get(avId)
        if oldOwnerId != ownerId:
            if oldOwnerId is not None:
                # Teleporting from one estate straight to another never sends
                # exitEstate, since the client stays in the estate hood.
                self.removeVisitor(avId)
            self.av2owner[avId] = ownerId
            self.visitors[ownerId].add(avId)
            self.accept(self.air.getAvatarExitEvent(avId), self.removeVisitor, extraArgs=[avId])
            self.setToonInEstate(avId, ownerId)

        self.sendUpdateToAvatarId(avId, 'setEstateZone', [ownerId, self.estateZone[ownerId]])

    def setToonInEstate(self, avId, ownerId):
        """
        Lets the estate's Doodles notice the Toon (DistributedToonAI keeps a
        collision sphere for them while it's in an estate).
        """
        av = self.air.doId2do.get(avId)
        if not getattr(simbase, 'wantPets', False) or not av or not hasattr(av, 'enterEstate'):
            return
        try:
            if av.isInEstate():
                av.exitEstate()
            av.enterEstate(ownerId, self.estateZone[ownerId])
        except Exception as e:
            self.notify.warning('Could not put %d in estate %d for the Doodles: %s' % (avId, ownerId, e))

    def setToonOutOfEstate(self, avId):
        av = self.air.doId2do.get(avId)
        if not getattr(simbase, 'wantPets', False) or not av or not hasattr(av, 'isInEstate'):
            return
        try:
            if av.isInEstate():
                av.exitEstate()
        except Exception as e:
            self.notify.warning('Could not take %d out of their estate: %s' % (avId, e))

    def removeVisitor(self, avId):
        ownerId = self.av2owner.pop(avId, None)
        self.ignore(self.air.getAvatarExitEvent(avId))
        if ownerId is None:
            return
        self.setToonOutOfEstate(avId)
        visitors = self.visitors.get(ownerId)
        if visitors is not None:
            visitors.discard(avId)
            if not visitors:
                self.closeEstate(ownerId)
