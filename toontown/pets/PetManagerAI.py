import random
import time

from direct.directnotify import DirectNotifyGlobal
from direct.showbase.PythonUtil import clampScalar

from toontown.pets import PetConstants, PetDNA, PetMood, PetTraits, PetTricks, PetUtil
from toontown.pets.PetNameGenerator import PetNameGenerator
from toontown.toonbase import TTLocalizer, ToontownGlobals

# The Pet Shop's Doodles change once a day. This offsets the day number so
# every server picks the same Doodles on the same day.
PET_SEED_SALT = 0x5D00D1E

# Smallest trait value we store. A trait of exactly 0 is treated as "not set"
# and gets re-rolled from the trait seed, so the best value for a trait where
# lower is better is this instead of 0.
MIN_TRAIT_VALUE = 0.0001


class PetManagerAI:
    """
    Doodles on the AI.

    A Doodle is a DistributedPet object in the database; its owner's
    setPetId points at it. It's loaded onto the state server (with its own
    doId) only while it's out somewhere, such as at its owner's estate. While
    it's out, its db fields are saved by the database state server as the AI
    sends updates, so nothing here has to write them back.
    """
    notify = DirectNotifyGlobal.directNotify.newCategory('PetManagerAI')

    def __init__(self, air):
        self.air = air
        # petId -> [callbacks] for pets being read from the database.
        self.loading = {}
        self.nameGenerator = None

    # The Pet Shop.
    def getAvailablePets(self, numDaysPetAvailable, numPetsPerDay):
        """
        Returns the seeds of the Doodles for sale today: numPetsPerDay new
        ones a day, each one staying in the shop for numDaysPetAvailable days.
        """
        today = int(time.time() // 86400)
        seeds = []
        for day in range(today - numDaysPetAvailable + 1, today + 1):
            rng = random.Random(day ^ PET_SEED_SALT)
            for i in range(numPetsPerDay):
                seed = rng.randrange(1, 0x7FFFFFFF - 0x100000)
                while seed in seeds:
                    seed = rng.randrange(1, 0x7FFFFFFF - 0x100000)
                seeds.append(seed)
        return seeds

    def getPetName(self, nameIndex):
        try:
            if not self.nameGenerator:
                self.nameGenerator = PetNameGenerator()
            name = self.nameGenerator.getName(nameIndex)
            if name:
                return name
        except Exception as e:
            self.notify.warning('Could not look up Doodle name %s: %s' % (nameIndex, e))
        return 'Doodle'

    def makePetFields(self, ownerId, name, traitSeed, safeZoneId, dna):
        """
        Every db field of a new Doodle, in the form the database wants.
        """
        head, ears, nose, tail, body, color, colorScale, eyes, gender = dna
        fields = {'setOwnerId': (ownerId,),
                  'setPetName': (name,),
                  'setTraitSeed': (traitSeed,),
                  'setSafeZone': (safeZoneId,),
                  'setHead': (head,),
                  'setEars': (ears,),
                  'setNose': (nose,),
                  'setTail': (tail,),
                  'setBodyTexture': (body,),
                  'setColor': (color,),
                  'setColorScale': (colorScale,),
                  'setEyeColor': (eyes,),
                  'setGender': (gender,),
                  'setLastSeenTimestamp': (int(time.time()),),
                  'setTrickAptitudes': ([0.0] * (len(PetTricks.Tricks) - 1),)}
        traits = PetTraits.PetTraits(traitSeed, safeZoneId)
        for traitName in PetTraits.getTraitNames():
            value = clampScalar(traits.getTraitValue(traitName), MIN_TRAIT_VALUE, 1.0)
            fields[self.getSetterName(traitName)] = (value,)
        for component in PetMood.PetMood.Components:
            fields[self.getSetterName(component)] = (0.0,)
        return fields

    @staticmethod
    def getSetterName(valueName):
        return 'set%s%s' % (valueName[0].upper(), valueName[1:])

    def createNewPetFromSeed(self, avId, seed, nameIndex=0, gender=0, safeZoneId=ToontownGlobals.ToontownCentral,
                             name=None, extraFields=None, callback=None):
        av = self.air.doId2do.get(avId)
        if not av:
            return

        seedName, dna, traitSeed = PetUtil.getPetInfoFromSeed(seed, safeZoneId)
        if name is None:
            name = self.getPetName(nameIndex)
        dna = list(dna)
        PetDNA.setGender(dna, gender % len(PetDNA.PetGenders))
        fields = self.makePetFields(avId, name, traitSeed, safeZoneId, dna)
        if extraFields:
            fields.update(extraFields)

        def petCreated(petId):
            if not petId:
                self.notify.warning('The database could not create a Doodle for %d.' % avId)
                if callback:
                    callback(0)
                return
            self.notify.info('Toon %d adopted Doodle %d (%s).' % (avId, petId, name))
            self.air.writeServerEvent('pet-adopted', avId, '%s|%s|%s' % (petId, seed, name))
            av = self.air.doId2do.get(avId)
            if av:
                av.b_setPetId(petId)
                estateMgr = getattr(self.air, 'estateMgr', None)
                if estateMgr and hasattr(estateMgr, 'addEstatePet'):
                    estateMgr.addEstatePet(avId)
            else:
                self.air.dbInterface.updateObject(self.air.dbId, avId, self.air.dclassesByName['DistributedToonAI'],
                                                  {'setPetId': (petId,)})
            if callback:
                callback(petId)

        self.air.dbInterface.createObject(self.air.dbId, self.air.dclassesByName['DistributedPetAI'], fields, petCreated)

    def deleteToonsPet(self, avId):
        av = self.air.doId2do.get(avId)
        if not av:
            return
        petId = av.getPetId()
        if not petId:
            return
        pet = self.air.doId2do.get(petId)
        if pet and not pet.isDeleted():
            pet.requestDelete()
        estateMgr = getattr(self.air, 'estateMgr', None)
        if estateMgr and hasattr(estateMgr, 'removeEstatePet'):
            estateMgr.removeEstatePet(petId)
        av.b_setPetId(0)
        self.air.writeServerEvent('pet-returned', avId, '%s' % petId)
        # The Doodle's database object is left where it is: nothing points
        # at it any more.

    # Loading Doodles out of the database.
    def queryPet(self, petId, callback):
        """
        Reads a Doodle's db fields. Calls callback(fields), with None if there
        is no such Doodle.
        """
        if not petId:
            callback(None)
            return

        if petId in self.loading:
            self.loading[petId].append(callback)
            return
        self.loading[petId] = [callback]

        def gotPet(dclass, fields):
            callbacks = self.loading.pop(petId, [])
            if dclass is None or not fields or dclass.getName() not in ('DistributedPet', 'DistributedPetAI'):
                self.notify.warning('Doodle %s is not in the database (%s).' % (petId, dclass.getName() if dclass else None))
                fields = None
            for cb in callbacks:
                cb(fields)

        self.air.dbInterface.queryObject(self.air.dbId, petId, gotPet)

    @staticmethod
    def applyFields(obj, fields):
        for fieldName, args in fields.items():
            setter = getattr(obj, fieldName, None)
            if setter is None:
                continue
            if not isinstance(args, (list, tuple)):
                args = (args,)
            if fieldName == 'setTrickAptitudes':
                setter(list(args[0]))
            else:
                setter(*args)

    def generatePet(self, petId, zoneId, callback=None):
        """
        Loads a Doodle from the database and puts it out in zoneId. Calls
        callback(pet) when done, with None if it couldn't be loaded.
        """
        from toontown.pets.DistributedPetAI import DistributedPetAI

        existing = self.air.doId2do.get(petId)
        if existing:
            if callback:
                callback(existing)
            return

        def gotFields(fields):
            if fields is None or petId in self.air.doId2do:
                if callback:
                    callback(self.air.doId2do.get(petId))
                return
            pet = DistributedPetAI(self.air)
            self.applyFields(pet, fields)
            pet.doNotDeallocateChannel = True
            pet.generateWithRequiredAndId(petId, self.air.districtId, zoneId)
            self.notify.info('Doodle %d (%s) is out in zone %d.' % (petId, pet.getPetName(), zoneId))
            if callback:
                callback(pet)

        self.queryPet(petId, gotFields)

    def generatePetProxy(self, petId, callback):
        """
        Loads a Doodle as a DistributedPetProxyAI (used for Doodle SOS in
        battle). Calls callback(proxy), with None on failure. The caller
        generates it.
        """
        from toontown.pets.DistributedPetProxyAI import DistributedPetProxyAI

        def gotFields(fields):
            if fields is None:
                callback(None)
                return
            proxy = DistributedPetProxyAI(self.air)
            self.applyFields(proxy, fields)
            proxy.doNotDeallocateChannel = True
            callback(proxy)

        self.queryPet(petId, gotFields)

    # Magic words.
    def getMaxedFields(self):
        """
        The db fields that make a Doodle as good as it can be: every trick
        learned to full aptitude, the best value of every trait, and every
        need (hunger, boredom...) at zero.
        """
        fields = {'setTrickAptitudes': ([1.0] * (len(PetTricks.Tricks) - 1),)}
        for traitName, distrib, hasWorth in PetTraits.PetTraits.TraitDescs:
            gMin, gMax = distrib.getGlobalMinMax()
            best = gMax if distrib.getHigherIsBetter() else gMin
            fields[self.getSetterName(traitName)] = (clampScalar(best, MIN_TRAIT_VALUE, 1.0),)
        for component in PetMood.PetMood.Components:
            fields[self.getSetterName(component)] = (0.0,)
        return fields

    def maxPet(self, petId):
        """
        Maxes a Doodle, whether it's out right now or only in the database.
        """
        fields = self.getMaxedFields()
        pet = self.air.doId2do.get(petId)
        if pet and hasattr(pet, 'traitList'):
            for fieldName, args in fields.items():
                if fieldName == 'setTrickAptitudes':
                    pet.b_setTrickAptitudes(list(args[0]))
                elif hasattr(pet, 'mood') and fieldName[3].lower() + fieldName[4:] in PetMood.PetMood.Components:
                    component = fieldName[3].lower() + fieldName[4:]
                    pet.mood.setComponent(component, args[0])
                    pet.sendUpdate(fieldName, list(args))
                else:
                    getattr(pet, 'b_' + fieldName)(*args)
            pet.traits = PetTraits.PetTraits(pet.traitSeed, pet.safeZone, traitValueList=pet.traitList)
            if hasattr(pet, 'mood') and hasattr(pet.mood, 'announceChange'):
                pet.mood.announceChange()
            return

        self.air.dbInterface.updateObject(self.air.dbId, petId, self.air.dclassesByName['DistributedPetAI'], fields)
