"""
Admin tool: the Fun tab.

Every button sends a magic word to the AI, so chat and the menu do the same
thing and the AI's magic word access checks apply to both. Words that act on
a Toon go to the target picked at the top of the tab: you, the Toon whose
name tag you clicked last, everyone in your zone, or everyone on the district.
Words about the place (sky, weather, Cog buildings and so on) always act
where you are.
"""

import re

from panda3d.core import TextNode

from direct.directnotify import DirectNotifyGlobal
from direct.gui.DirectGui import DGG, DirectEntry
from direct.showbase.DirectObject import DirectObject
from direct.showbase.InputStateGlobal import inputState

from otp.otpbase import OTPGlobals
from toontown.admin.AdminMenu import (BUTTON_ACTIVE_COLOR, BUTTON_COLOR, TEXT_COLOR, AdminTool, makeButton,
                                      makeLabel)
from toontown.spellbook import MagicWordConfig
from toontown.toonbase import ToontownGlobals

notify = DirectNotifyGlobal.directNotify.newCategory('FunTool')

TARGET_ME = 'me'
TARGET_CLICKED = 'clicked'
TARGET_ZONE = 'zone'
TARGET_SERVER = 'server'
TARGETS = [(TARGET_ME, 'Me'), (TARGET_CLICKED, 'Clicked'), (TARGET_ZONE, 'Zone'), (TARGET_SERVER, 'Server')]

BLOCK_KEY_RE = re.compile(r'^tb(\d+):')


def _nearestBlock():
    """The street building block nearest the local avatar, from the loaded layout view, or 0."""
    mgr = getattr(base.cr, 'buildingLayoutMgr', None)
    view = mgr.getCurrentView() if mgr else None
    if not view:
        return 0
    here = base.localAvatar.getPos(view.root)
    best, bestDist = 0, None
    for key in view.getKeys():
        match = BLOCK_KEY_RE.match(key)
        if not match:
            continue
        dist = (view.getRootPos(key) - here).lengthSquared()
        if bestDist is None or dist < bestDist:
            best, bestDist = int(match.group(1)), dist
    return best


class Action:
    """
    One row of the Fun tab: a word sent with the chosen option, if any.
    word is a format string; {0} is the option and {block} the nearest street building.
    """

    def __init__(self, label, word, options=None, targeted=True, needsBlock=False):
        self.label = label
        self.needsBlock = needsBlock
        self.word = word
        self.options = options or []
        self.targeted = targeted
        self.index = 0

    def getOption(self):
        return self.options[self.index] if self.options else None

    def nextOption(self):
        if self.options:
            self.index = (self.index + 1) % len(self.options)

    def getText(self):
        text = self.label
        if self.options:
            text = '%s: %s' % (text, self.getOption()[0])
        if not self.targeted:
            text += ' (here)'
        return text

    def getWord(self):
        option = self.getOption()
        value = option[1] if option else ''
        word = self.word.replace('{block}', '{{block}}').replace('{cogs}', '{{cogs}}').format(value)
        if '{cogs}' in word:
            which = self.getOption()[1]
            ids = 'all' if which == 'all' else _cogIds(which)
            if not ids:
                return None
            word = word.replace('{cogs}', ids)
        if '{clicked}' in word:
            avId = _clickedWanderToon()
            if not avId:
                return None
            word = word.replace('{clicked}', str(avId))
        if '{block}' in word:
            block = _nearestBlock()
            if not block and self.needsBlock:
                return None
            word = word.replace('{block}', str(block))
        return word


def _clickedWanderToon():
    """The doId of the wandering NPC Toon whose name tag was clicked last, or 0."""
    mwm = getattr(base.cr, 'magicWordManager', None)
    avId = getattr(mwm, 'lastClickedAvId', 0) if mwm else 0
    av = base.cr.doId2do.get(avId) if avId else None
    return avId if getattr(av, 'isWanderToon', False) else 0


def _cogIds(which):
    """
    Comma-separated doIds of Cogs that can be destroyed: walking street and
    playground Cogs, and Cogs out in a factory, mint, DA office or golf course
    that aren't in a battle. The nearest one, or every one nearby. '' if none.
    """
    from toontown.admin import FunGlobals
    try:
        from toontown.suit.DistributedSuit import DistributedSuit
        from toontown.suit.DistributedPlaygroundSuit import DistributedPlaygroundSuit
        from toontown.suit.DistributedFactorySuit import DistributedFactorySuit
    except Exception:
        return ''
    here = base.localAvatar.getPos(render)
    found = []
    for do in list(base.cr.doId2do.values()):
        if isinstance(do, DistributedFactorySuit):
            state = do.fsm.getCurrentState().getName() if getattr(do, 'fsm', None) else 'Off'
            ok = state in ('Walk', 'Chase', 'Return') and not getattr(do, 'reserve', 0) \
                and not do.isHidden()
        elif isinstance(do, DistributedPlaygroundSuit):
            ok = do.fsm is not None and do.fsm.getCurrentState().getName() == 'Walk'
        else:
            ok = isinstance(do, DistributedSuit) and getattr(do, 'pathState', 1) == 1
        if ok and not do.isEmpty():
            dist = (do.getPos(render) - here).length()
            found.append((dist, do.doId))
    found.sort()
    if which == 'nearest':
        found = found[:1]
    else:
        found = [f for f in found if f[0] <= FunGlobals.NEARBY_COG_DISTANCE]
    return ','.join(str(doId) for dist, doId in found)


def _opts(*names):
    return [(name, name) for name in names]


def _makeCategories():
    from toontown.admin import FunGlobals
    from toontown.suit import SuitDNA
    cogOptions = [('random', 'random'), ('skelecogs', 'random 200 skeleton')]
    cogOptions += [(name, name) for name in SuitDNA.suitHeadTypes]
    cogOptions.append(('stop', 'stop'))
    depts = _opts('sellbot', 'cashbot', 'lawbot', 'bossbot')
    return [
        ('Toons', [
            Action('Size', 'toonSize {0}', _opts('giant', 'big', 'small', 'tiny', 'normal')),
            Action('Species', 'species {0}', _opts('random', *FunGlobals.SPECIES.keys())),
            Action('Look', 'cheesy {0}', _opts(*FunGlobals.CHEESY_EFFECTS.keys())[1:] + _opts('normal')),
            Action('Gravity', 'gravity {0}', _opts('low', 'moon', 'heavy', 'normal')),
            Action('Speed', 'speed {0}', _opts('super', 'fast', 'slow', 'normal')),
            Action('Dance!', 'dance'),
        ]),
        ('World', [
            Action('Sky', 'sky {0}', _opts('night', 'dusk', 'day', 'spooky', 'normal'), targeted=False),
            Action('Weather', 'weather {0}', _opts('rain', 'snow', 'clear'), targeted=False),
            Action('Holiday', 'holiday {0}', _opts(*FunGlobals.HOLIDAYS.keys()) + _opts('none'), targeted=False),
            Action('Rain jellybeans', 'beanRain', targeted=False),
            Action('Fireworks', 'fireworks {0}', _opts('newyear', 'summer', 'combo'), targeted=False),
            Action('NPC toons', 'npcToons {0}',
                   [('on', 'on'), ('off', 'off'), ('few', '4 3'), ('more', '12 8'), ('crowd', '20 14')],
                   targeted=False),
            Action('NPC mood', 'npcMood {0}',
                   [('clicked sad', 'sad {clicked}'), ('clicked cheer', 'cheer {clicked}'),
                    ('all here sad', 'sad zone'), ('all here cheer', 'cheer zone'),
                    ('everywhere sad', 'sad all'), ('everywhere cheer', 'cheer all')],
                   targeted=False),
        ]),
        ('Cogs', [
            Action('Destroy Cogs', 'destroyCogs {cogs}',
                   [('nearest', 'nearest'), ('nearby', 'nearby'), ('all here', 'all')],
                   targeted=False),
            Action('Invasion', 'invasion {0}', cogOptions, targeted=False),
            Action('Cog building', 'cogBuilding {0} 0 {block}', [('random', 'random')] + depts, targeted=False),
            Action('Free building', 'reclaimBuilding {0}', [('nearest', '{block}'), ('all', '0')],
                   targeted=False, needsBlock=True),
            Action('Cog suit', 'cogSuit {0}', depts + _opts('off')),
            Action('Playground Cogs', 'playgroundCogs {0}',
                   [('on', 'on'), ('off', 'off'), ('few', '2'), ('more', '8'), ('swarm', '16')],
                   targeted=False),
        ]),
        ('Pranks', [
            Action('Drop', 'dropProp {0}', _opts(*FunGlobals.DROP_PROPS.keys())),
            Action('Giant', 'dropProp {0}', _opts(*FunGlobals.GIANT_CHARACTERS.keys())),
            Action('Freeze / thaw', 'freeze'),
            Action('Bring to me', 'summon'),
        ]),
        ('Admin', [
            Action('Fly (space up, shift down)', 'fly', targeted=False),
            Action('Invisible (ghost)', 'ghost'),
            Action('Free camera', 'oobe', targeted=False),
            Action('Give jellybeans', 'giveBeans {0}', _opts('100', '1000', '5000')),
            Action('Restock gags', 'gags'),
        ]),
    ]


class FunTool(AdminTool):
    name = 'Fun'
    notify = notify

    def __init__(self, menu):
        AdminTool.__init__(self, menu)
        self.categories = _makeCategories()
        self.categoryIndex = 0
        self.target = TARGET_ME
        self.clickedAvId = 0
        self.widgets = []
        self.categoryButtons = []
        self.targetButtons = {}
        self.rowWidgets = []
        self.targetLabel = None
        self.statusLabel = None
        self.entry = None

    def enter(self, panel):
        AdminTool.enter(self, panel)
        mwm = getattr(base.cr, 'magicWordManager', None)
        self.clickedAvId = getattr(mwm, 'lastClickedAvId', 0) if mwm else 0
        self.accept(MagicWordConfig.CLICKED_NAMETAG_MESSAGE_NAME, self.__handleClickedNametag)
        self.categoryButtons = []
        for i, (name, actions) in enumerate(self.categories):
            button = makeButton(panel, name, self.selectCategory, (0.1 + 0.165 * i, 0, -0.03), width=0.155,
                                extraArgs=[i], scale=0.038)
            self.categoryButtons.append(button)
            self.widgets.append(button)
        self.widgets.append(makeLabel(panel, 'Target:', (0.04, 0, -0.115), scale=0.035))
        self.targetButtons = {}
        for i, (target, text) in enumerate(TARGETS):
            button = makeButton(panel, text, self.selectTarget, (0.245 + 0.155 * i, 0, -0.115), width=0.145,
                                extraArgs=[target], scale=0.035)
            self.targetButtons[target] = button
            self.widgets.append(button)
        self.targetLabel = makeLabel(panel, '', (0.04, 0, -0.165), scale=0.028, wordwrap=26)
        self.widgets.append(self.targetLabel)
        self.statusLabel = makeLabel(panel, '', (0.04, 0, -0.78), scale=0.03, wordwrap=27)
        self.widgets.append(self.statusLabel)
        self.selectTarget(self.target)
        self.selectCategory(self.categoryIndex)

    def exit(self):
        self.__clearRows()
        for widget in self.widgets:
            widget.destroy()
        self.widgets = []
        self.categoryButtons = []
        self.targetButtons = {}
        self.targetLabel = None
        self.statusLabel = None
        AdminTool.exit(self)

    # Layout

    def selectCategory(self, index):
        self.categoryIndex = index
        for i, button in enumerate(self.categoryButtons):
            button['frameColor'] = BUTTON_ACTIVE_COLOR if i == index else BUTTON_COLOR
        self.__clearRows()
        name, actions = self.categories[index]
        y = -0.24
        for action in actions:
            if action.options:
                option = makeButton(self.panel, action.getText(), self.__cycle, (0.3, 0, y), width=0.52,
                                    extraArgs=[action], scale=0.036)
                go = makeButton(self.panel, 'Go', self.run, (0.7, 0, y), width=0.2, extraArgs=[action], scale=0.036)
                action.button = option
                self.rowWidgets.extend([option, go])
            else:
                button = makeButton(self.panel, action.getText(), self.run, (0.43, 0, y), width=0.78,
                                    extraArgs=[action], scale=0.036)
                self.rowWidgets.append(button)
            y -= 0.072
        if name == 'Admin':
            self.entry = DirectEntry(
                parent=self.panel, relief=DGG.SUNKEN, frameColor=(0.9, 0.9, 0.95, 1), scale=0.035,
                pos=(0.05, 0, y - 0.01), width=15, numLines=1, focus=0, initialText='',
                text_font=ToontownGlobals.getInterfaceFont(), command=self.__announce,
                backgroundFocus=0)
            send = makeButton(self.panel, 'Announce', self.__announce, (0.7, 0, y), width=0.2, scale=0.032)
            self.rowWidgets.extend([self.entry, send])
        self.__updateTargetLabel()

    def __clearRows(self):
        for widget in self.rowWidgets:
            widget.destroy()
        self.rowWidgets = []
        self.entry = None
        for name, actions in self.categories:
            for action in actions:
                action.button = None

    def __cycle(self, action):
        action.nextOption()
        if getattr(action, 'button', None):
            action.button['text'] = action.getText()

    def selectTarget(self, target):
        self.target = target
        for key, button in self.targetButtons.items():
            button['frameColor'] = BUTTON_ACTIVE_COLOR if key == target else BUTTON_COLOR
        self.__updateTargetLabel()

    def __handleClickedNametag(self, avatar):
        if avatar is not None and hasattr(avatar, 'getDoId'):
            self.clickedAvId = avatar.getDoId()
            self.__updateTargetLabel()

    def __getClickedName(self):
        av = base.cr.doId2do.get(self.clickedAvId) if self.clickedAvId else None
        return av.getName() if av is not None and hasattr(av, 'getName') else None

    def __updateTargetLabel(self):
        if not self.targetLabel:
            return
        if self.target == TARGET_CLICKED:
            name = self.__getClickedName()
            text = 'Acting on %s.' % name if name else "Click a Toon's name tag to pick them."
        elif self.target == TARGET_ZONE:
            text = 'Acting on everyone in this zone.'
        elif self.target == TARGET_SERVER:
            text = 'Acting on everyone on this district.'
        else:
            text = 'Acting on you.'
        self.targetLabel['text'] = text + ' Rows marked (here) always act where you are.'

    def setStatus(self, text):
        if self.statusLabel:
            self.statusLabel['text'] = text

    # Sending

    def run(self, action):
        word = action.getWord()
        if word is None:
            if '{cogs}' in action.word:
                self.setStatus('There are no Cogs near you to destroy (Cogs in a battle are skipped).')
            elif '{clicked}' in (action.getOption() or ('', ''))[1]:
                self.setStatus("Click an NPC Toon's name tag first.")
            else:
                self.setStatus('Stand near a building on a street first.')
            return
        self.sendWord(word, action.targeted)

    def __announce(self, text=None):
        if self.entry is None:
            return
        text = self.entry.get().strip()
        if not text:
            self.setStatus('Type the announcement first.')
            return
        self.entry.enterText('')
        self.sendWord('announce ' + text, False)

    def sendWord(self, word, targeted):
        """Sends a magic word as if typed in chat, aimed at the chosen target. Returns False if it wasn't sent."""
        mwm = getattr(base.cr, 'magicWordManager', None)
        if mwm is None:
            self.setStatus('Magic words are not available.')
            return False
        target = self.target if targeted else TARGET_ME
        avId = 0
        affectRange, affectType = MagicWordConfig.AFFECT_SELF, MagicWordConfig.AFFECT_NORMAL
        if target == TARGET_CLICKED:
            avId = self.clickedAvId
            if not avId or avId not in base.cr.doId2do:
                self.setStatus("Click a Toon's name tag first.")
                return False
            if avId == base.localAvatar.doId:
                avId = 0
            else:
                affectRange = MagicWordConfig.AFFECT_OTHER
        elif target == TARGET_ZONE:
            affectRange, affectType = MagicWordConfig.AFFECT_BOTH, MagicWordConfig.AFFECT_ZONE
        elif target == TARGET_SERVER:
            affectRange, affectType = MagicWordConfig.AFFECT_BOTH, MagicWordConfig.AFFECT_SERVER
        if base.localAvatar.getTransitioning():
            self.setStatus("Wait until you've finished teleporting.")
            return False
        mwm.sendUpdate('requestExecuteMagicWord', [affectRange, affectType, -1, avId, word])
        self.setStatus('Sent ~%s' % word)
        return True


# Flying, for the ~fly magic word

FLY_CONTROLS = 'adminFly'
_flyTokens = []
_flyListener = DirectObject()


def isFlying():
    try:
        return base.localAvatar.controlManager.currentControlsName == FLY_CONTROLS
    except AttributeError:
        return False


def toggleFly():
    """Switches the local avatar between flying and walking. Returns True if now flying."""
    av = base.localAvatar
    cm = av.controlManager
    if isFlying():
        stopFly()
        return False
    if cm.get(FLY_CONTROLS) is None:
        from direct.controls.DevWalker import DevWalker
        walker = DevWalker()
        walker.setWalkSpeed(OTPGlobals.ToonForwardSpeed * 1.5, OTPGlobals.ToonJumpForce,
                            OTPGlobals.ToonReverseSpeed * 1.5, OTPGlobals.ToonRotateSpeed)
        cm.add(walker, FLY_CONTROLS)
    # DevWalker moves avatarNodePath, which only initializeCollisions sets (it has no collisions to set up).
    cm.get(FLY_CONTROLS).avatarNodePath = av
    _flyTokens.append(inputState.watch('levitateUp', 'space', 'space-up'))
    _flyTokens.append(inputState.watch('levitateDown', 'shift', 'shift-up'))
    cm.use(FLY_CONTROLS, av)
    # Teleports and tunnels switch back to walking on their own; let go of the keys when they do.
    _flyListener.acceptOnce('use-walk-controls', _releaseFlyKeys)
    return True


def stopFly():
    _releaseFlyKeys()
    if isFlying():
        base.localAvatar.controlManager.use('walk', base.localAvatar)


def _releaseFlyKeys(*args):
    _flyListener.ignoreAll()
    while _flyTokens:
        _flyTokens.pop().release()
