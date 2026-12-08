"""
Admin tool: the Names tab.

Lists the names Toons typed that are waiting for approval, oldest first, with
Approve and Reject buttons. A Toon that is online on this district gets its
name (or the rejection) straight away; an offline Toon finds out on the
Pick-a-Toon screen next time it logs in. The list refreshes itself while the
tab is open.
"""

import time

from panda3d.core import TextNode

from toontown.admin import NameApprovalGlobals
from toontown.admin.AdminMenu import AdminTool, makeButton, makeLabel
from toontown.admin.DistributedNameApprovalMgr import JUDGE_RESULT_EVENT, LIST_CHANGED_EVENT

REFRESH_TASK = 'nameApprovalToolRefresh'
REFRESH_PERIOD = 10.0
ROW_HEIGHT = 0.1
APPROVE_COLOR = (0.7, 1.3, 0.7, 1)
REJECT_COLOR = (1.3, 0.7, 0.7, 1)


def _age(seconds):
    seconds = max(0, int(time.time() - seconds))
    if seconds < 60:
        return 'just now'
    if seconds < 3600:
        return '%dm ago' % (seconds // 60)
    if seconds < 86400:
        return '%dh ago' % (seconds // 3600)
    return '%dd ago' % (seconds // 86400)


class NameApprovalTool(AdminTool):
    name = 'Names'

    def __init__(self, menu):
        AdminTool.__init__(self, menu)
        self.widgets = []
        self.rowWidgets = []
        self.page = 0
        self.countLabel = None
        self.pageLabel = None
        self.statusLabel = None

    def __getMgr(self):
        return getattr(base.cr, 'nameApprovalMgr', None)

    def enter(self, panel):
        AdminTool.enter(self, panel)
        self.countLabel = makeLabel(panel, '', (0.04, 0, -0.04), scale=0.04)
        self.widgets.append(self.countLabel)
        self.widgets.append(makeButton(panel, 'Refresh', self.refresh, (0.57, 0, -0.035), width=0.16, scale=0.032))
        self.widgets.append(makeButton(panel, 'Rescan', self.rescan, (0.75, 0, -0.035), width=0.16, scale=0.032))
        y = -0.15 - ROW_HEIGHT * NameApprovalGlobals.NAMES_PER_PAGE
        self.widgets.append(makeButton(panel, '< Prev', self.changePage, (0.14, 0, y), width=0.18, scale=0.032,
                                       extraArgs=[-1]))
        self.pageLabel = makeLabel(panel, '', (0.43, 0, y), scale=0.032, align=TextNode.ACenter)
        self.widgets.append(self.pageLabel)
        self.widgets.append(makeButton(panel, 'Next >', self.changePage, (0.72, 0, y), width=0.18, scale=0.032,
                                       extraArgs=[1]))
        self.statusLabel = makeLabel(panel, '', (0.04, 0, y - 0.07), scale=0.03, wordwrap=27)
        self.widgets.append(self.statusLabel)
        self.accept(LIST_CHANGED_EVENT, self.__handleList)
        self.accept(JUDGE_RESULT_EVENT, self.__handleResult)
        mgr = self.__getMgr()
        if mgr:
            self.__showList(mgr.getPending())
        self.refresh()
        taskMgr.doMethodLater(REFRESH_PERIOD, self.__refreshTask, REFRESH_TASK)

    def exit(self):
        taskMgr.remove(REFRESH_TASK)
        self.__clearRows()
        for widget in self.widgets:
            widget.destroy()
        self.widgets = []
        self.countLabel = None
        self.pageLabel = None
        self.statusLabel = None
        AdminTool.exit(self)

    # Requests

    def refresh(self):
        mgr = self.__getMgr()
        if not mgr:
            self.__setStatus('Name approval is not running on this district.')
            return
        mgr.d_requestPendingNames()

    def rescan(self):
        mgr = self.__getMgr()
        if mgr:
            mgr.d_requestRescan()
            self.__setStatus('Looking through the database for names waiting...')

    def judge(self, avId, name, approve):
        mgr = self.__getMgr()
        if not mgr:
            return
        mgr.d_requestJudgeName(avId, approve)
        self.__setStatus('%s "%s"...' % ('Approving' if approve else 'Rejecting', name))

    def changePage(self, delta):
        self.page += delta
        mgr = self.__getMgr()
        self.__showList(mgr.getPending() if mgr else [])

    def __refreshTask(self, task):
        if self.panel is None:
            return task.done
        self.refresh()
        return task.again

    # Responses

    def __handleList(self, pending):
        if self.panel is not None:
            self.__showList(pending)
            if self.statusLabel and self.statusLabel['text'].startswith('Looking'):
                self.__setStatus('Rescan done: %d waiting.' % len(pending))

    def __handleResult(self, avId, success, message):
        self.__setStatus(message)

    def __setStatus(self, text):
        if self.statusLabel:
            self.statusLabel['text'] = text

    # Layout

    def __clearRows(self):
        for widget in self.rowWidgets:
            widget.destroy()
        self.rowWidgets = []

    def __showList(self, pending):
        self.__clearRows()
        perPage = NameApprovalGlobals.NAMES_PER_PAGE
        pages = max(1, (len(pending) + perPage - 1) // perPage)
        self.page = max(0, min(self.page, pages - 1))
        if not pending:
            self.countLabel['text'] = 'No names waiting'
        elif len(pending) == 1:
            self.countLabel['text'] = '1 name waiting'
        else:
            self.countLabel['text'] = '%d names waiting' % len(pending)
        self.pageLabel['text'] = 'Page %d of %d' % (self.page + 1, pages)
        start = self.page * perPage
        for i, entry in enumerate(pending[start:start + perPage]):
            y = -0.13 - ROW_HEIGHT * i
            avId = entry.get('avId', 0)
            name = entry.get('name', '')
            details = 'now %s' % (entry.get('oldName') or '?')
            details += '  |  %s' % _age(entry.get('time', 0))
            if entry.get('online'):
                details += '  |  online'
            self.rowWidgets.append(makeLabel(self.panel, name, (0.04, 0, y), scale=0.04))
            self.rowWidgets.append(makeLabel(self.panel, details, (0.04, 0, y - 0.04), scale=0.026))
            approve = makeButton(self.panel, 'Approve', self.judge, (0.6, 0, y - 0.01), width=0.15, scale=0.03,
                                 extraArgs=[avId, name, True])
            approve.setColorScale(*APPROVE_COLOR)
            reject = makeButton(self.panel, 'Reject', self.judge, (0.765, 0, y - 0.01), width=0.15, scale=0.03,
                                extraArgs=[avId, name, False])
            reject.setColorScale(*REJECT_COLOR)
            self.rowWidgets.extend([approve, reject])
