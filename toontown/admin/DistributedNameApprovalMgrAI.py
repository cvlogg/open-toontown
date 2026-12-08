import json
import os
import re
import time
import traceback

from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI

from otp.otpbase import OTPGlobals
from toontown.admin import NameApprovalGlobals

# Astron writes string fields as quoted dc values inside YAML strings, so the
# line can look like  WishNameState: "\"PENDING\""  or  WishNameState: '"PENDING"'.
PENDING_RE = re.compile(r'^\s*WishNameState\s*:.*\bPENDING\b', re.MULTILINE)


class DistributedNameApprovalMgrAI(DistributedObjectAI):
    """
    Lets admins approve or reject the names Toons typed in Make-a-Toon or with
    the Name Your Toon button.

    The UberDOG puts typed names in the PENDING state and adds them to the
    queue file (see NameApprovalGlobals). This lists that queue to admins and
    judges a name:
      * Toon online on this district: the name is applied (or turned down)
        straight away and the Toon gets a system message.
      * Toon offline: the database is set to APPROVED or REJECTED, so the
        Toon sees "Name Approved" or "Name Rejected" on the Pick-a-Toon screen,
        the same way the original game told players.

    Used by the admin menu's Names tab and the ~approveName, ~rejectName and
    ~pendingNames magic words.
    """
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedNameApprovalMgrAI')

    def __init__(self, air):
        DistributedObjectAI.__init__(self, air)
        self.accessLevel = OTPGlobals.AccessLevelName2Int[NameApprovalGlobals.JUDGE_ACCESS_LEVEL_NAME]
        # avIds with a judgement in flight, so a double click can't apply twice.
        self.judging = set()

    def announceGenerate(self):
        DistributedObjectAI.announceGenerate(self)
        try:
            self.rescanDatabase()
        except Exception:
            self.notify.warning('Could not scan the database for pending names:\n%s' % traceback.format_exc())

    # The database knows Toons as the dc class DistributedToon. The AI's
    # dclassesByName keys it as DistributedToonAI (only the UberDOG has
    # DistributedToonUD), so look it up by its dc name instead.

    def __getToonDClass(self):
        return self.air.getDcFile().getClassByName('DistributedToon')

    def __isToon(self, dclass):
        return dclass is not None and dclass.getName() == 'DistributedToon'

    # Client requests

    def requestPendingNames(self):
        avId = self.air.getAvatarIdFromSender()
        if not self.__checkAccess(avId, 'requestPendingNames'):
            return
        self.sendPendingNames(avId)

    def requestJudgeName(self, targetId, approve):
        avId = self.air.getAvatarIdFromSender()
        if not self.__checkAccess(avId, 'requestJudgeName'):
            return

        def done(success, message):
            self.sendUpdateToAvatarId(avId, 'setJudgeResult', [targetId, success, message])
            self.sendPendingNames(avId)

        self.judgeName(targetId, approve, done)

    def requestRescan(self):
        avId = self.air.getAvatarIdFromSender()
        if not self.__checkAccess(avId, 'requestRescan'):
            return
        self.rescanDatabase(lambda: self.sendPendingNames(avId))

    def sendPendingNames(self, avId):
        self.sendUpdateToAvatarId(avId, 'setPendingNames', [json.dumps(self.getPendingList())])

    def __checkAccess(self, avId, fieldName):
        av = self.air.doId2do.get(avId)
        if not av:
            self.notify.warning('%s: unknown avatar %s' % (fieldName, avId))
            return False
        if av.getAccessLevel() < self.accessLevel:
            self.air.writeServerEvent('suspicious', avId, '%s without access' % fieldName)
            self.notify.warning('%s: avatar %s does not have access' % (fieldName, avId))
            return False
        return True

    # Public API, also used by magic words

    def getPendingList(self):
        """Pending names, oldest first: [{'avId', 'name', 'oldName', 'time', 'online'}]."""
        pending = []
        for avId, entry in NameApprovalGlobals.loadQueue().items():
            pending.append({'avId': avId,
                            'name': entry.get('name', ''),
                            'oldName': entry.get('oldName', ''),
                            'time': entry.get('time', 0),
                            'online': avId in self.air.doId2do})
        pending.sort(key=lambda e: (e['time'], e['avId']))
        return pending

    def findPending(self, target):
        """Finds a queued Toon by avId or by the name it asked for. Returns the avId or None."""
        pending = self.getPendingList()
        target = str(target).strip()
        if target.isdigit():
            avId = int(target)
            return avId if any(e['avId'] == avId for e in pending) else None
        lowered = target.lower()
        for entry in pending:
            if entry['name'].lower() == lowered:
                return entry['avId']
        return None

    def judgeName(self, avId, approve, callback=None):
        """
        Approves or rejects avId's pending name. callback(success, message) is
        called once the database has answered.
        """
        def finish(success, message):
            self.judging.discard(avId)
            if success:
                self.notify.info(message)
            if callback:
                callback(success, message)

        if avId in self.judging:
            if callback:
                callback(False, 'That name is already being approved or rejected.')
            return
        self.judging.add(avId)

        def handleToon(dclass, fields):
            try:
                self.__judgeToon(avId, approve, dclass, fields, finish)
            except Exception:
                self.notify.warning('judgeName failed:\n%s' % traceback.format_exc())
                finish(False, 'Something went wrong; see the AI log.')

        try:
            self.air.dbInterface.queryObject(self.air.dbId, avId, handleToon)
        except Exception:
            self.notify.warning('judgeName query failed:\n%s' % traceback.format_exc())
            finish(False, 'Something went wrong; see the AI log.')

    def __judgeToon(self, avId, approve, dclass, fields, finish):
        if not self.__isToon(dclass):
            NameApprovalGlobals.removeFromQueue(avId)
            finish(False, 'Toon %d was not found, so it was taken off the list.' % avId)
            return

        state = fields.get('WishNameState', [''])[0]
        wishName = fields.get('WishName', [''])[0]
        oldName = fields.get('setName', [''])[0]
        if state != 'PENDING' or not wishName:
            NameApprovalGlobals.removeFromQueue(avId)
            finish(False, '%s is no longer waiting for a name, so it was taken off the list.' % oldName)
            return

        toon = self.air.doId2do.get(avId)
        if toon is not None and hasattr(toon, 'b_setName'):
            # Online on this district: the state server holds the Toon, so
            # change it there; it writes the db fields through to the database.
            if approve:
                toon.b_setName(wishName)
                toon.sendUpdate('WishName', [''])
                toon.sendUpdate('WishNameState', ['LOCKED'])
                toon.d_setSystemMessage(0, 'Your name "%s" was approved!' % wishName)
            else:
                toon.sendUpdate('WishNameState', ['REJECTED'])
                toon.d_setSystemMessage(0, 'Your name "%s" was not approved. You can pick a new one from the '
                                           'Pick-a-Toon screen.' % wishName)
            NameApprovalGlobals.removeFromQueue(avId)
            finish(True, '%s "%s" (Toon %d, online).' % ('Approved' if approve else 'Rejected', wishName, avId))
            return

        # Offline: leave it for the Pick-a-Toon screen to show and acknowledge.
        newState = 'APPROVED' if approve else 'REJECTED'

        def handleUpdated(failedFields):
            try:
                handleUpdatedInner(failedFields)
            except Exception:
                self.notify.warning('judgeName update failed:\n%s' % traceback.format_exc())
                finish(False, 'Something went wrong; see the AI log.')

        def handleUpdatedInner(failedFields):
            if failedFields:
                NameApprovalGlobals.removeFromQueue(avId)
                finish(False, '%s changed while this was being judged; refresh and try again.' % oldName)
                return
            NameApprovalGlobals.removeFromQueue(avId)
            finish(True, '%s "%s" (Toon %d). They will see it on the Pick-a-Toon screen.' %
                   ('Approved' if approve else 'Rejected', wishName, avId))

        self.air.dbInterface.updateObject(self.air.dbId, avId, self.__getToonDClass(),
                                          # Astron needs the same keys in both, so WishName is
                                          # written back unchanged; it guards against a retype.
                                          {'WishNameState': (newState,), 'WishName': (wishName,)},
                                          {'WishNameState': ('PENDING',), 'WishName': (wishName,)},
                                          handleUpdated)

    # Backfill

    def rescanDatabase(self, callback=None):
        """
        Adds Toons the database has as PENDING to the queue, for names typed
        before the queue file existed. Checks every Toon online on this
        district, plus every Toon in Astron's YAML database folder.
        """
        folder = config.GetString('name-approval-db-folder', NameApprovalGlobals.DEFAULT_ASTRON_DB_FOLDER)
        queued = NameApprovalGlobals.loadQueue()
        # Toons online on this district are always checked, so this works
        # even when the database isn't YAML or lives somewhere else.
        candidates = [avId for avId, do in list(self.air.doId2do.items())
                      if hasattr(do, 'b_setName') and hasattr(do, 'getAccessLevel') and avId not in queued]
        if os.path.isdir(folder):
            for fileName in os.listdir(folder):
                base, ext = os.path.splitext(fileName)
                if ext != '.yaml' or not base.isdigit() or int(base) in queued:
                    continue
                try:
                    with open(os.path.join(folder, fileName), 'r') as f:
                        text = f.read()
                except OSError:
                    continue
                if PENDING_RE.search(text) and int(base) not in candidates:
                    candidates.append(int(base))

        if not candidates:
            if callback:
                callback()
            return

        remaining = set(candidates)

        def checked(avId):
            remaining.discard(avId)
            if not remaining and callback:
                callback()

        for avId in candidates:
            def handleToon(dclass, fields, avId=avId):
                try:
                    if self.__isToon(dclass) and fields.get('WishNameState', [''])[0] == 'PENDING' and \
                            fields.get('WishName', [''])[0]:
                        NameApprovalGlobals.addToQueue(avId, fields['WishName'][0], fields.get('setName', [''])[0])
                        self.notify.info('Found pending name %r for Toon %d.' % (fields['WishName'][0], avId))
                except Exception:
                    # A database callback must never take the district down.
                    self.notify.warning('Rescan of Toon %d failed:\n%s' % (avId, traceback.format_exc()))
                try:
                    checked(avId)
                except Exception:
                    self.notify.warning('Rescan callback failed:\n%s' % traceback.format_exc())

            self.air.dbInterface.queryObject(self.air.dbId, avId, handleToon)
