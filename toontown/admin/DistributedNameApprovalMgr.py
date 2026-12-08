import json

from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObject import DistributedObject

LIST_CHANGED_EVENT = 'nameApprovalListChanged'
JUDGE_RESULT_EVENT = 'nameApprovalJudgeResult'


class DistributedNameApprovalMgr(DistributedObject):
    """
    Client side of name approval, used by the admin menu's Names tab. The AI
    checks access on every request; see DistributedNameApprovalMgrAI.
    """
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedNameApprovalMgr')
    neverDisable = 1

    def __init__(self, cr):
        DistributedObject.__init__(self, cr)
        self.pending = []

    def announceGenerate(self):
        DistributedObject.announceGenerate(self)
        self.cr.nameApprovalMgr = self

    def disable(self):
        if getattr(self.cr, 'nameApprovalMgr', None) is self:
            self.cr.nameApprovalMgr = None
        DistributedObject.disable(self)

    def getPending(self):
        return self.pending

    def d_requestPendingNames(self):
        self.sendUpdate('requestPendingNames', [])

    def d_requestJudgeName(self, avId, approve):
        self.sendUpdate('requestJudgeName', [avId, bool(approve)])

    def d_requestRescan(self):
        self.sendUpdate('requestRescan', [])

    def setPendingNames(self, data):
        try:
            self.pending = [e for e in json.loads(data) if isinstance(e, dict)]
        except (ValueError, TypeError):
            self.notify.warning('Bad pending names: %r' % data)
            self.pending = []
        messenger.send(LIST_CHANGED_EVENT, [self.pending])

    def setJudgeResult(self, avId, success, message):
        messenger.send(JUDGE_RESULT_EVENT, [avId, success, message])
