##################################################
# The Toontown Offline Magic Word Manager
##################################################
# Author: Benjamin Frisby
# Copyright: Copyright 2020, Toontown Offline
# Credits: Benjamin Frisby, John Cote, Ruby Lord, Frank, Nick, Little Cat, Ooowoo
# License: MIT
# Version: 1.0.0
# Email: belloqzafarian@gmail.com
##################################################

import collections, types

from direct.distributed.ClockDelta import *
from direct.interval.IntervalGlobal import *
from direct.showbase.DirectObject import DirectObject
from direct.showbase.PythonUtil import *

from panda3d.otp import NametagGroup, WhisperPopup

from otp.otpbase import OTPLocalizer
from otp.otpbase import OTPGlobals
from otp.otpbase.PythonUtil import *

from . import MagicWordConfig
import time, random, re, json

magicWordIndex = collections.OrderedDict()


class MagicWord(DirectObject):
    notify = DirectNotifyGlobal.directNotify.newCategory('MagicWord')

    # Whether this Magic word should be considered "hidden"
    # If your Toontown source has a page for Magic Words in the Sthickerbook, this will be useful for that
    hidden = False

    # Whether this Magic Word is an administrative command or not
    # Good for config settings where you want to disable cheaty Magic Words, but still want moderation ones
    administrative = False

    # List of names that will also invoke this word - a setHP magic word might have "hp", for example
    # A Magic Word will always be callable with its class name, so you don't have to put that in the aliases
    aliases = None

    # Description of the Magic Word
    # If your Toontown source has a page for Magic Words in the Sthickerbook, this will be useful for that
    desc = MagicWordConfig.MAGIC_WORD_DEFAULT_DESC

    # Advanced description that gives the user a lot more information than normal
    # If your Toontown source has a page for Magic Words in the Sthickerbook, this will be useful for that
    advancedDesc = MagicWordConfig.MAGIC_WORD_DEFAULT_ADV_DESC

    # Default example with for commands with no arguments set
    # If your Toontown source has a page for Magic Words in the Sthickerbook, this will be useful for that
    example = ""

    # The minimum access level required to use this Magic Word
    accessLevel = 'MODERATOR'

    # A restriction on the Magic Word which sets what kind or set of Distributed Objects it can be used on
    # By default, a Magic Word can affect everyone
    affectRange = [MagicWordConfig.AFFECT_SELF, MagicWordConfig.AFFECT_OTHER, MagicWordConfig.AFFECT_BOTH]

    # Where the magic word will be executed -- EXEC_LOC_CLIENT or EXEC_LOC_SERVER
    execLocation = MagicWordConfig.EXEC_LOC_INVALID

    # List of all arguments for this word, with the format [(type, isRequired), (type, isRequired)...]
    # If the parameter is not required, you must provide a default argument: (type, False, default)
    arguments = None

    def __init__(self):
        if self.__class__.__name__ != "MagicWord":
            self.aliases = self.aliases if self.aliases is not None else []
            self.aliases.insert(0, self.__class__.__name__)
            self.aliases = [x.lower() for x in self.aliases]
            self.arguments = self.arguments if self.arguments is not None else []

            if len(self.arguments) > 0:
                for arg in self.arguments:
                    argInfo = ""
                    if not arg[MagicWordConfig.ARGUMENT_REQUIRED]:
                        argInfo += "(default: {0})".format(arg[MagicWordConfig.ARGUMENT_DEFAULT])
                    self.example += "[{0}{1}] ".format(arg[MagicWordConfig.ARGUMENT_NAME], argInfo)

            self.__register()

    def __register(self):
        for wordName in self.aliases:
            if wordName in magicWordIndex:
                self.notify.error('Duplicate Magic Word name or alias detected! Invalid name: {}'. format(wordName))
            magicWordIndex[wordName] = {'class': self,
                                        'classname': self.__class__.__name__,
                                        'hidden': self.hidden,
                                        'administrative': self.administrative,
                                        'aliases': self.aliases,
                                        'desc': self.desc,
                                        'advancedDesc': self.advancedDesc,
                                        'example': self.example,
                                        'execLocation': self.execLocation,
                                        'access': self.accessLevel,
                                        'affectRange': self.affectRange,
                                        'args': self.arguments}

    def loadWord(self, air=None, cr=None, invokerId=None, targets=None, args=None):
        self.air = air
        self.cr = cr
        self.invokerId = invokerId
        self.targets = targets
        self.args = args

    def executeWord(self):
        executedWord = None
        validTargets = len(self.targets)
        for avId in self.targets:
            invoker = None
            toon = None
            if self.air:
                invoker = self.air.doId2do.get(self.invokerId)
                toon = self.air.doId2do.get(avId)
            elif self.cr:
                invoker = self.cr.doId2do.get(self.invokerId)
                toon = self.cr.doId2do.get(avId)
            if hasattr(toon, "getName"):
                name = toon.getName()
            else:
                name = avId

            if not self.validateTarget(toon):
                if len(self.targets) > 1:
                    validTargets -= 1
                    continue
                return "{} is not a valid target!".format(name)

            # TODO: Should we implement locking?
            # if toon.getLocked() and not self.administrative:
            #     if len(self.targets) > 1:
            #         validTargets -= 1
            #         continue
            #     return "{} is currently locked. You can only use administrative commands on them.".format(name)

            if invoker.getAccessLevel() <= toon.getAccessLevel() and toon != invoker:
                if len(self.targets) > 1:
                    validTargets -= 1
                    continue
                targetAccess = OTPGlobals.AccessLevelDebug2Name.get(OTPGlobals.AccessLevelInt2Name.get(toon.getAccessLevel()))
                invokerAccess = OTPGlobals.AccessLevelDebug2Name.get(OTPGlobals.AccessLevelInt2Name.get(invoker.getAccessLevel()))
                return "You don't have a high enough Access Level to target {0}! Their Access Level: {1}. Your Access Level: {2}.".format(name, targetAccess, invokerAccess)

            if self.execLocation == MagicWordConfig.EXEC_LOC_CLIENT:
                self.args = json.loads(self.args)

            executedWord = self.handleWord(invoker, avId, toon, *self.args)
        # If you're only using the Magic Word on one person and there is a response, return that response
        if executedWord and len(self.targets) == 1:
            return executedWord
        # If the amount of targets is higher than one...
        elif validTargets > 0:
            # And it's only 1, and that's yourself, return None
            if validTargets == 1 and self.invokerId in self.targets:
                return None
            # Otherwise, state how many targets you executed it on
            return "Magic Word successfully executed on %s target(s)." % validTargets
        else:
            return "Magic Word unable to execute on any targets."

    def validateTarget(self, target):
        if self.air:
            from toontown.toon.DistributedToonAI import DistributedToonAI
            return isinstance(target, DistributedToonAI)
        elif self.cr:
            from toontown.toon.DistributedToon import DistributedToon
            return isinstance(target, DistributedToon)
        return False

    def handleWord(self, invoker, avId, toon, *args):
        raise NotImplementedError

class SetHP(MagicWord):
    aliases = ["hp", "setlaff", "laff"]
    desc = "Sets the target's current laff."
    advancedDesc = "This Magic Word will change the current amount of laff points the target has to whichever " \
                   "value you specify. You are only allowed to specify a value between -1 and the target's maximum " \
                   "laff points. If you specify a value less than 1, the target will instantly go sad unless they " \
                   "are in Immortal Mode."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    arguments = [("hp", int, True)]

    def handleWord(self, invoker, avId, toon, *args):
        hp = args[0]

        if not -1 <= hp <= toon.getMaxHp():
            return "Can't set {0}'s laff to {1}! Specify a value between -1 and {0}'s max laff ({2}).".format(
                toon.getName(), hp, toon.getMaxHp())

        if hp <= 0 and toon.immortalMode:
            return "Can't set {0}'s laff to {1} because they are in Immortal Mode!".format(toon.getName(), hp)

        toon.b_setHp(hp)
        return "{}'s laff has been set to {}.".format(toon.getName(), hp)

class SetMaxHP(MagicWord):
    aliases = ["maxhp", "setmaxlaff", "maxlaff"]
    desc = "Sets the target's max laff."
    advancedDesc = "This Magic Word will change the maximum amount of laff points the target has to whichever value " \
                   "you specify. You are only allowed to specify a value between 15 and 137 laff points."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    arguments = [("maxhp", int, True)]

    def handleWord(self, invoker, avId, toon, *args):
        maxhp = args[0]

        if not 15 <= maxhp <= 137:
            return "Can't set {}'s max laff to {}! Specify a value between 15 and 137.".format(toon.getName(), maxhp)

        toon.b_setMaxHp(maxhp)
        toon.toonUp(maxhp)
        return "{}'s max laff has been set to {}.".format(toon.getName(), maxhp)

class ToggleOobe(MagicWord):
    aliases = ["oobe"]
    desc = "Toggles the out of body experience mode, which lets you move the camera freely."
    advancedDesc = "This Magic Word will toggle what is known as 'Out Of Body Experience' Mode, hence the name " \
                   "'Oobe'. When this mode is active, you are able to move the camera around with your mouse- " \
                   "though your camera will still follow your Toon."
    execLocation = MagicWordConfig.EXEC_LOC_CLIENT

    def handleWord(self, invoker, avId, toon, *args):
        base.oobe()
        return "Oobe mode has been toggled."

class Injector(MagicWord):
    aliases = ["in"]
    desc = "Opens the Python Injector window."
    advancedDesc = "This Magic Word opens a separate desktop window, outside the game window, where you can type " \
                   "Python and run it inside your own client. base, render, localAvatar and cr are predefined, " \
                   "variables persist between runs, and errors are shown as tracebacks in the window. " \
                   "If the window is already open, it is brought to the front."
    execLocation = MagicWordConfig.EXEC_LOC_CLIENT
    accessLevel = 'ADMIN'
    administrative = True
    affectRange = [MagicWordConfig.AFFECT_SELF]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.spellbook.CodeInjectorWindow import openInjector
        return openInjector()

class ToggleRun(MagicWord):
    aliases = ["run"]
    desc = "Toggles run mode, which gives you a faster running speed."
    advancedDesc = "This Magic Word will toggle Run Mode. When this mode is active, the target can run around at a " \
                   "very fast speed."
    execLocation = MagicWordConfig.EXEC_LOC_CLIENT

    def handleWord(self, invoker, avId, toon, *args):
        from direct.showbase.InputStateGlobal import inputState
        inputState.set('debugRunning', not inputState.isSet('debugRunning'))
        return "Run mode has been toggled."

class MaxToon(MagicWord):
    aliases = ["max", "idkfa"]
    desc = "Maxes your target toon."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'

    def handleWord(self, invoker, avId, toon, *args):
        maxOutToon(toon)
        return f"Successfully maxed {toon.getName()}!"


def maxOutToon(toon):
    """Everything ~max does. Also used by the Lucky Lou SOS card."""
    from toontown.toonbase import ToontownGlobals
    from toontown.quest import Quests
    from toontown.suit import SuitDNA
    from toontown.coghq import CogDisguiseGlobals

    # TODO: Handle this better, like giving out all awards, set the quest tier, stuff like that.
    # This is mainly copied from Anesidora just so I can better work on things.
    toon.b_setTrackAccess([1, 1, 1, 1, 1, 1, 1])

    toon.b_setMaxCarry(ToontownGlobals.MaxCarryLimit)
    toon.b_setQuestCarryLimit(ToontownGlobals.MaxQuestCarryLimit)

    toon.experience.maxOutExp()
    toon.d_setExperience(toon.experience.makeNetString())

    toon.inventory.maxOutInv()
    toon.d_setInventory(toon.inventory.makeNetString())

    toon.b_setMaxHp(ToontownGlobals.MaxHpLimit)
    toon.b_setHp(ToontownGlobals.MaxHpLimit)

    toon.b_setMaxMoney(250)
    toon.b_setMoney(toon.maxMoney)
    toon.b_setBankMoney(toon.maxBankMoney)

    toon.b_setQuests([])
    toon.b_setQuestCarryLimit(ToontownGlobals.MaxQuestCarryLimit)
    toon.b_setRewardHistory(Quests.LOOPING_FINAL_TIER, [])

    toon.b_setCogParts([*CogDisguiseGlobals.PartsPerSuitBitmasks])
    toon.b_setCogTypes([SuitDNA.suitsPerDept - 1] * 4)
    toon.b_setCogLevels([ToontownGlobals.MaxCogSuitLevel] * 4)

    
class Inventory(MagicWord):
    # by default restock the inventory
    aliases = ['gags', 'inv']
    desc = 'This allows you to modify your inventory in various ways.'
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    arguments = [("command", str, False, ''), ("track", str, False, ""), ("level", int, False, 0), ("amount", int, False, 0)]
    def handleWord(self, invoker, avId, toon, *args):
        command = args[0]
        # the list of words that can be used to restock the inventory
        restockInvWords = ['restock', 'max', 'all', '', 'fill']
        # the list of words that can be used to empty the inventory
        emptyInvWords = ['empty', 'zero', 'null', 'clear', 'none', 'reset']
        if command in restockInvWords:
            toon.inventory.maxOutInv()
            toon.d_setInventory(toon.inventory.makeNetString())
            return ("Maxing out inventory for " + toon.getName() + ".")
        if command in emptyInvWords:
            toon.inventory.zeroInv()
            toon.d_setInventory(toon.inventory.makeNetString())
            return ("Zeroing inventory for " + toon.getName() + ".")

class MaxGags(MagicWord):
    aliases = ["gagcheat", "godgags"]
    desc = "Gag cheat mode: hold 99 of every gag, gags never miss, and every gag does 255 damage to Cogs."
    advancedDesc = "Toggles gag cheat mode for the target. While it is on, the target can hold 99 of each gag " \
                   "(the gag pouch size is ignored), their gags always hit, and every attack gag does 255 damage " \
                   "to Cogs. Turning it on (or running it again with 'fill') fills every unlocked gag to 99. " \
                   "Use 'on', 'off', 'fill' or leave it empty to toggle. The mode resets when the toon logs out " \
                   "unless 'gag-cheat-mode #t' is set in the AI config."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    arguments = [("mode", str, False, "")]

    def handleWord(self, invoker, avId, toon, *args):
        mode = args[0].lower()
        if mode in ("on", "1", "true"):
            enable = True
        elif mode in ("off", "0", "false"):
            enable = False
        elif mode in ("fill", "restock", "refill"):
            enable = True
        elif mode == "":
            enable = not toon.gagCheatMode
        else:
            return "Unknown option '{}'. Use on, off, fill, or nothing to toggle.".format(args[0])

        toon.setGagCheatMode(enable)
        if not enable:
            return "Gag cheat mode is off for {}. Gags they already hold are kept.".format(toon.getName())

        toon.inventory.fillForGagCheat()
        toon.d_setInventory(toon.inventory.makeNetString())
        return "Gag cheat mode is on for {}: 99 of every unlocked gag, no misses, 255 damage.".format(toon.getName())

class KillSOS(MagicWord):
    aliases = ["knockoutsos", "deathsos", "sadsos"]
    desc = "Gives the target the Sir Sadsalot SOS card, which makes the toon who calls it go sad."
    advancedDesc = "Adds the given number of calls (default 1, max 100) of the Sir Sadsalot knockout SOS card " \
                   "to the target's SOS cards. In battle, calling it drops the caller's laff to 0 and they go sad " \
                   "like any other battle loss (gags are lost and they are sent back to the playground). It does " \
                   "nothing to a toon with ~immortal on. The card is never given out as a reward."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    arguments = [("amount", int, False, 1)]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.toon import NPCToons
        amount = args[0]
        if amount < 1 or amount > toon.maxCallsPerNPC:
            return "Amount must be between 1 and {}.".format(toon.maxCallsPerNPC)
        npcId = NPCToons.KILL_TOON_NPC_ID
        if not toon.attemptAddNPCFriend(npcId, amount):
            return "{}'s SOS cards are full ({} different cards). Use some up first.".format(
                toon.getName(), toon.getMaxNPCFriends())
        return "Gave {} {} call(s) of the {} knockout SOS card. Call it from SOS in battle.".format(
            toon.getName(), toon.NPCFriendsDict.get(npcId, amount), NPCToons.getNPCName(npcId))

class DeleteSOS(MagicWord):
    aliases = ["poofsos", "deletetoonsos"]
    desc = "Gives the target the Professor Poof SOS card, which DELETES the toon who calls it."
    advancedDesc = "Adds the given number of calls (default 1, max 100) of the Professor Poof delete-toon SOS card " \
                   "to the target's SOS cards. In battle, calling it makes the caller go sad, then sends them to " \
                   "Pick-A-Toon and deletes that toon for good, leaving a 'Make A Toon' slot. The card is never " \
                   "given out as a reward."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    arguments = [("amount", int, False, 1)]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.toon import NPCToons
        amount = args[0]
        if amount < 1 or amount > toon.maxCallsPerNPC:
            return "Amount must be between 1 and {}.".format(toon.maxCallsPerNPC)
        npcId = NPCToons.DELETE_TOON_NPC_ID
        if not toon.attemptAddNPCFriend(npcId, amount):
            return "{}'s SOS cards are full ({} different cards). Use some up first.".format(
                toon.getName(), toon.getMaxNPCFriends())
        return "Gave {} {} call(s) of the {} delete-toon SOS card. WARNING: calling it deletes the toon for good.".format(
            toon.getName(), toon.NPCFriendsDict.get(npcId, amount), NPCToons.getNPCName(npcId))

class BaitSOS(MagicWord):
    aliases = ["baitandswitchsos", "luckysos"]
    desc = "Gives the target the Lucky Lou SOS card: it maxes the caller, then DELETES that toon in the playground."
    advancedDesc = "Adds the given number of calls (default 1, max 100) of the Lucky Lou bait-and-switch SOS card " \
                   "to the target's SOS cards. In battle, calling it maxes the caller like ~max and gives 99 of every " \
                   "gag (~maxGags mode). A few seconds after the toon is next walking around a playground, Lucky Lou " \
                   "teleports in, says gotcha, and the toon is sent to Pick-A-Toon and deleted for good. The card is " \
                   "never given out as a reward."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    arguments = [("amount", int, False, 1)]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.toon import NPCToons
        amount = args[0]
        if amount < 1 or amount > toon.maxCallsPerNPC:
            return "Amount must be between 1 and {}.".format(toon.maxCallsPerNPC)
        npcId = NPCToons.BAIT_AND_SWITCH_NPC_ID
        if not toon.attemptAddNPCFriend(npcId, amount):
            return "{}'s SOS cards are full ({} different cards). Use some up first.".format(
                toon.getName(), toon.getMaxNPCFriends())
        return "Gave {} {} call(s) of the {} bait-and-switch SOS card. WARNING: the toon gets deleted afterwards.".format(
            toon.getName(), toon.NPCFriendsDict.get(npcId, amount), NPCToons.getNPCName(npcId))

class MaxDoodle(MagicWord):
    aliases = ["maxpet", "maxdoodles", "maxpets"]
    desc = "Maxes the target's Doodle: every trick at full aptitude, best traits, and a perfectly content mood."
    advancedDesc = "Teaches the target toon every Doodle trick phrase, then sets their Doodle's trick aptitudes " \
                   "to 100%, every trait to its best possible value, and every need (hunger, boredom, " \
                   "loneliness...) to zero. If the toon has no Doodle yet, a random one is adopted for free " \
                   "first. Works whether the Doodle is out at the estate or not."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    arguments = []

    def handleWord(self, invoker, avId, toon, *args):
        if not getattr(simbase, 'wantPets', False) or not getattr(simbase.air, 'petMgr', None):
            return "Doodles are turned off on this server (want-pets)."

        from toontown.pets import PetTricks
        from toontown.hood import ZoneUtil
        petMgr = simbase.air.petMgr

        # Every trick phrase for the SpeedChat Doodle menu.
        phrases = list(toon.getPetTrickPhrases())
        for trickId in PetTricks.ScId2trickId.values():
            if int(trickId) not in phrases:
                phrases.append(int(trickId))
        toon.b_setPetTrickPhrases(sorted(phrases))

        petId = toon.getPetId()
        if petId:
            petMgr.maxPet(petId)
            return "Maxed {}'s Doodle: all tricks at 100%, best traits, content mood, and every trick phrase.".format(
                toon.getName())

        from toontown.pets import PetConstants
        from toontown.toonbase import ToontownGlobals
        safeZoneId = ZoneUtil.getCanonicalSafeZoneId(toon.zoneId)
        if safeZoneId not in PetConstants.ZoneToCostRange:
            safeZoneId = ToontownGlobals.ToontownCentral
        seed = random.randrange(1, 0x7FFFFFFF - 0x100000)
        toonName = toon.getName()

        from toontown.pets import PetUtil
        petName = PetUtil.getPetInfoFromSeed(seed, safeZoneId)[0]
        petMgr.createNewPetFromSeed(toon.doId, seed, gender=random.randint(0, 1), safeZoneId=safeZoneId,
                                    name=petName, extraFields=petMgr.getMaxedFields())
        return "{} had no Doodle, so they adopted a free one, already maxed (all tricks, best traits, " \
               "content mood). Go to the estate to see it.".format(toonName)

class SetPinkSlips(MagicWord):
    # this command gives the target toon the specified amount of pink slips
    # default is 255
    aliases = ["pinkslips", "fires", 'setfires']
    desc = "Gives the target toon the specified amount of pink slips."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    arguments = [("amount", int, False, 255)]

    def handleWord(self, invoker, avId, toon, *args):
        toon.b_setPinkSlips(args[0])
        return f"Gave {toon.getName()} {args[0]} pink slips!" 
    
class AbortMinigame(MagicWord):
    aliases = ["exitgame", "exitminigame", "quitgame", "quitminigame", "skipgame", "skipminigame"]
    desc = "Aborts an ongoing minigame."
    execLocation = MagicWordConfig.EXEC_LOC_CLIENT
    arguments = []

    def handleWord(self, invoker, avId, toon, *args):
        messenger.send("minigameAbort")
        return "Requested minigame abort."  

class SkipMiniGolfHole(MagicWord):
    aliases = ["skipgolfhole", "skipgolf", "skiphole"]
    desc = "Skips the current golf hole."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    arguments = []

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.golf.DistributedGolfCourseAI import DistributedGolfCourseAI
        course = None
        for do in simbase.air.doId2do.values(): # For all doids, check whether it's a golf course, then check if our target is part of it.
            if isinstance(do, DistributedGolfCourseAI):
                if invoker.doId in do.avIdList:
                    course = do
                    break
        if not course:
            return "You aren't in a golf course!"

        if course.isPlayingLastHole(): # If the Toon is on the final hole, calling holeOver() will softlock, so instead we move onto the reward screen.
            course.demand('WaitReward')
        else:
            course.holeOver()

        return "Skipped the current hole."
    
class AbortGolfCourse(MagicWord):
    aliases = ["abortminigolf", "abortgolf", "abortcourse", "leavegolf", "leavecourse"]
    desc = "Aborts the current golf course."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    arguments = []

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.golf.DistributedGolfCourseAI import DistributedGolfCourseAI
        course = None
        for do in simbase.air.doId2do.values(): # For all doids, check whether it's a golf course, then check if our target is part of it.
            if isinstance(do, DistributedGolfCourseAI):
                if invoker.doId in do.avIdList:
                    course = do
                    break
        if not course:
            return "You aren't in a golf course!"
        
        course.setCourseAbort()

        return "Aborted golf course."

class Minigame(MagicWord):
    aliases = ["mg"]
    desc = "Teleport to or request the next trolley minigame."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    arguments = [("command", str, True), ("minigame", str, False, ''), ("difficulty", float, False, 0)]

    def handleWord(self, invoker, avId, toon, *args):
        command = args[0]
        minigame = args[1]
        difficulty = args[2]

        from toontown.toonbase import ToontownGlobals
        from toontown.hood import ZoneUtil
        from toontown.minigame import MinigameCreatorAI
        if command in ToontownGlobals.MinigameNames:
            # Shortcut
            minigame = args[0]
            try:
                difficulty = float(args[2])
            except ValueError:
                difficulty = 0
            
            if toon.zoneId in MinigameCreatorAI.MinigameZoneRefs:
                # Already in minigame zone, assume request
                command = "request"
            elif toon.zoneId == ZoneUtil.getSafeZoneId(toon.zoneId):
                # Assume teleport
                command = "teleport"
            else:
                # Request by default
                command = "request"
        
        isTeleport = command in ('teleport', 'tp')
        isRequest = command in ('request', 'next')

        mgId = None
        mgDiff = None if difficulty == 0 else difficulty
        mgKeep = None
        mgSzId = ZoneUtil.getSafeZoneId(toon.zoneId) if isTeleport else None

        if not any ((isTeleport, isRequest)):
            return f"Unknown command or minigame \"{command}\".  Valid commands: \"teleport\", \"request\", or a minigame to automatically teleport or request"

        try:
            mgId = int(minigame)
            if mgId not in ToontownGlobals.MinigameIDs:
                return f"Unknown minigame ID {mgId}."
        except:
            if minigame not in ToontownGlobals.MinigameNames:
                return f"Unknown minigame name \"{minigame}\"."
            mgId = ToontownGlobals.MinigameNames.get(minigame)

        if any((isTeleport, isRequest)):
            if isTeleport:
                if ZoneUtil.isDynamicZone(toon.zoneId) or not toon.zoneId == mgSzId:
                    return "Target needs to be in a playground to teleport to a minigame."
                mgSzId = ToontownGlobals.ToontownCentral if ZoneUtil.isWelcomeValley(mgSzId) else mgSzId
            MinigameCreatorAI.RequestMinigame[avId] = (mgId, mgKeep, mgDiff, mgSzId)
            if isTeleport:
                try:
                    result = MinigameCreatorAI.createMinigame(self.air, [avId], mgSzId)
                except:
                    return f"Unable to create \"{minigame}\" minigame"
        
                minigameZone = result['minigameZone']
                retStr =  f"Teleporting {toon.getName()} to minigame \"{minigame}\""
                if mgDiff:
                    retStr += f" with difficulty {mgDiff}"
                return retStr + "...", avId, ["minigame", "minigame", "", mgSzId, minigameZone, 0]

            # isRequest
            retStr = f"Successfully requested minigame \"{minigame}\""
            if mgDiff:
                retStr += f" with difficulty {mgDiff}"
            return retStr + "."
        
        return f"Unknown command or minigame \"{command}\".  Valid commands: \"teleport\", \"request\", or a minigame to automatically teleport or request"

class Quests(MagicWord):
    aliases = ["quest", "tasks", "task", "toontasks"]
    desc = "Quest manupliation"
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    arguments = [("command", str, True), ("index", int, False, -1)]

    def handleWord(self, invoker, avId, toon, *args):
        command = args[0]
        index = args[1]
        """
        Commands:
        - "finish": Finish a task (sets the progress to 1000), finishes all by default
        """
        if command == "finish":
            if index == -1:
                self.air.questManager.completeAllQuestsMagically(toon)
                return "Finished all quests."
            else:
                if self.air.questManager.completeQuestMagically(toon, index):
                    return f"Finished quest {index}."
                return f"Quest {index} not found.  (Hint: Quest indexes start at 0)"
        else:
            return "Valid commands: \"finish\""

class Factory(MagicWord):
    desc = "Quickly start a Sellbot Factory."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    arguments = [('sideEnterace', int, False, 0)]

    def handleWord(self, invoker, avId, toon, *args):
        if not hasattr(self.air, "factoryMgr"):
            return "No factory manager."
        
        from toontown.toonbase import ToontownGlobals
        zoneId = self.air.factoryMgr.createFactory(ToontownGlobals.SellbotFactoryInt, 1 if args[0] > 0 else 0, [avId])
        return "Created factory, teleporting...", avId, ["cogHQLoader", "factoryInterior", "", ToontownGlobals.SellbotHQ, zoneId, 0]

class BossBattle(MagicWord):
    aliases = ["boss"]
    desc = "Create a new or manupliate the current boss battle."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    arguments = [("command", str, True), ("type", str, False, ""), ("start", int, False, 1)]

    def handleWord(self, invoker, avId, toon, *args):
        command = args[0].lower()
        type = args[1].lower()
        start = args[2]

        """
        Commands:
          - create [type] [start: 1]: Creates a boss and teleports to it.
          - start: Starts/Restarts the battle from the beginning.
          - stop: Stops the battle by going to the Frolic state.
          - skip: Skips the boss to the next state (needs getNextState to be implemented).
          - final: Skips the boss to the final round.
          - kill: Skips the boss to the Victory state.
        """

        # create command shortcut:
        if command in ("vp", "cfo", "cj", "ceo"):
            type = command
            command = "create"
            try:
                start = int(args[1])
            except ValueError:
                start = 1
        
        from toontown.suit.DistributedBossCogAI import AllBossCogs
        boss = None
        for bc in AllBossCogs:
            if bc.isToonKnown(invoker.doId):
                boss = bc
                break

        if command == "create":
            if boss:
                return "You're already in a boss battle.  Please finish this one."
            if type == "vp":
                from toontown.suit.DistributedSellbotBossAI import DistributedSellbotBossAI
                boss = DistributedSellbotBossAI(self.air)
            elif type == "cfo":
                from toontown.suit.DistributedCashbotBossAI import DistributedCashbotBossAI
                boss = DistributedCashbotBossAI(self.air)
            elif type == "cj":
                from toontown.suit.DistributedLawbotBossAI import DistributedLawbotBossAI
                boss = DistributedLawbotBossAI(self.air)
            elif type == "ceo":
                from toontown.suit.DistributedBossbotBossAI import DistributedBossbotBossAI
                boss = DistributedBossbotBossAI(self.air)
            else:
                return f"Unknown boss type: \"{type}\""
            
            zoneId = self.air.allocateZone()
            boss.generateWithRequired(zoneId)
            if start:
                boss.addToon(avId)
                boss.b_setState('WaitForToons')
            else:
                boss.b_setState('Frolic')
            
            self.acceptOnce(boss.uniqueName('BossDone'), self.__destroyBoss, extraArgs=[boss])

            respText = f"Created {type.upper()} boss battle"
            if not start:
                respText += " in Frolic state"

            return respText + ", teleporting...", toon.doId, ["cogHQLoader", "cogHQBossBattle", "movie" if start else "teleportIn", boss.getHoodId(), boss.zoneId, 0]
        
        elif command == "list":
            # List all the ongoing boss battles.
            dept2name = {'c': 'ceo',
                         'l': 'cj',
                         'm': 'cfo',
                         's': 'vp'}
            name2dept = invertDict(dept2name)

            if not AllBossCogs:
                return "No ongoing boss battles."
                
            respText = "\nBoss Battles:"

            if type:
                # Filter by boss type
                dept = name2dept.get(type)
                if not dept:
                    return f"Can't filter by unknown type \"{type.upper()}\""
                bossBattles = (boss for boss in AllBossCogs if boss.dept == dept)
            else:
                bossBattles = AllBossCogs

            for boss in bossBattles:
                index = AllBossCogs.index(boss)
                respText += f"\n - #{index}: {dept2name.get(boss.dept, '???').upper()}, {boss.zoneId}, {boss.state}, {len(boss.involvedToons)}"
            return respText
        
        elif command == "join":
            # Join an ongoing boss battle.
            if boss:
                return "You're already in a boss battle.  Please finish this one."
            try:
                index = int(type)
            except ValueError:
                return "Boss index not an integer!"
            
            if index not in range(len(AllBossCogs)):
                return "Index out of range!"
            
            boss = AllBossCogs[index]
            return "Teleporting to boss battle...", toon.doId, ["cogHQLoader", "cogHQBossBattle", "", boss.getHoodId(), boss.zoneId, 0]


        # The following commands needs the invoker to be in a boss battle.
        if not boss:
            return "You ain't in a boss battle!  Use the \"create\" command to create a boss battle."

        boss.acceptNewToons()
        if command == "start":
            boss.b_setState('WaitForToons')
            return "Boss battle started!"

        elif command == "stop":
            boss.b_setState("Frolic")
            return "Boss battle stopped!"

        elif command == "skip":
            try:
                nextState = boss.getNextState()
            except NotImplementedError:
                return "\"getNextState\" is not implemented for this boss battle!"
            if nextState:
                boss.b_setState(nextState)
                return f"Skipped to {nextState}!"
            return f"Cannot skip \"{boss.getCurrentOrNextState()}\" state."

        elif command in ("final", "pie", "crane"):
            if boss.dept == 'c':
                boss.b_setState("BattleFour")
            else:
                boss.b_setState("BattleThree")
            return "Skipped to final round!"

        elif command in ("kill", "victory", "finish"):
            boss.b_setState("Victory")
            return "Killed the boss!"

        # The create command is already described when the invoker is not in a battle.  These are the commands
        # they can use INSIDE the battle.
        return f"Unknown command: \"{command}\". Valid commands: \"start\", \"stop\", \"skip\", \"final\", \"kill\"."

    def __destroyBoss(self, boss):
        bossZone = boss.zoneId
        boss.requestDelete()
        self.air.deallocateZone(bossZone)

class GlobalTeleport(MagicWord):
    aliases = ["globaltp", "tpaccess"]
    desc = "Enables teleport access to all zones."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.toonbase import ToontownGlobals
        toon.b_setHoodsVisited(ToontownGlobals.HoodsForTeleportAll)
        toon.b_setTeleportAccess(ToontownGlobals.HoodsForTeleportAll)
        return f"Enabled teleport access to all zones for {toon.getName()}."
    
class Teleport(MagicWord):
    aliases = ["tp", "goto"]
    desc = "Teleport to a specified zone."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    arguments = [("zoneName", str, False, '')]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.hood import ZoneUtil
        from toontown.toonbase import ToontownGlobals
        zoneName = args[0]

        # Can add stuff like streets to this too if you wanted, but if you do you'll want it to be a valid zone on that street. eg: 2100 is invalid, but any value 2101 to 2156 is fine.
        # so if you wanted to add a silly street key, theroetically you could do something like this: 'sillystreet': ToontownGlobals.SillyStreet +1,
        zoneName2Id = {'ttc': ToontownGlobals.ToontownCentral,
                       'dd': ToontownGlobals.DonaldsDock,
                       'dg': ToontownGlobals.DaisyGardens,
                       'mml': ToontownGlobals.MinniesMelodyland,
                       'tb': ToontownGlobals.TheBrrrgh,
                       'ddl': ToontownGlobals.DonaldsDreamland,
                       'gs': ToontownGlobals.GoofySpeedway,
                       'oz': ToontownGlobals.OutdoorZone,
                       'aa': ToontownGlobals.OutdoorZone,
                       'gz': ToontownGlobals.GolfZone,
                       'sbhq': ToontownGlobals.SellbotHQ,
                       'factory': ToontownGlobals.SellbotFactoryExt,
                       'cbhq': ToontownGlobals.CashbotHQ,
                       'lbhq': ToontownGlobals.LawbotHQ,
                       'bbhq': ToontownGlobals.BossbotHQ}
        
        try:
            zone = zoneName2Id[zoneName]
        except KeyError:
            return "Unknown zone name!"

        return f"Requested to teleport {toon.getName()} to zone {zone}.", toon.doId, [ZoneUtil.getBranchLoaderName(zone), ZoneUtil.getToonWhereName(zone), "", ZoneUtil.getHoodId(zone), zone, 0]

class ToggleSleep(MagicWord):
    aliases = ["sleep", "nosleep", "neversleep", "togglesleeping", "insomnia"]
    desc = "Toggles sleeping for the target."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER

    def handleWord(self, invoker, avId, toon, *args):
        toon.d_toggleSleep()
        return f"Toggled sleeping for {toon.getName()}."
    
class ToggleImmortal(MagicWord):
    aliases = ["immortal", "invincible", "invulnerable"]
    desc = "Toggle immortal mode. This makes the Toon immune to damage."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER

    def handleWord(self, invoker, avId, toon, *args):
        toon.setImmortalMode(not toon.immortalMode)
        return f"Toggled immortal mode for {toon.getName()}"
    
class ToggleGhost(MagicWord):
    aliases = ["ghost", "invisible", "spy"]
    desc = "Toggle ghost mode."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER

    def handleWord(self, invoker, avId, toon, *args):
        # 1 is for the attic, 2 enables you to see yourself other ghost toons. 0 is off.
        toon.b_setGhostMode(2 if not toon.ghostMode else 0) # As it's primarily for moderation purposes, we set it to 2 here, or 0 if it's already on.
        return f"Toggled ghost mode for {toon.getName()}"
    
class SetGM(MagicWord):
    aliases = ["icon", "seticon", "gm", "gmicon", "setgmicon"]
    desc = "Sets the GM icon on the target."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    arguments = [("iconRequest", int, False, 0),]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.toonbase import TTLocalizer

        iconRequest = args[0]
        if iconRequest > len(TTLocalizer.GM_NAMES) or iconRequest < 0:
            return "Invalid GM icon ID!"
        
        toon.b_setGM(0) # Reset it first, otherwise the Toon keeps the old icon, but the name still changes.
        toon.b_setGM(iconRequest)
        return f"GM icon set to {iconRequest} for {toon.getName()}"
    
class SetMaxCarry(MagicWord):
    aliases = ["gagpouch", "pouch", "gagcapacity"]
    desc = "Set a Toon's gag pouch size."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    arguments = [("pouchSize", int, True)]

    def handleWord(self, invoker, avId, toon, *args):
        pouchSize = args[0]

        if pouchSize > 255 or pouchSize < 0:
            return "Specified pouch size must be between 1 and 255."

        toon.b_setMaxCarry(pouchSize)
        return f"Set gag pouch size to {pouchSize} for {toon.getName()}"
    
class ToggleInstantKill(MagicWord):
    aliases = ["instantkill", "instakill"]
    desc = "Toggle the ability to instantly kill a Cog with any gag."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER

    def handleWord(self, invoker, avId, toon, *args):
        toon.setInstantKillMode(not toon.instantKillMode)
        return f"Toggled instant-kill mode for {toon.getName()}"

class Fireworks(MagicWord):
    aliases = ["firework"]
    desc = "Starts a firework show."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    arguments = [("name", str, False, "newyear"), ("hood", str, False, "")]

    # List of firework shows currently in progress
    fireworkShows = {}

    def handleWord(self, invoker, avId, toon, *args):
        name = args[0]
        hood = args[1]

        from toontown.toonbase import ToontownGlobals
        from toontown.parties import PartyGlobals
        name2showId = {
            'newyear': ToontownGlobals.NEWYEARS_FIREWORKS,
            'newyears': ToontownGlobals.NEWYEARS_FIREWORKS,
            'summer': ToontownGlobals.JULY4_FIREWORKS,
            'combo': ToontownGlobals.COMBO_FIREWORKS,
            'party': PartyGlobals.FireworkShows.Summer
        }

        if name not in name2showId:
            return f"Unknown firework name \"{name}\".  Valid names: {list(name2showId.keys())}"
        showId = name2showId[name]

        zoneToStyleDict = {
        ToontownGlobals.DonaldsDock : 5,
        ToontownGlobals.ToontownCentral : 0,
        ToontownGlobals.TheBrrrgh : 4,
        ToontownGlobals.MinniesMelodyland : 3,
        ToontownGlobals.DaisyGardens : 1,
        ToontownGlobals.OutdoorZone : 0,
        ToontownGlobals.GoofySpeedway : 0,
        ToontownGlobals.DonaldsDreamland : 2
        }
        
        from toontown.hood import ZoneUtil
        zones = []
        if not hood:
            zones = (toon.zoneId,)
        elif hood == "all":
            zones = zoneToStyleDict.keys()
        else:
            return "Missing hood argument."
        
        # Generate our firework shows
        from toontown.effects.DistributedFireworkShowAI import DistributedFireworkShowAI
        count = 0
        for zone in zones:
            if zone not in self.fireworkShows:
                show = DistributedFireworkShowAI(self.air, self)
                show.generateWithRequired(zone)
                self.fireworkShows[zone] = show
                show.d_startShow(showId, zoneToStyleDict.get(zone, 0))
                count += 1
        
        return f"Started firework {'show' if count == 1 else 'shows'} in {count} {'zone' if count == 1 else 'zones'}!"
    
    def stopShow(self, zoneId):
        if zoneId in self.fireworkShows:
            show = self.fireworkShows[zoneId]
            show.requestDelete()
            del self.fireworkShows[zoneId]


def _getBuildingLayoutZone(toon):
    from toontown.building import BuildingLayoutGlobals
    return BuildingLayoutGlobals.getLayoutZoneId(toon.zoneId)


class NearestBuilding(MagicWord):
    aliases = ["nearbuilding", "whichbuilding"]
    desc = "Shows the name and position of the building, prop or NPC spot closest to you."
    advancedDesc = "Use the name this prints with ~moveBuilding and ~resetBuilding. Positions are relative to the " \
                   "street or playground, not to your Toon."
    execLocation = MagicWordConfig.EXEC_LOC_CLIENT
    accessLevel = 'ADMIN'
    administrative = True
    affectRange = [MagicWordConfig.AFFECT_SELF]

    def handleWord(self, invoker, avId, toon, *args):
        mgr = base.cr.buildingLayoutMgr
        view = mgr.getCurrentView() if mgr else None
        if not view:
            return "Buildings can't be moved here."
        key = view.findNearest(base.localAvatar)
        if not key:
            return "There are no buildings here."
        x, y, z, h = view.getTransform(key)
        moved = " (moved)" if key in mgr.getZoneOverrides(view.layoutZoneId) else ""
        return "{0}{1} at {2:.1f} {3:.1f} {4:.1f}, heading {5:.1f}".format(key, moved, x, y, z, h)


class AdminMenu(MagicWord):
    aliases = ["admin", "adminpanel", "am"]
    desc = "Opens or closes the admin menu. F6 does the same."
    execLocation = MagicWordConfig.EXEC_LOC_CLIENT
    accessLevel = 'ADMIN'
    administrative = True
    affectRange = [MagicWordConfig.AFFECT_SELF]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.admin import AdminMenu as AdminMenuModule
        if not AdminMenuModule.toggleAdminMenu():
            return "You don't have access to the admin menu."
        return "Admin menu opened." if AdminMenuModule.getAdminMenu().isOpen() else "Admin menu closed."


def _judgeNameWord(word, invoker, target, approve):
    mgr = getattr(word.air, 'nameApprovalMgr', None)
    if not mgr:
        return "Name approval isn't running on this district."
    target = target.strip()
    avId = mgr.findPending(target)
    if avId is None:
        return "No name waiting matches {0}. Use ~pendingNames to see them.".format(target)

    def done(success, message):
        if invoker and not invoker.isDeleted():
            invoker.d_setSystemMessage(0, message)

    mgr.judgeName(avId, approve, done)
    return "{0} the name for Toon {1}...".format("Approving" if approve else "Rejecting", avId)


class PendingNames(MagicWord):
    aliases = ["names", "namequeue"]
    desc = "Lists the names Toons typed that are waiting to be approved."
    advancedDesc = "Approve or reject one with ~approveName or ~rejectName and the Toon id or the name, or use " \
                   "the Names tab of the admin menu."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    administrative = True
    affectRange = [MagicWordConfig.AFFECT_SELF]

    def handleWord(self, invoker, avId, toon, *args):
        mgr = getattr(self.air, 'nameApprovalMgr', None)
        if not mgr:
            return "Name approval isn't running on this district."
        pending = mgr.getPendingList()
        if not pending:
            return "No names are waiting."
        lines = ["{0} ({1}, now {2})".format(e['name'], e['avId'], e['oldName'] or '?') for e in pending[:8]]
        more = " and {0} more".format(len(pending) - 8) if len(pending) > 8 else ""
        return "{0} waiting{1}: {2}".format(len(pending), more, "; ".join(lines))


class ApproveName(MagicWord):
    aliases = ["approve"]
    desc = "Approves a name a Toon typed, by Toon id or by the name."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    administrative = True
    affectRange = [MagicWordConfig.AFFECT_SELF]
    arguments = [("target", str, True)]

    def handleWord(self, invoker, avId, toon, *args):
        return _judgeNameWord(self, invoker, args[0], True)


class RejectName(MagicWord):
    aliases = ["reject"]
    desc = "Rejects a name a Toon typed, by Toon id or by the name. They can then pick another."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    administrative = True
    affectRange = [MagicWordConfig.AFFECT_SELF]
    arguments = [("target", str, True)]

    def handleWord(self, invoker, avId, toon, *args):
        return _judgeNameWord(self, invoker, args[0], False)


class NudgeBuilding(MagicWord):
    aliases = ["nudgebldg"]
    desc = "Moves the building, prop or NPC spot closest to you by an offset."
    advancedDesc = "Moves the nearest building by dx and dy feet along the street's axes and turns it by dh " \
                   "degrees. The move is saved on the server and seen by everyone."
    execLocation = MagicWordConfig.EXEC_LOC_CLIENT
    accessLevel = 'ADMIN'
    administrative = True
    affectRange = [MagicWordConfig.AFFECT_SELF]
    arguments = [("dx", float, True), ("dy", float, False, 0.0), ("dh", float, False, 0.0), ("dz", float, False, 0.0)]

    def handleWord(self, invoker, avId, toon, *args):
        dx, dy, dh, dz = args
        mgr = base.cr.buildingLayoutMgr
        view = mgr.getCurrentView() if mgr else None
        if not view:
            return "Buildings can't be moved here."
        if not mgr.canEdit():
            return "You don't have access to move buildings."
        key = view.findNearest(base.localAvatar)
        if not key:
            return "There are no buildings here."
        x, y, z, h = view.getTransform(key)
        mgr.d_requestMoveBuilding(view.layoutZoneId, key, x + dx, y + dy, z + dz, h + dh)
        return "Requested move of {0}.".format(key)


class MoveBuilding(MagicWord):
    aliases = ["movebldg"]
    desc = "Moves a building, prop or NPC spot in your street or playground to a position."
    advancedDesc = "Get the building's name with ~nearestBuilding. x, y and z are relative to the street or " \
                   "playground, and h is the heading in degrees. The move is saved and seen by everyone."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    administrative = True
    affectRange = [MagicWordConfig.AFFECT_SELF]
    arguments = [("name", str, True), ("x", float, True), ("y", float, True), ("z", float, False, 0.0),
                 ("h", float, False, 0.0)]

    def handleWord(self, invoker, avId, toon, *args):
        key, x, y, z, h = args
        layoutZoneId = _getBuildingLayoutZone(toon)
        if layoutZoneId is None:
            return "Buildings can't be moved here."
        error = self.air.buildingLayoutMgr.moveBuilding(layoutZoneId, key, x, y, z, h)
        if error:
            return error
        return "Moved {0} to {1:.1f} {2:.1f} {3:.1f}, heading {4:.1f}.".format(key, x, y, z, h)


class ResetBuilding(MagicWord):
    aliases = ["resetbldg"]
    desc = "Puts a moved building, prop or NPC spot back where the DNA file has it."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    administrative = True
    affectRange = [MagicWordConfig.AFFECT_SELF]
    arguments = [("name", str, True)]

    def handleWord(self, invoker, avId, toon, *args):
        key = args[0]
        layoutZoneId = _getBuildingLayoutZone(toon)
        if layoutZoneId is None:
            return "Buildings can't be moved here."
        error = self.air.buildingLayoutMgr.resetBuilding(layoutZoneId, key)
        if error:
            return error
        return "Reset {0}.".format(key)


class ResetZoneBuildings(MagicWord):
    aliases = ["resetallbuildings"]
    desc = "Puts every moved object in your street or playground back where the DNA file has it."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    administrative = True
    affectRange = [MagicWordConfig.AFFECT_SELF]

    def handleWord(self, invoker, avId, toon, *args):
        layoutZoneId = _getBuildingLayoutZone(toon)
        if layoutZoneId is None:
            return "Buildings can't be moved here."
        count = self.air.buildingLayoutMgr.resetZone(layoutZoneId)
        return "Reset {0} building{1} in zone {2}.".format(count, "" if count == 1 else "s", layoutZoneId)


class ListMovedBuildings(MagicWord):
    aliases = ["movedbuildings"]
    desc = "Lists the moved objects in your street or playground."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    administrative = True
    affectRange = [MagicWordConfig.AFFECT_SELF]

    def handleWord(self, invoker, avId, toon, *args):
        layoutZoneId = _getBuildingLayoutZone(toon)
        if layoutZoneId is None:
            return "Buildings can't be moved here."
        overrides = self.air.buildingLayoutMgr.getZoneOverrides(layoutZoneId)
        if not overrides:
            return "No buildings have been moved in zone {0}.".format(layoutZoneId)
        keys = sorted(overrides.keys())
        lines = ["{0} moved in zone {1}:".format(len(keys), layoutZoneId)]
        lines.extend(keys[:10])
        if len(keys) > 10:
            lines.append("...and {0} more.".format(len(keys) - 10))
        return "\n".join(lines)


# Fun tab words (toontown/admin/FunTool.py sends these; they also work from chat).

def _getFunMgr(word):
    return getattr(word.air, 'adminFunMgr', None)


def _getZoneToons(air, zoneId):
    from toontown.toon.DistributedToonAI import DistributedToonAI
    return [do for do in list(air.doId2do.values())
            if isinstance(do, DistributedToonAI) and do.isPlayerControlled() and do.zoneId == zoneId]


class ToonSize(MagicWord):
    aliases = ["size", "toonscale"]
    desc = "Makes the target giant, tiny or any size. Try giant, big, normal, small, tiny or a number."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    arguments = [("size", str, False, "giant")]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.admin import FunGlobals
        mgr = _getFunMgr(self)
        if not mgr:
            return "The fun manager isn't running."
        size = FunGlobals.parsePreset(args[0], FunGlobals.SIZE_PRESETS, FunGlobals.MIN_TOON_SIZE,
                                      FunGlobals.MAX_TOON_SIZE)
        if size is None:
            return "Unknown size \"{0}\". Try {1} or a number.".format(args[0], ", ".join(FunGlobals.SIZE_PRESETS))
        mgr.setToonSize(avId, size)
        return "{0} is now size {1:g}.".format(toon.getName(), size)


class Species(MagicWord):
    aliases = ["swapspecies", "setspecies"]
    desc = "Changes the target's species: dog, cat, horse, mouse, rabbit, duck, monkey, bear, pig or random."
    advancedDesc = "This changes the Toon's saved look. Use it again to change back."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    arguments = [("species", str, False, "random")]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.admin import FunGlobals
        from toontown.toon import ToonDNA
        name = args[0].lower()
        dna = ToonDNA.ToonDNA()
        dna.makeFromNetString(toon.getDNAString())
        current = dna.head[0]
        if name == "random":
            choices = [s for s in FunGlobals.SPECIES.values() if s != current]
            species = random.choice(choices)
        elif name in FunGlobals.SPECIES:
            species = FunGlobals.SPECIES[name]
        else:
            return "Unknown species \"{0}\". Try {1} or random.".format(name, ", ".join(FunGlobals.SPECIES))
        heads = ToonDNA.getHeadList(species)
        # Keep the head and muzzle sizes where the new species has them.
        head = species + dna.head[1:]
        if head not in heads:
            head = heads[0]
        dna.head = head
        toon.b_setDNAString(dna.makeNetString())
        speciesName = [k for k, v in FunGlobals.SPECIES.items() if v == species][0]
        return "{0} is now a {1}.".format(toon.getName(), speciesName)


class CheesyEffect(MagicWord):
    aliases = ["cheesy", "toonlook"]
    desc = "Gives the target a cheesy effect: bighead, smallhead, biglegs, smalllegs, flat, profile, " \
           "transparent, nocolor, invisible, pumpkin, white, snowman, green or normal."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    arguments = [("effect", str, False, "bighead")]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.admin import FunGlobals
        name = args[0].lower()
        if name not in FunGlobals.CHEESY_EFFECTS:
            return "Unknown effect \"{0}\". Try {1}.".format(name, ", ".join(FunGlobals.CHEESY_EFFECTS))
        effect = getattr(OTPGlobals, FunGlobals.CHEESY_EFFECTS[name])
        toon.b_setCheesyEffect(effect, 0, 0)
        return "Gave {0} the {1} effect.".format(toon.getName(), name)


class Gravity(MagicWord):
    aliases = ["lowgravity", "setgravity"]
    desc = "Changes the target's gravity: moon, low, normal, heavy or a multiplier."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    arguments = [("gravity", str, False, "low")]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.admin import FunGlobals
        mgr = _getFunMgr(self)
        if not mgr:
            return "The fun manager isn't running."
        gravity = FunGlobals.parsePreset(args[0], FunGlobals.GRAVITY_PRESETS, FunGlobals.MIN_GRAVITY,
                                         FunGlobals.MAX_GRAVITY)
        if gravity is None:
            return "Unknown gravity \"{0}\". Try {1} or a number.".format(args[0], ", ".join(FunGlobals.GRAVITY_PRESETS))
        mgr.setToonGravity(avId, gravity)
        return "{0}'s gravity is now x{1:g}.".format(toon.getName(), gravity)


class Speed(MagicWord):
    aliases = ["superspeed", "setspeed"]
    desc = "Changes how fast the target runs: normal, fast, super, slow or a multiplier."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    arguments = [("speed", str, False, "super")]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.admin import FunGlobals
        mgr = _getFunMgr(self)
        if not mgr:
            return "The fun manager isn't running."
        speed = FunGlobals.parsePreset(args[0], FunGlobals.SPEED_PRESETS, FunGlobals.MIN_SPEED, FunGlobals.MAX_SPEED)
        if speed is None:
            return "Unknown speed \"{0}\". Try {1} or a number.".format(args[0], ", ".join(FunGlobals.SPEED_PRESETS))
        mgr.setToonSpeed(avId, speed)
        return "{0}'s speed is now x{1:g}.".format(toon.getName(), speed)


class Dance(MagicWord):
    aliases = ["makedance", "boogie"]
    desc = "Makes the target dance. Use it on the zone to make everyone dance."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'

    def handleWord(self, invoker, avId, toon, *args):
        from direct.distributed.ClockDelta import globalClockDelta
        from otp.otpbase import OTPLocalizer
        toon.sendUpdate('setEmoteState', [OTPLocalizer.EmoteFuncDict['Dance'], 1.0,
                                          globalClockDelta.getRealNetworkTime()])
        return "{0} is dancing!".format(toon.getName())


class Fly(MagicWord):
    aliases = ["noclip", "togglefly"]
    desc = "Toggles flying: arrow keys to move, space to go up, shift to go down. Walls don't stop you."
    execLocation = MagicWordConfig.EXEC_LOC_CLIENT
    accessLevel = 'ADMIN'
    affectRange = [MagicWordConfig.AFFECT_SELF]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.admin import FunTool
        return "Flying on. Space goes up, shift goes down." if FunTool.toggleFly() else "Flying off."


class Announce(MagicWord):
    aliases = ["announcement", "broadcast"]
    desc = "Sends a message to every Toon on this district."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    administrative = True
    affectRange = [MagicWordConfig.AFFECT_SELF]
    arguments = [("message", str, True)]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.toon.DistributedToonAI import DistributedToonAI
        message = args[0].strip()[:200]
        if not message:
            return "What should the announcement say?"
        count = 0
        for do in list(self.air.doId2do.values()):
            if isinstance(do, DistributedToonAI) and do.isPlayerControlled():
                do.d_setSystemMessage(0, "Announcement: " + message)
                count += 1
        return "Announced to {0} Toon{1}.".format(count, "" if count == 1 else "s")


class GiveBeans(MagicWord):
    aliases = ["givejellybeans", "addbeans"]
    desc = "Gives the target jellybeans. What doesn't fit in their jar goes to their bank."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    arguments = [("amount", int, False, 100)]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.admin import FunGlobals
        amount = max(1, min(FunGlobals.MAX_BEAN_GIFT, args[0]))
        toon.addMoney(amount)
        return "Gave {0} {1} jellybeans.".format(toon.getName(), amount)


def _worldHood(toon):
    from toontown.hood import ZoneUtil
    return ZoneUtil.getCanonicalHoodId(toon.zoneId)


class Sky(MagicWord):
    aliases = ["timeofday", "setsky"]
    desc = "Changes the sky in your playground and its streets: day, dusk, night, spooky or normal."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    affectRange = [MagicWordConfig.AFFECT_SELF]
    arguments = [("mode", str, False, "night")]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.admin import FunGlobals
        mgr = _getFunMgr(self)
        if not mgr:
            return "The fun manager isn't running."
        mode = args[0].lower()
        if mode not in FunGlobals.SKY_MODES:
            return "Unknown sky \"{0}\". Try {1}.".format(mode, ", ".join(FunGlobals.SKY_MODES))
        hoodId = _worldHood(toon)
        mgr.setWorldState(hoodId, 'sky', None if mode == 'normal' else mode)
        return "The sky in hood {0} is now {1}.".format(hoodId, mode)


class Weather(MagicWord):
    aliases = ["setweather"]
    desc = "Changes the weather in your playground and its streets: rain, snow or clear."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    affectRange = [MagicWordConfig.AFFECT_SELF]
    arguments = [("mode", str, False, "rain")]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.admin import FunGlobals
        mgr = _getFunMgr(self)
        if not mgr:
            return "The fun manager isn't running."
        mode = args[0].lower()
        if mode not in FunGlobals.WEATHER_MODES:
            return "Unknown weather \"{0}\". Try {1}.".format(mode, ", ".join(FunGlobals.WEATHER_MODES))
        hoodId = _worldHood(toon)
        mgr.setWorldState(hoodId, 'weather', None if mode == 'clear' else mode)
        return "The weather in hood {0} is now {1}.".format(hoodId, mode)


class Holiday(MagicWord):
    aliases = ["decorations", "setholiday"]
    desc = "Starts holiday decorations on this district: winter, wackywinter, halloween, spooky, aprilfools, " \
           "valentines, or none to stop them all."
    advancedDesc = "Some decorations only show up after you leave and come back to an area."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    affectRange = [MagicWordConfig.AFFECT_SELF]
    arguments = [("holiday", str, False, "winter")]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.admin import FunGlobals
        from toontown.toonbase import ToontownGlobals
        name = args[0].lower()
        hm = self.air.holidayManager
        allIds = set()
        for names in FunGlobals.HOLIDAYS.values():
            allIds.update(getattr(ToontownGlobals, n) for n in names)
        if name in ("none", "off", "stop"):
            for holidayId in allIds:
                hm.currentHolidays.pop(holidayId, None)
            result = "Stopped the holiday decorations."
        elif name in FunGlobals.HOLIDAYS:
            for holidayId in FunGlobals.HOLIDAYS[name]:
                hm.currentHolidays[getattr(ToontownGlobals, holidayId)] = True
            result = "Started {0}. Leave and come back to an area if it isn't decorated yet.".format(name)
        else:
            return "Unknown holiday \"{0}\". Try {1} or none.".format(name, ", ".join(FunGlobals.HOLIDAYS))
        self.air.newsManager.sendUpdate('setHolidayIdList', [sorted(hm.currentHolidays.keys())])
        return result


class BeanRain(MagicWord):
    aliases = ["rainbeans", "jellybeanrain"]
    desc = "Rains jellybeans on your zone, and every Toon there gets some."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    affectRange = [MagicWordConfig.AFFECT_SELF]
    arguments = [("amount", int, False, 10)]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.admin import FunGlobals
        mgr = _getFunMgr(self)
        if not mgr:
            return "The fun manager isn't running."
        amount = max(0, min(FunGlobals.MAX_BEAN_GIFT, args[0]))
        toons = _getZoneToons(self.air, toon.zoneId)
        for other in toons:
            mgr.playToonEffect(other.doId, FunGlobals.EFFECT_BEAN_RAIN)
            if amount:
                other.addMoney(amount)
        return "It's raining jellybeans on {0} Toon{1}!".format(len(toons), "" if len(toons) == 1 else "s")


class NpcToons(MagicWord):
    aliases = ["wandertoons", "npctoon", "fakeplayers"]
    desc = "Wandering NPC Toons in playgrounds and streets: on, off, status, or a number per playground " \
           "(and optionally a second number per street)."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    affectRange = [MagicWordConfig.AFFECT_SELF]
    arguments = [("mode", str, False, "status"), ("street", int, False, -1)]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.toon import WanderToonGlobals
        mgr = getattr(self.air, 'wanderToonMgr', None)
        if not mgr:
            return "The wandering Toon manager isn't running."
        mode = args[0].lower()
        street = args[1]
        if mode in ("on", "start", "yes", "true"):
            mgr.setEnabled(True)
        elif mode in ("off", "stop", "no", "false", "none"):
            mgr.setEnabled(False)
            return "Wandering Toons are off."
        elif mode.isdigit():
            mgr.setCounts(int(mode), street if street >= 0 else None)
        elif mode != "status":
            return "Use on, off, status, or a number (up to {0}).".format(WanderToonGlobals.MAX_PER_AREA)
        if not mgr.enabled:
            return "Wandering Toons are off. Use ~npcToons on to bring them back."
        return "Wandering Toons are on: {0} per playground, {1} per street, {2} in all across {3} areas.".format(
            mgr.playgroundCount, mgr.streetCount, mgr.getTotal(), mgr.getAreaCount())


class PlaygroundCogs(MagicWord):
    aliases = ["pgcogs", "playgroundcog", "parkcogs"]
    desc = "Cogs patrolling the Toon playgrounds (you can battle them there): on, off, status, or a number " \
           "per playground."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    affectRange = [MagicWordConfig.AFFECT_SELF]
    arguments = [("mode", str, False, "status")]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.suit import PlaygroundSuitGlobals
        mgr = getattr(self.air, 'playgroundSuitMgr', None)
        if not mgr:
            return "The playground Cog manager isn't running."
        mode = args[0].lower()
        if mode in ("on", "start", "yes", "true"):
            mgr.setEnabled(True)
        elif mode in ("off", "stop", "no", "false", "none"):
            mgr.setEnabled(False)
            return "Playground Cogs are off. Cogs already in battles finish their fight first."
        elif mode.isdigit():
            mgr.setCount(int(mode))
        elif mode != "status":
            return "Use on, off, status, or a number (up to {0}).".format(PlaygroundSuitGlobals.MAX_PER_PLAYGROUND)
        if not mgr.enabled:
            return "Playground Cogs are off. Use ~playgroundCogs on to bring them back."
        return "Playground Cogs are on: {0} per playground, {1} out now across {2} playgrounds, {3} battle{4}.".format(
            mgr.count, mgr.getTotal(), mgr.getAreaCount(), mgr.getBattleCount(),
            "" if mgr.getBattleCount() == 1 else "s")


class NpcMood(MagicWord):
    aliases = ["npcsad", "sadtoons"]
    desc = "Makes wandering NPC Toons sad (0 laff, like after losing a Cog battle) or cheers them up. " \
           "Mood: sad or cheer. Who: an NPC Toon's id, zone (where you are) or all."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    affectRange = [MagicWordConfig.AFFECT_SELF]
    arguments = [("mood", str, False, "sad"), ("who", str, False, "zone")]

    def handleWord(self, invoker, avId, toon, *args):
        mgr = getattr(self.air, 'wanderToonMgr', None)
        if not mgr:
            return "The wandering Toon manager isn't running."
        mood = args[0].lower()
        if mood in ("sad", "lose", "down", "0"):
            sad = True
        elif mood in ("cheer", "happy", "heal", "up", "full"):
            sad = False
        else:
            return "Mood must be sad or cheer."
        who = args[1].lower()
        if who.isdigit():
            toons = mgr.getToons(doId=int(who))
            if not toons:
                return "That isn't a wandering NPC Toon. Click an NPC Toon's name first."
            where = toons[0].getName()
        elif who in ("zone", "here"):
            toons = mgr.getToons(zoneId=toon.zoneId)
            where = "here"
        elif who in ("all", "server", "everyone"):
            toons = mgr.getToons()
            where = "everywhere"
        else:
            return "Who must be an NPC Toon's id, zone or all."
        if not toons:
            return "There are no wandering NPC Toons {0}.".format("here" if where == "here" else "running")
        changed = mgr.setMood(toons, sad)
        if len(toons) == 1 and who.isdigit():
            if not changed:
                return "{0} is already {1}.".format(where, "sad" if sad else "at full laff")
            return "{0} is {1}.".format(where, "sad now" if sad else "cheered up")
        return "{0} {1} NPC Toon{2} {3}.".format("Made" if sad else "Cheered up", changed, "" if changed == 1 else "s",
                                                 ("sad " if sad else "") + where)


class Invasion(MagicWord):
    aliases = ["coginvasion", "startinvasion"]
    desc = "Starts a Cog invasion: a Cog name (like f, cc, tm), random, or stop. Add a number of Cogs, and " \
           "skeleton for Skelecogs."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    affectRange = [MagicWordConfig.AFFECT_SELF]
    arguments = [("cog", str, False, "random"), ("count", int, False, 200), ("skeleton", str, False, "")]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.suit import SuitDNA
        from toontown.battle import SuitBattleGlobals
        invMgr = self.air.suitInvasionManager
        cog = args[0].lower()
        if cog in ("stop", "end", "off"):
            if not invMgr.getInvading():
                return "There's no invasion to stop."
            invMgr.stopInvasion()
            return "Stopped the invasion."
        if invMgr.getInvading():
            return "An invasion is already going. Use ~invasion stop first."
        if cog == "random":
            cog = random.choice(SuitDNA.suitHeadTypes)
        if cog not in SuitDNA.suitHeadTypes:
            return "Unknown Cog \"{0}\". Use a short name such as f, p, cc, tm, nd, gh, ms, tf.".format(cog)
        count = max(1, min(10000, args[1]))
        skeleton = args[2].lower() in ("skeleton", "skel", "skelecog", "1", "yes", "true")
        invMgr.startInvasion(cog, count, skeleton)
        name = SuitBattleGlobals.SuitAttributes[cog]['pluralname']
        return "Started a{0} {1} invasion of {2} Cogs.".format(" Skelecog" if skeleton else "", name, count)


class CogBuilding(MagicWord):
    aliases = ["dropcogbuilding", "cogtakeover"]
    desc = "Turns a Toon building on your street into a Cog building: bossbot, lawbot, cashbot, sellbot or " \
           "random, then floors (1-5) and building number (0 picks one)."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    affectRange = [MagicWordConfig.AFFECT_SELF]
    arguments = [("dept", str, False, "random"), ("floors", int, False, 0), ("block", int, False, 0)]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.admin import FunGlobals
        from toontown.building import SuitBuildingGlobals
        from toontown.hood import ZoneUtil
        dept = args[0].lower()
        if dept == "random":
            track = random.choice(list(FunGlobals.COG_DEPTS.values()))
        elif dept in FunGlobals.COG_DEPTS:
            track = FunGlobals.COG_DEPTS[dept]
        elif dept in FunGlobals.COG_DEPTS.values():
            track = dept
        else:
            return "Unknown Cog type \"{0}\". Try {1} or random.".format(dept, ", ".join(FunGlobals.COG_DEPTS))
        bm = self.air.buildingManagers.get(ZoneUtil.getBranchZone(toon.zoneId))
        if not bm:
            return "There are no Toon buildings here. Try a street."
        from toontown.building.DistributedBuildingAI import DistributedBuildingAI
        block = args[2]
        toonBlocks = [b for b in bm.getToonBlocks()
                      if type(bm.getBuilding(b)) is DistributedBuildingAI and bm.getBuilding(b).isToonBlock()]
        if block:
            if block not in toonBlocks:
                return "Building {0} isn't a Toon building on this street.".format(block)
        else:
            if not toonBlocks:
                return "Every building on this street already belongs to the Cogs."
            block = random.choice(toonBlocks)
        floors = max(0, min(5, args[1]))
        # Street Cog buildings use difficulties 0-8 (Cog levels 1-9); the ones above are for other buildings
        # and have no street building model.
        streetDifficulties = range(min(9, len(SuitBuildingGlobals.SuitBuildingInfo)))
        if floors:
            difficulties = [d for d in streetDifficulties
                            if SuitBuildingGlobals.SuitBuildingInfo[d][0][0] <= floors <=
                            SuitBuildingGlobals.SuitBuildingInfo[d][0][1]]
        else:
            difficulties = list(streetDifficulties)
            floors = None
        difficulty = random.choice(difficulties or [0])
        bm.getBuilding(block).suitTakeOver(track, difficulty, None if floors is None else floors - 1)
        return "The Cogs are taking over building {0}!".format(block)


class ReclaimBuilding(MagicWord):
    aliases = ["toonbuilding", "toontakeover"]
    desc = "Gives a Cog building on your street back to the Toons. Building number, or 0 for all of them."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    affectRange = [MagicWordConfig.AFFECT_SELF]
    arguments = [("block", int, False, 0)]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.hood import ZoneUtil
        bm = self.air.buildingManagers.get(ZoneUtil.getBranchZone(toon.zoneId))
        if not bm:
            return "There are no buildings here. Try a street."
        blocks = bm.getEstablishedSuitBlocks()
        if args[0]:
            if args[0] not in blocks:
                return "Building {0} isn't a finished Cog building on this street.".format(args[0])
            blocks = [args[0]]
        for block in blocks:
            bm.getBuilding(block).toonTakeOver()
        return "Gave {0} building{1} back to the Toons.".format(len(blocks), "" if len(blocks) == 1 else "s")


class CogSuit(MagicWord):
    aliases = ["cogdisguise", "turnintocog"]
    desc = "Puts the target in a Cog suit: bossbot, lawbot, cashbot, sellbot, or off."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    arguments = [("dept", str, False, "sellbot")]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.admin import FunGlobals
        from toontown.suit import SuitDNA
        dept = args[0].lower()
        if dept in ("off", "none", "toon"):
            index = -1
        elif dept in FunGlobals.COG_DEPTS:
            index = SuitDNA.suitDepts.index(FunGlobals.COG_DEPTS[dept])
        elif dept == "random":
            index = random.randrange(len(SuitDNA.suitDepts))
        else:
            return "Unknown Cog type \"{0}\". Try {1} or off.".format(dept, ", ".join(FunGlobals.COG_DEPTS))
        # Set it directly: setCogIndex only allows suits inside Cog HQs.
        toon.cogIndex = index
        toon.d_setCogIndex(index)
        return "{0} is {1}.".format(toon.getName(), "a Toon again" if index == -1 else "now a Cog")


class DestroyCogs(MagicWord):
    aliases = ["destroycog", "killcogs", "defeatcogs"]
    desc = "Defeats Cogs where they stand, with their defeated animation: all (every Cog on your street, " \
           "playground or facility) or Cog ids separated by commas. Works in factories, mints, DA offices " \
           "and golf courses too. The admin menu's Fun tab finds the nearest ones for you."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    affectRange = [MagicWordConfig.AFFECT_SELF]
    arguments = [("cogs", str, False, "all")]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.hood import ZoneUtil
        from toontown.suit.DistributedSuitAI import DistributedSuitAI
        from toontown.suit.DistributedPlaygroundSuitAI import DistributedPlaygroundSuitAI
        from toontown.suit.DistributedFactorySuitAI import DistributedFactorySuitAI
        mgr = _getFunMgr(self)
        if not mgr:
            return "The fun manager isn't running."
        text = args[0].strip().lower()
        if text == "all":
            branchZone = ZoneUtil.getBranchZone(toon.zoneId)
            suits = [do for do in list(self.air.doId2do.values())
                     if isinstance(do, (DistributedSuitAI, DistributedPlaygroundSuitAI)) and do.sp
                     and getattr(do.sp, 'zoneId', None) == branchZone]
            # Inside a factory, mint, DA office or golf course: every Cog out in the facility the toon is in.
            for do in list(self.air.doId2do.values()):
                level = getattr(getattr(do, 'sp', None), 'level', None) \
                    if isinstance(do, DistributedFactorySuitAI) else None
                if level is not None and avId in getattr(level, 'avIdList', []) \
                        and do in getattr(level, 'suits', []):
                    suits.append(do)
        else:
            suits = []
            for part in text.replace(" ", ",").split(","):
                if part.isdigit():
                    suit = self.air.doId2do.get(int(part))
                    if suit is not None:
                        suits.append(suit)
        if not suits:
            return "There are no Cogs to destroy here."
        destroyed = 0
        lastError = None
        for suit in suits:
            error = mgr.destroyCog(suit)
            if error:
                lastError = error
            else:
                destroyed += 1
        if not destroyed:
            return lastError or "No Cogs could be destroyed."
        skipped = len(suits) - destroyed
        result = "Destroyed {0} Cog{1}.".format(destroyed, "" if destroyed == 1 else "s")
        if skipped:
            result += " {0} were busy in battles or flying, or not out yet.".format(skipped)
        return result


class Summon(MagicWord):
    aliases = ["bring", "tptome"]
    desc = "Teleports the target to you. Use it on the zone or server to bring everyone."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    affectRange = [MagicWordConfig.AFFECT_OTHER, MagicWordConfig.AFFECT_BOTH]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.hood import ZoneUtil
        if toon is invoker:
            return None
        zoneId = invoker.zoneId
        self.air.magicWordManager.sendTeleportResponse(
            avId, ZoneUtil.getBranchLoaderName(zoneId), ZoneUtil.getToonWhereName(zoneId), "",
            ZoneUtil.getHoodId(zoneId), zoneId, invoker.doId)
        return "Bringing {0} to you.".format(toon.getName())


class Freeze(MagicWord):
    aliases = ["freezetoon", "icetoon"]
    desc = "Freezes the target in place for some seconds (default 30). Use it again, or 0, to thaw."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    arguments = [("seconds", int, False, -1)]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.admin import FunGlobals
        mgr = _getFunMgr(self)
        if not mgr:
            return "The fun manager isn't running."
        seconds = args[0]
        if seconds < 0:
            seconds = 0 if mgr.isFrozen(avId) else FunGlobals.DEFAULT_FREEZE_TIME
        seconds = min(FunGlobals.MAX_FREEZE_TIME, seconds)
        mgr.freezeToon(avId, seconds)
        if seconds:
            return "Froze {0} for {1} seconds.".format(toon.getName(), seconds)
        return "Thawed {0}.".format(toon.getName())


class DropProp(MagicWord):
    aliases = ["drop", "spawnprop"]
    desc = "Drops something on the target: piano, safe, anvil, weight, sandbag, flowerpot, or a giant " \
           "mickey, minnie, goofy, donald, pluto or daisy."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    arguments = [("prop", str, False, "piano")]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.admin import FunGlobals
        mgr = _getFunMgr(self)
        if not mgr:
            return "The fun manager isn't running."
        name = args[0].lower()
        if name in FunGlobals.DROP_PROPS:
            mgr.playToonEffect(avId, FunGlobals.EFFECT_DROP, prop=name)
            return "Dropped a {0} on {1}!".format(name, toon.getName())
        if name in FunGlobals.GIANT_CHARACTERS:
            mgr.playToonEffect(avId, FunGlobals.EFFECT_GIANT, name=name)
            return "A giant {0} visits {1}!".format(name.capitalize(), toon.getName())
        return "Unknown prop \"{0}\". Try {1}.".format(
            name, ", ".join(list(FunGlobals.DROP_PROPS) + list(FunGlobals.GIANT_CHARACTERS)))


class MagicCat(MagicWord):
    aliases = ["mcat"]
    desc = "Gives the target Magic Cat's look: a black cat in plain blue with a smiley badge over the head."
    advancedDesc = "Sets the target's DNA to a black cat with long legs, a plain blue shirt and plain blue " \
                   "shorts, and black gloves. Black gloves mark the toon for the face badge, which every client " \
                   "with this code draws. The DNA is saved, so the look stays after relogging. " \
                   "Use \"~magicCat off\" to take the badge off (back to white gloves, the rest stays)."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    arguments = [("mode", str, False, "on")]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.toon import ToonDNA
        from toontown.toon import MagicCatFace
        mode = args[0].lower()
        if mode not in ("on", "off"):
            return "Use ~magicCat or ~magicCat off."
        dna = ToonDNA.ToonDNA()
        dna.makeFromNetString(toon.getDNAString())
        MagicCatFace.applyDNA(dna, on=(mode == "on"))
        toon.b_setDNAString(dna.makeNetString())
        if mode == "on":
            return "{0} is now Magic Cat!".format(toon.getName())
        return "Took the Magic Cat badge off {0}.".format(toon.getName())



class Picture(MagicWord):
    aliases = ["pic", "standee"]
    desc = "Replaces the target's whole toon with a flat picture. \"~picture off\" brings the toon back."
    advancedDesc = "Saves a picture name on the target (server side, so everyone sees it and it stays after " \
                   "relogging). Each client loads <name>.png, .jpg or .jpeg from resources/user_images/ " \
                   "(or the folder set by the user-images-dir config) and shows it, toon-sized and facing " \
                   "the camera, in place of the toon's body. Clients without the file see the normal toon."
    execLocation = MagicWordConfig.EXEC_LOC_SERVER
    accessLevel = 'ADMIN'
    arguments = [("name", str, True)]

    def handleWord(self, invoker, avId, toon, *args):
        from toontown.toon import UserPicture
        raw = args[0].strip()
        if raw.lower() in ("off", "none", "clear", "reset"):
            toon.b_setPicture('')
            return "{0} is a toon again.".format(toon.getName())
        name = UserPicture.cleanName(raw)
        if not name:
            return "Picture names can only use letters, numbers, - and _ (up to 40 characters)."
        toon.b_setPicture(name)
        msg = "{0} is now the picture \"{1}\".".format(toon.getName(), name)
        if not UserPicture.findImage(name):
            msg += " (Heads up: no {0}.png/.jpg found in {1} on the server machine.)".format(
                name, UserPicture.getImageDir())
        return msg


# Instantiate all classes defined here to register them.
# A bit hacky, but better than the old system
for item in list(globals().values()):
    if isinstance(item, type) and issubclass(item, MagicWord):
        i = item()
