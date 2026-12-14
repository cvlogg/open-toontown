"""Client side of the delete-toon SOS card (Professor Poof).

When the local toon calls the card, the battle movie marks the toon here. The
server knocks the toon out like any battle loss. As soon as the toon is back
on its feet walking around (out of the battle), we leave to Pick-A-Toon, and
when the toon list arrives we send the normal delete request for it, so its
slot shows "Make A Toon".
"""
from direct.directnotify import DirectNotifyGlobal
from direct.task import Task

notify = DirectNotifyGlobal.directNotify.newCategory('SOSToonDelete')
WATCH_TASK = 'sosToonDeleteWatch'
_pendingAvId = 0


def markLocalToonForDelete():
    global _pendingAvId
    if not hasattr(base, 'localAvatar'):
        return
    _pendingAvId = base.localAvatar.doId
    notify.info('Toon %s will be deleted after the battle.' % _pendingAvId)
    taskMgr.remove(WATCH_TASK)
    taskMgr.doMethodLater(0.5, __watch, WATCH_TASK)


def __watch(task):
    if not _pendingAvId or not hasattr(base, 'localAvatar'):
        return Task.done
    place = base.cr.playGame.getPlace() if base.cr.playGame else None
    if place is None or not hasattr(place, 'fsm'):
        return Task.again
    state = place.fsm.getCurrentState()
    if state is None or state.getName() != 'walk':
        # Still in the battle, going sad, or teleporting: wait.
        return Task.again
    if base.localAvatar.getDelayDeleteCount() != 0:
        return Task.again
    notify.info('Leaving to Pick-A-Toon to delete toon %s.' % _pendingAvId)
    place.fsm.request('final')
    base.cr.gameFSM.request('closeShard')
    return Task.done


def __requestDelete(loginFSM, av):
    if loginFSM.getCurrentState().getName() == 'chooseAvatar':
        loginFSM.request('waitForDeleteAvatarResponse', [av])
    return Task.done


def handleAvatarList(avList, loginFSM):
    """Called when Pick-A-Toon opens. Returns True if a delete was started."""
    global _pendingAvId
    if not _pendingAvId:
        return False
    avId = _pendingAvId
    _pendingAvId = 0
    taskMgr.remove(WATCH_TASK)
    for av in avList:
        if av.id == avId:
            notify.info('Deleting toon %s (%s).' % (avId, av.name))
            # Leave the chooseAvatar state on the next frame, not from inside its enter.
            taskMgr.doMethodLater(0.0, __requestDelete, 'sosToonDeleteRequest', extraArgs=[loginFSM, av])
            return True
    return False
