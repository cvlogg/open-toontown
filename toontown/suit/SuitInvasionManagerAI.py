from direct.directnotify import DirectNotifyGlobal

from toontown.toonbase import ToontownGlobals


class SuitInvasionManagerAI:
    """
    Runs Cog invasions on this district. While one is running, every Cog the
    suit planners create is the invading type, until that many have been
    created; then the invasion ends. Started from the ~invasion magic word
    (the admin menu's Fun tab) or a Toon's Cog invasion summons.
    """
    notify = DirectNotifyGlobal.directNotify.newCategory('SuitInvasionManagerAI')

    def __init__(self, air):
        self.air = air
        self.invading = False
        self.cogType = None
        self.numCogs = 0
        self.skeleton = False

    def getInvadingCog(self):
        if not self.invading:
            return None, 0
        self.numCogs -= 1
        if self.numCogs <= 0:
            # Let this Cog be the last one, then end on the next frame.
            taskMgr.doMethodLater(0, self.__endTask, 'suitInvasionEnd')
        return self.cogType, self.skeleton

    def getInvading(self):
        return self.invading

    def startInvasion(self, cogType, numCogs, skeleton):
        if self.invading:
            return False
        self.invading = True
        self.cogType = cogType
        self.numCogs = numCogs
        self.skeleton = bool(skeleton)
        self.__notifyToons(ToontownGlobals.SuitInvasionBegin)
        self.__flyAwayStreetCogs()
        return True

    def stopInvasion(self):
        if not self.invading:
            return
        taskMgr.remove('suitInvasionEnd')
        self.__notifyToons(ToontownGlobals.SuitInvasionEnd)
        self.invading = False
        self.cogType = None
        self.numCogs = 0
        self.skeleton = False

    def __endTask(self, task=None):
        self.stopInvasion()

    def __notifyToons(self, msgType):
        newsManager = getattr(self.air, 'newsManager', None)
        if newsManager:
            newsManager.sendUpdate('setInvasionStatus', [msgType, self.cogType, max(0, self.numCogs),
                                                         int(self.skeleton)])

    def __flyAwayStreetCogs(self):
        # Send the Cogs already walking the streets away, so the planners bring in invaders.
        for sp in list(self.air.suitPlanners.values()):
            for suit in list(getattr(sp, 'suitList', [])):
                try:
                    if suit.pathState == 1:
                        suit.flyAwayNow()
                except Exception:
                    self.notify.warning('Could not send Cog %s away.' % getattr(suit, 'doId', '?'))
