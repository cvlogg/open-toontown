"""Client side of the delete-toon SOS cards (Professor Poof, Lucky Lou).

When the local toon calls the card, the battle movie marks the toon here. The
server knocks the toon out like any battle loss. As soon as the toon is back
on its feet walking around (out of the battle), we leave to Pick-A-Toon, and
when the toon list arrives we send the normal delete request for it, so its
slot shows "Make A Toon".

Lucky Lou (bait and switch) maxes the toon instead. Once the toon is back in
a playground and walking around, Lou shows up a few seconds later, says
gotcha, and the toon is deleted the same way.
"""
from direct.directnotify import DirectNotifyGlobal
from direct.task import Task

notify = DirectNotifyGlobal.directNotify.newCategory('SOSToonDelete')
WATCH_TASK = 'sosToonDeleteWatch'
_pendingAvId = 0
BAIT_TASK = 'sosBaitAndSwitchWatch'
BAIT_DELAY = 6.0
_bait = {}


def markLocalToonForDelete():
    global _pendingAvId
    if not hasattr(base, 'localAvatar'):
        return
    _pendingAvId = base.localAvatar.doId
    notify.info('Toon %s will be deleted after the battle.' % _pendingAvId)
    taskMgr.remove(WATCH_TASK)
    taskMgr.doMethodLater(0.5, __watch, WATCH_TASK)


def markLocalToonForBait(npcId):
    if not hasattr(base, 'localAvatar'):
        return
    _bait.clear()
    _bait.update({'avId': base.localAvatar.doId, 'npcId': npcId, 'readyTime': None})
    notify.info('Lucky Lou will come back for toon %s in a playground.' % base.localAvatar.doId)
    taskMgr.remove(BAIT_TASK)
    taskMgr.doMethodLater(0.5, __watchBait, BAIT_TASK)


def __walkingPlace():
    if not hasattr(base, 'localAvatar') or not base.cr.playGame:
        return None
    place = base.cr.playGame.getPlace()
    if place is None or not hasattr(place, 'fsm'):
        return None
    state = place.fsm.getCurrentState()
    if state is None or state.getName() != 'walk':
        return None
    return place


def __inPlayground():
    from toontown.hood import ZoneUtil
    zoneId = base.localAvatar.zoneId
    return ZoneUtil.isPlayground(zoneId) and ZoneUtil.getWhereName(zoneId, False) != 'cogHQExterior'


def __watchBait(task):
    if not _bait or not hasattr(base, 'localAvatar') or base.localAvatar.doId != _bait['avId']:
        _bait.clear()
        return Task.done
    place = __walkingPlace()
    if place is None or not __inPlayground():
        _bait['readyTime'] = None
        return Task.again
    now = globalClock.getFrameTime()
    if _bait['readyTime'] is None:
        _bait['readyTime'] = now
        return Task.again
    if now - _bait['readyTime'] < BAIT_DELAY:
        return Task.again
    __startReveal(place)
    return Task.done


def __startReveal(place):
    global _pendingAvId
    from direct.interval.IntervalGlobal import Sequence, Func, Wait, ActorInterval
    from panda3d.core import Point3, Vec3
    from panda3d.otp import CFSpeech, CFTimeout
    from toontown.toon import NPCToons
    from toontown.toonbase import TTLocalizer
    toon = base.localAvatar
    npcId = _bait['npcId']
    _pendingAvId = _bait['avId']
    _bait.clear()
    place.fsm.request('stopped')
    npc = NPCToons.createLocalNPC(npcId)
    if npc is None:
        __leaveToDelete()
        return
    npc.reparentTo(render)
    npc.setPos(toon, Point3(0, 5, 0))
    npc.headsUp(toon)
    toon.headsUp(npc)
    # Side-on two shot of Lou and the toon, so his speech bubble is in view.
    toon.stopUpdateSmartCamera()
    camera.wrtReparentTo(render)
    midpoint = (toon.getPos(render) + npc.getPos(render)) * 0.5
    # Pulled back and aimed above their heads so the speech bubble fits.
    camera.setPos(toon, Point3(-12, 2.5, 5.0))
    camera.lookAt(Point3(midpoint[0], midpoint[1], midpoint[2] + 4.0))
    npc.pose('teleport', npc.getNumFrames('teleport') - 1)
    glitch = Sequence()
    for i in range(6):
        glitch.append(Func(toon.hide))
        glitch.append(Wait(0.12))
        glitch.append(Func(toon.show))
        glitch.append(Wait(0.12 + 0.04 * i))
    reveal = Sequence(
        npc.getTeleportInTrack(),
        # Like the battle SOS movie: nametags and chat bubbles only show for
        # an active avatar, and a locally made NPC is not active until this.
        Func(npc.addActive),
        Func(npc.loop, 'neutral'),
        Func(npc.setChatAbsolute, TTLocalizer.SOSBaitAndSwitchReveal % toon.getName(), CFSpeech | CFTimeout),
        Wait(3.5),
        Func(npc.setChatAbsolute, TTLocalizer.SOSBaitAndSwitchGoodbye, CFSpeech | CFTimeout),
        glitch,
        Func(toon.show),
        Func(npc.clearChat),
        Func(npc.removeActive),
        Func(npc.detachNode),
        Func(npc.delete),
        # Leave on a later frame, not from inside this interval.
        Func(taskMgr.doMethodLater, 0.1, __leaveToDeleteTask, 'sosBaitAndSwitchLeave'),
        name='sosBaitAndSwitchReveal')
    reveal.start()


def __leaveToDeleteTask(task):
    __leaveToDelete()
    return Task.done


def __leaveToDelete():
    place = base.cr.playGame.getPlace() if base.cr.playGame else None
    if place is not None and hasattr(place, 'fsm'):
        place.fsm.request('final')
    base.cr.gameFSM.request('closeShard')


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
    __leaveToDelete()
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
    taskMgr.remove(BAIT_TASK)
    _bait.clear()
    for av in avList:
        if av.id == avId:
            notify.info('Deleting toon %s (%s).' % (avId, av.name))
            # Leave the chooseAvatar state on the next frame, not from inside its enter.
            taskMgr.doMethodLater(0.0, __requestDelete, 'sosToonDeleteRequest', extraArgs=[loginFSM, av])
            return True
    return False
