import json
import traceback
import time

from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI

from toontown.admin import FunGlobals


class DistributedAdminFunMgrAI(DistributedObjectAI):
    """
    Carries the admin menu's Fun tab effects to every client.

    Two tables are kept in RAM and broadcast whole whenever they change, so a
    client that logs in later sees the same thing:
      * toon states: per toon size, gravity, speed and freeze, applied by
        every client (size, freeze tint) and by the toon's own client
        (gravity, speed, freeze controls),
      * world states: per playground sky and weather.
    One-off effects (a piano falling on a toon, raining jellybeans) are sent
    with playToonEffect and are not remembered.

    Nothing here is saved: a district restart clears it all. The magic words
    in MagicWordIndex call these methods after their own access checks.
    """
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedAdminFunMgrAI')

    def __init__(self, air):
        DistributedObjectAI.__init__(self, air)
        # {avId: {key: value}}
        self.toonStates = {}
        # {hoodId: {'sky': mode, 'weather': mode}}
        self.worldStates = {}

    def delete(self):
        for avId in list(self.toonStates.keys()):
            self.ignore(self.air.getAvatarExitEvent(avId))
        self.toonStates = {}
        self.worldStates = {}
        DistributedObjectAI.delete(self)

    # Required fields

    def getToonStates(self):
        return json.dumps({str(avId): state for avId, state in self.toonStates.items()})

    def getWorldStates(self):
        return json.dumps({str(hoodId): state for hoodId, state in self.worldStates.items()})

    # Toon states

    def setToonState(self, avId, key, value):
        """Sets one state value for a toon; None (or the default) clears it."""
        state = self.toonStates.get(avId, {})
        if value is None:
            state.pop(key, None)
        else:
            state[key] = value
        if state:
            if avId not in self.toonStates:
                self.acceptOnce(self.air.getAvatarExitEvent(avId), self.__handleAvatarExit, extraArgs=[avId])
            self.toonStates[avId] = state
        elif avId in self.toonStates:
            del self.toonStates[avId]
            self.ignore(self.air.getAvatarExitEvent(avId))
        self.sendUpdate('setToonStates', [self.getToonStates()])

    def getToonState(self, avId, key, default=None):
        return self.toonStates.get(avId, {}).get(key, default)

    def setToonSize(self, avId, size):
        self.setToonState(avId, FunGlobals.STATE_SIZE, None if size == 1.0 else size)

    def setToonGravity(self, avId, gravity):
        self.setToonState(avId, FunGlobals.STATE_GRAVITY, None if gravity == 1.0 else gravity)

    def setToonSpeed(self, avId, speed):
        self.setToonState(avId, FunGlobals.STATE_SPEED, None if speed == 1.0 else speed)

    def isFrozen(self, avId):
        return self.getToonState(avId, FunGlobals.STATE_FROZEN_UNTIL, 0) > time.time()

    def freezeToon(self, avId, seconds):
        """Freezes a toon for some seconds (0 thaws). The toon's client thaws itself when the time is up."""
        taskName = self.uniqueName('thaw-%d' % avId)
        taskMgr.remove(taskName)
        if seconds <= 0:
            self.setToonState(avId, FunGlobals.STATE_FROZEN_UNTIL, None)
            return
        self.setToonState(avId, FunGlobals.STATE_FROZEN_UNTIL, time.time() + seconds)
        taskMgr.doMethodLater(seconds, self.__thaw, taskName, extraArgs=[avId])

    def __thaw(self, avId):
        self.setToonState(avId, FunGlobals.STATE_FROZEN_UNTIL, None)

    def __handleAvatarExit(self, avId):
        taskMgr.remove(self.uniqueName('thaw-%d' % avId))
        if avId in self.toonStates:
            del self.toonStates[avId]
            self.sendUpdate('setToonStates', [self.getToonStates()])

    # World states

    def setWorldState(self, hoodId, key, value):
        state = self.worldStates.setdefault(hoodId, {})
        if value is None:
            state.pop(key, None)
        else:
            state[key] = value
        if not state:
            del self.worldStates[hoodId]
        self.sendUpdate('setWorldStates', [self.getWorldStates()])

    def getWorldState(self, hoodId, key, default=None):
        return self.worldStates.get(hoodId, {}).get(key, default)

    # Destroying Cogs

    def destroyCog(self, suit):
        """
        Defeats a walking street Cog where it stands: every client plays its defeated
        animation, then the suit planner removes it and sends a new one in later.
        Returns an error string or None.
        """
        from toontown.suit.DistributedSuitAI import DistributedSuitAI
        from toontown.suit.DistributedPlaygroundSuitAI import DistributedPlaygroundSuitAI
        from toontown.suit.DistributedFactorySuitAI import DistributedFactorySuitAI
        if isinstance(suit, DistributedFactorySuitAI):
            # Factories, mints, DA offices and golf courses (Mint and Stage suits subclass this).
            error = self.__checkFacilityCog(suit)
            if error:
                return error
            suit.adminDying = True
            cell = self.__takeOutOfLevel(suit)
            self.playToonEffect(suit.doId, FunGlobals.EFFECT_COG_DEATH)
            taskMgr.doMethodLater(FunGlobals.COG_DEATH_TIME, self.__removeDeadFacilityCog,
                                  self.uniqueName('cogDeath-%d' % suit.doId), extraArgs=[suit, cell])
            return None
        if isinstance(suit, DistributedPlaygroundSuitAI) and suit.sp:
            if getattr(suit, 'adminDying', False):
                return 'That Cog is already going down.'
            if not suit.isWalking():
                return 'That Cog is busy (in a battle or flying).'
            suit.adminDying = True
            suit.stopForAdmin()
        else:
            if not isinstance(suit, DistributedSuitAI) or not suit.sp:
                return 'Not a street Cog.'
            if getattr(suit, 'adminDying', False):
                return 'That Cog is already going down.'
            if suit.pathState != 1:
                return 'That Cog is busy (in a battle or flying).'
            suit.adminDying = True
            # Stop it walking first, so its move task can't run once it is gone (see dropCog).
            suit.stopTasks()
            suit.b_setPathState(0)
        self.playToonEffect(suit.doId, FunGlobals.EFFECT_COG_DEATH)
        taskMgr.doMethodLater(FunGlobals.COG_DEATH_TIME, self.__removeDeadCog,
                              self.uniqueName('cogDeath-%d' % suit.doId), extraArgs=[suit])
        return None

    def __removeDeadCog(self, suit):
        if suit.doId in self.air.doId2do and suit.sp:
            suit.sp.removeSuit(suit)

    @staticmethod
    def __checkFacilityCog(suit):
        planner = getattr(suit, 'sp', None)
        level = getattr(planner, 'level', None)
        if level is None or getattr(suit, 'factoryGone', 0):
            return 'Not a Cog in a facility.'
        if getattr(suit, 'adminDying', False):
            return 'That Cog is already going down.'
        if suit not in getattr(level, 'suits', []):
            return "That Cog hasn't come out yet."
        cell = suit.getBattleCellIndex()
        if cell is not None and planner.battleMgr.cellHasBattle(cell):
            return 'That Cog is in a battle.'
        return None

    def __takeOutOfLevel(self, suit):
        """
        Takes a facility Cog out of its level right away, the way losing a battle
        would: out of the level's Cog list and out of its battle cell, so no
        battle can start with it or pull it in while it plays its defeat.
        Returns the cell it was in.
        """
        planner = suit.sp
        level = planner.level
        cell = suit.getBattleCellIndex()
        if suit in level.suits:
            level.suits.remove(suit)
        suit.setBattleCellIndex(None)
        try:
            level.d_setSuits()
        except Exception:
            self.notify.warning('Could not update the facility Cog list:\n%s' % traceback.format_exc())
        return cell

    def __removeDeadFacilityCog(self, suit, cell):
        """
        Removes a defeated facility Cog. Once its battle cell has no Cogs left,
        the cell's battle blocker opens, so the doors and barriers it guards let
        toons through. No battle rewards or credit are given.
        """
        if suit.doId not in self.air.doId2do:
            return
        planner = suit.sp
        if getattr(suit, 'factoryGone', 0) or getattr(planner, 'level', None) is None:
            # The facility closed during the animation. It no longer lists this Cog, so delete it here.
            suit.factoryIsGoingDown()
            suit.requestDelete()
            return
        if cell is not None and not planner.battleCellId2suits.get(cell) \
                and not planner.battleMgr.cellHasBattle(cell):
            blocker = planner.battleMgr.battleBlockers.get(cell)
            if blocker is not None and blocker.getActive():
                blocker.b_setBattleFinished()
        planner.removeSuit(suit)

    # One-off effects

    def playToonEffect(self, avId, effect, **args):
        self.sendUpdate('playToonEffect', [avId, effect, json.dumps(args)])
