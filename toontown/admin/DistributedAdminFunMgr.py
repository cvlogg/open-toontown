import json

from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObject import DistributedObject

from otp.otpbase import OTPGlobals

from toontown.admin import FunEffects, FunGlobals

UPDATE_PERIOD = 0.25


class DistributedAdminFunMgr(DistributedObject):
    """
    Client side of the Fun tab. Applies the AI's toon and world states and
    plays its one-off effects. See DistributedAdminFunMgrAI.

    The states are applied from a short repeating task rather than once, so
    toons that walk in later, zone changes and places that reset the walk
    speed all pick them up again.
    """
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedAdminFunMgr')
    neverDisable = 1

    def __init__(self, cr):
        DistributedObject.__init__(self, cr)
        self.toonStates = {}
        self.worldStates = {}
        # {avId: size} and {avId} of what this client has applied to toons.
        self.appliedSizes = {}
        self.appliedFrozen = set()
        self.worldLook = FunEffects.WorldLook()
        # Local avatar movement we changed, so it can be put back.
        self.baseGravity = None
        self.appliedSpeed = 1.0
        self.frozeControls = False

    def announceGenerate(self):
        DistributedObject.announceGenerate(self)
        self.cr.adminFunMgr = self
        taskMgr.add(self.__update, self.uniqueName('adminFunUpdate'))

    def disable(self):
        taskMgr.remove(self.uniqueName('adminFunUpdate'))
        self.toonStates = {}
        self.worldStates = {}
        self.__applyToons()
        self.__applyLocal()
        self.worldLook.destroy()
        FunEffects.stopAll()
        if getattr(self.cr, 'adminFunMgr', None) is self:
            self.cr.adminFunMgr = None
        DistributedObject.disable(self)

    # Fields

    def setToonStates(self, data):
        try:
            self.toonStates = {int(avId): state for avId, state in json.loads(data).items()}
        except (ValueError, TypeError, AttributeError):
            self.notify.warning('Bad toon states: %r' % data)
            return
        if self.isGenerated():
            self.__applyAll()

    def setWorldStates(self, data):
        try:
            self.worldStates = {int(hoodId): state for hoodId, state in json.loads(data).items()}
        except (ValueError, TypeError, AttributeError):
            self.notify.warning('Bad world states: %r' % data)
            return
        if self.isGenerated():
            self.__applyWorld()

    def playToonEffect(self, avId, effect, data):
        toon = self.cr.doId2do.get(avId)
        if toon is None or toon.isEmpty() or toon.isHidden():
            return
        if effect == FunGlobals.EFFECT_COG_DEATH:
            try:
                FunEffects.cogDeath(toon)
            except Exception:
                self.notify.warning('Cog death effect failed.')
                import traceback
                traceback.print_exc()
            return
        try:
            args = json.loads(data) if data else {}
        except ValueError:
            args = {}
        try:
            if effect == FunGlobals.EFFECT_DROP:
                FunEffects.dropProp(toon, args.get('prop', 'piano'), lambda: self.getToonSize(avId))
            elif effect == FunGlobals.EFFECT_GIANT:
                FunEffects.giantCharacter(toon, args.get('name', 'mickey'))
            elif effect == FunGlobals.EFFECT_BEAN_RAIN:
                FunEffects.beanRain(toon)
            else:
                self.notify.warning('Unknown toon effect %s.' % effect)
        except Exception:
            # A missing model must not take the client down.
            self.notify.warning('Toon effect %s failed.' % effect)
            import traceback
            traceback.print_exc()

    # Queries

    def getToonState(self, avId, key, default=None):
        return self.toonStates.get(avId, {}).get(key, default)

    def getToonSize(self, avId):
        return self.getToonState(avId, FunGlobals.STATE_SIZE, 1.0)

    def isFrozen(self, avId):
        return FunGlobals.STATE_FROZEN_UNTIL in self.toonStates.get(avId, {})

    def getWorldState(self, hoodId, key, default=None):
        return self.worldStates.get(hoodId, {}).get(key, default)

    # Applying

    def __update(self, task):
        task.delayTime = UPDATE_PERIOD
        self.__applyAll()
        return task.again

    def __applyAll(self):
        self.__applyToons()
        self.__applyLocal()
        self.__applyWorld()

    def __getToons(self):
        from toontown.toon.DistributedToon import DistributedToon
        return [do for do in list(self.cr.doId2do.values()) if isinstance(do, DistributedToon)]

    def __applyToons(self):
        seen = set()
        for toon in self.__getToons():
            avId = toon.doId
            seen.add(avId)
            size = self.getToonSize(avId)
            if self.appliedSizes.get(avId, 1.0) != size:
                if FunEffects.applyToonSize(toon, size):
                    if size == 1.0:
                        self.appliedSizes.pop(avId, None)
                    else:
                        self.appliedSizes[avId] = size
            frozen = self.isFrozen(avId)
            if frozen != (avId in self.appliedFrozen):
                if FunEffects.applyFrozenLook(toon, frozen):
                    if frozen:
                        self.appliedFrozen.add(avId)
                    else:
                        self.appliedFrozen.discard(avId)
        for avId in list(self.appliedSizes.keys()):
            if avId not in seen:
                del self.appliedSizes[avId]
        self.appliedFrozen &= seen

    def __applyLocal(self):
        try:
            av = base.localAvatar
        except AttributeError:
            return
        if av is None or not hasattr(av, 'controlManager'):
            return
        avId = av.doId
        walk = av.controlManager.get('walk')

        # Gravity: a multiple of the walker's own gravity.
        gravity = self.getToonState(avId, FunGlobals.STATE_GRAVITY, 1.0)
        lifter = getattr(walk, 'lifter', None) if walk else None
        if lifter is not None:
            if self.baseGravity is None:
                if gravity != 1.0:
                    self.baseGravity = lifter.getGravity()
                    lifter.setGravity(self.baseGravity * gravity)
            else:
                want = self.baseGravity * gravity
                if abs(lifter.getGravity() - want) > 0.001:
                    lifter.setGravity(want)
                if gravity == 1.0:
                    self.baseGravity = None

        # Speed: places reset the walk speed when they change state, so keep it set.
        speed = self.getToonState(avId, FunGlobals.STATE_SPEED, 1.0)
        if speed != 1.0:
            forward = OTPGlobals.ToonForwardSpeed * speed
            if walk is not None and getattr(walk, 'avatarControlForwardSpeed', None) != forward:
                av.controlManager.setSpeeds(forward, OTPGlobals.ToonJumpForce, OTPGlobals.ToonReverseSpeed * speed,
                                            OTPGlobals.ToonRotateSpeed * min(speed, 2.0))
            self.appliedSpeed = speed
        elif self.appliedSpeed != 1.0:
            av.setWalkSpeedNormal()
            self.appliedSpeed = 1.0

        # Freeze: no walking until the AI thaws us.
        if self.isFrozen(avId):
            if getattr(av, 'avatarControlsEnabled', 0):
                av.disableAvatarControls()
                self.frozeControls = True
                try:
                    av.b_setAnimState('neutral', 1.0)
                except Exception:
                    pass
        elif self.frozeControls:
            self.frozeControls = False
            place = base.cr.playGame.getPlace() if base.cr.playGame else None
            try:
                inWalk = place is not None and place.fsm.getCurrentState().getName() == 'walk'
            except Exception:
                inWalk = False
            if inWalk:
                av.enableAvatarControls()

    def __applyWorld(self):
        hood = getattr(self.cr.playGame, 'hood', None) if self.cr.playGame else None
        hoodId = None
        if hood is not None:
            try:
                from toontown.hood import ZoneUtil
                hoodId = ZoneUtil.getCanonicalHoodId(base.localAvatar.zoneId)
            except Exception:
                hoodId = None
        sky = self.getWorldState(hoodId, 'sky', 'normal') if hoodId else 'normal'
        weather = self.getWorldState(hoodId, 'weather', 'clear') if hoodId else 'clear'
        if sky == 'normal' and weather == 'clear':
            hood = None
        try:
            self.worldLook.set(hood, sky, weather)
        except Exception:
            self.notify.warning('Could not show sky %s / weather %s.' % (sky, weather))
            import traceback
            traceback.print_exc()
            try:
                self.worldLook.destroy()
            except Exception:
                pass
            self.worldLook = FunEffects.WorldLook()
