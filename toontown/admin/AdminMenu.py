"""
The in-game admin menu.

Open it with F6 or the ~adminMenu magic word. It is only available to
avatars at ADMIN access or above; the AI still checks every request a tool
sends, so the menu itself grants nothing.

The menu is a list of tools. A tool is an AdminTool subclass: it gets a
panel to draw its controls into and is entered and exited as the admin
switches tools or closes the menu. To add one, subclass AdminTool and add it
to AdminMenu.ToolClasses.
"""

from panda3d.core import TextNode

from direct.directnotify import DirectNotifyGlobal
from direct.gui.DirectGui import DGG, DirectButton, DirectFrame, DirectLabel
from direct.showbase.DirectObject import DirectObject

from otp.otpbase import OTPGlobals
from toontown.toonbase import ToontownGlobals

MENU_HOTKEY = 'f6'
MENU_ACCESS_LEVEL = OTPGlobals.AccessLevelName2Int['ADMIN']

PANEL_COLOR = (0.12, 0.14, 0.2, 0.96)
BUTTON_COLOR = (0.28, 0.33, 0.45, 1)
BUTTON_ACTIVE_COLOR = (0.95, 0.7, 0.2, 1)
TEXT_COLOR = (1, 1, 1, 1)

# The menu draws above all other 2D GUI, including the margin nametags and
# whisper bubbles (aspect2d sort 1) and SpeedChat/popups (the gui-popup bin).
TOP_SORT = 10000
TOP_BIN = ('gui-popup', 10000)
FOLLOW_TASK = 'adminMenuFollowCorner'


def makeButton(parent, text, command, pos, width=0.36, extraArgs=None, scale=0.045):
    """A flat button sized for the admin panels; width is in aspect2d units."""
    return DirectButton(
        parent=parent, relief=DGG.FLAT, frameColor=BUTTON_COLOR,
        frameSize=(-width / 2 / scale, width / 2 / scale, -0.55, 1.05),
        text=text, text_fg=TEXT_COLOR, text_font=ToontownGlobals.getInterfaceFont(),
        scale=scale, pos=pos, command=command, extraArgs=extraArgs or [],
        pressEffect=1, rolloverSound=None)


def makeLabel(parent, text, pos, scale=0.04, align=TextNode.ALeft, wordwrap=None):
    return DirectLabel(
        parent=parent, relief=None, text=text, text_fg=TEXT_COLOR, text_align=align,
        text_font=ToontownGlobals.getInterfaceFont(), text_wordwrap=wordwrap,
        scale=scale, pos=pos)


def isOverGui():
    """True when the mouse is over a DirectGui widget, so world clicks should be ignored."""
    return base.mouseWatcherNode.hasMouse() and base.mouseWatcherNode.getOverRegion() is not None


class AdminTool(DirectObject):
    """Base class for admin menu tools."""
    name = 'Tool'

    def __init__(self, menu):
        DirectObject.__init__(self)
        self.menu = menu
        self.panel = None

    def enter(self, panel):
        self.panel = panel

    def exit(self):
        self.ignoreAll()
        self.panel = None

    def destroy(self):
        self.exit()
        self.menu = None


class AdminMenu(DirectObject):
    notify = DirectNotifyGlobal.directNotify.newCategory('AdminMenu')

    def __init__(self):
        DirectObject.__init__(self)
        from toontown.admin.BuildingMoverTool import BuildingMoverTool
        from toontown.admin.FunTool import FunTool
        from toontown.admin.NameApprovalTool import NameApprovalTool
        self.ToolClasses = [BuildingMoverTool, FunTool, NameApprovalTool]
        self.frame = None
        self.root = None
        self.toolButtons = []
        self.toolPanel = None
        self.tools = []
        self.currentTool = None

    @staticmethod
    def canOpen():
        try:
            accessLevel = localAvatar.getAccessLevel()
        except NameError:
            return False
        mgr = getattr(base.cr, 'buildingLayoutMgr', None)
        return accessLevel >= MENU_ACCESS_LEVEL or bool(mgr and mgr.canEdit())

    def isOpen(self):
        return self.frame is not None

    def toggle(self):
        if self.isOpen():
            self.close()
        else:
            self.open()

    def open(self):
        if self.isOpen():
            return True
        if not self.canOpen():
            return False
        # Our own node under aspect2d with a high sort, so it is drawn (and takes
        # clicks) after everything else; it tracks the top-left corner itself.
        self.root = base.aspect2d.attachNewNode('adminMenuTop', TOP_SORT)
        self.root.setBin(*TOP_BIN)
        self.__followCorner()
        taskMgr.add(self.__followCornerTask, FOLLOW_TASK)
        # Each extra row of tool buttons pushes the tool panel down, so grow the frame to match.
        rows = (len(self.ToolClasses) + 1) // 2
        self.frame = DirectFrame(
            parent=self.root, relief=DGG.FLAT, frameColor=PANEL_COLOR,
            frameSize=(0, 0.86, -0.96 - 0.08 * rows, 0), pos=(0.03, 0, -0.2))
        makeLabel(self.frame, 'Admin Menu', (0.04, 0, -0.07), scale=0.055)
        closeButton = makeButton(self.frame, 'X', self.close, (0.79, 0, -0.065), width=0.08)
        closeButton.setColorScale(1, 0.7, 0.7, 1)
        self.toolButtons = []
        self.tools = [cls(self) for cls in self.ToolClasses]
        for i, tool in enumerate(self.tools):
            button = makeButton(self.frame, tool.name, self.selectTool, (0.21 + 0.4 * (i % 2), 0, -0.16 - 0.08 * (i // 2)),
                                extraArgs=[i])
            self.toolButtons.append(button)
        rows = (len(self.tools) + 1) // 2
        self.toolPanel = DirectFrame(parent=self.frame, relief=None, pos=(0, 0, -0.14 - 0.08 * rows))
        self.accept(localAvatar.uniqueName('disable'), self.close)
        if self.tools:
            self.selectTool(0)
        return True

    def close(self):
        if not self.isOpen():
            return
        self.__exitCurrentTool()
        for tool in self.tools:
            tool.destroy()
        self.tools = []
        self.toolButtons = []
        self.frame.destroy()
        self.frame = None
        self.toolPanel = None
        taskMgr.remove(FOLLOW_TASK)
        if self.root is not None:
            self.root.removeNode()
            self.root = None
        self.ignoreAll()

    def __followCorner(self):
        self.root.setPos(base.a2dTopLeft.getPos())

    def __followCornerTask(self, task):
        if self.root is None:
            return task.done
        self.__followCorner()
        return task.cont

    def selectTool(self, index):
        self.__exitCurrentTool()
        for i, button in enumerate(self.toolButtons):
            button['frameColor'] = BUTTON_ACTIVE_COLOR if i == index else BUTTON_COLOR
        self.currentTool = self.tools[index]
        self.currentTool.enter(self.toolPanel)

    def __exitCurrentTool(self):
        if self.currentTool:
            self.currentTool.exit()
            self.currentTool = None


_menu = None


def getAdminMenu():
    global _menu
    if _menu is None:
        _menu = AdminMenu()
    return _menu


def toggleAdminMenu():
    """Hotkey and magic word entry point. Returns False if the local avatar may not open it."""
    if not AdminMenu.canOpen():
        return False
    getAdminMenu().toggle()
    return True


class AdminMenuHotkey(DirectObject):
    """Listens for the menu hotkey. Use installHotkey/uninstallHotkey so only one ever exists."""

    def __init__(self):
        DirectObject.__init__(self)
        self.accept(MENU_HOTKEY, toggleAdminMenu)

    def destroy(self):
        self.ignoreAll()


_hotkey = None


def installHotkey():
    global _hotkey
    if _hotkey is None:
        _hotkey = AdminMenuHotkey()


def uninstallHotkey():
    global _hotkey
    if _hotkey is not None:
        _hotkey.destroy()
        _hotkey = None
    if _menu is not None:
        _menu.close()
