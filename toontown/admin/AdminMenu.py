"""
The admin menu, in its own desktop window outside the Toontown window.

Open it with F8 or the ~adminMenu (~am) magic word. It is only available to
avatars at ADMIN access or above; the AI still checks every request a tool
sends, so the menu itself grants nothing.

Like the Python Injector, the window is a Tkinter window living in the game's
own process: Panda's task manager pumps the Tk event loop every frame, so the
tools run on the game's main thread. The window holds the tabs, buttons and
status text; clicking and dragging objects still happens in the game window.

The menu is a list of tools. A tool is an AdminTool subclass: it gets a Tk
frame to put its controls in and is entered and exited as the admin switches
tabs or closes the menu. To add one, subclass AdminTool and add it to
AdminMenu.ToolClasses.
"""

import sys
import traceback

from direct.directnotify import DirectNotifyGlobal
from direct.showbase.DirectObject import DirectObject

from otp.otpbase import OTPGlobals

MENU_HOTKEY = 'f8'
MENU_ACCESS_LEVEL = OTPGlobals.AccessLevelName2Int['ADMIN']
TASK_NAME = 'adminMenuTkLoop'

WINDOW_SIZE = '470x640'
BUTTON_COLOR = None  # The platform's normal button colour.
BUTTON_ACTIVE_COLOR = '#f5b335'
HINT_COLOR = '#666666'
WRAP = 430


def getUiFont(size=10, bold=False):
    return ('Segoe UI' if sys.platform == 'win32' else 'Helvetica', size, 'bold' if bold else 'normal')


def makeButton(parent, text, command, extraArgs=None, width=None, **kw):
    """A Tk button that calls command(*extraArgs). The caller places it with grid or pack."""
    import tkinter as tk
    args = list(extraArgs or [])
    options = dict(text=text, command=lambda: command(*args), font=getUiFont())
    if width:
        options['width'] = width
    options.update(kw)
    return tk.Button(parent, **options)


def makeLabel(parent, text, wrap=WRAP, size=10, bold=False, fg=None):
    import tkinter as tk
    options = dict(text=text, anchor='w', justify=tk.LEFT, wraplength=wrap, font=getUiFont(size, bold))
    if fg:
        options['fg'] = fg
    return tk.Label(parent, **options)


def setActive(button, active):
    """Shows a tab or choice button as the selected one."""
    import tkinter as tk
    if active:
        button.configure(bg=BUTTON_ACTIVE_COLOR, activebackground=BUTTON_ACTIVE_COLOR, relief=tk.SUNKEN)
    else:
        default = button.master.cget('bg')
        button.configure(bg=default, activebackground=default, relief=tk.RAISED)


def destroyWidgets(widgets):
    """Destroys Tk widgets, ignoring ones Tk already tore down with the window."""
    for widget in widgets:
        try:
            widget.destroy()
        except Exception:
            pass


def isOverGui():
    """True when the mouse is over an in-game DirectGui widget, so world clicks should be ignored."""
    return base.mouseWatcherNode.hasMouse() and base.mouseWatcherNode.getOverRegion() is not None


class AdminTool(DirectObject):
    """Base class for admin menu tools. panel is the Tk frame the tool draws into."""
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
        self.ToolClasses = [BuildingMoverTool, FunTool]
        self.tk = None
        self.window = None
        self.ownsLoop = False
        self.toolButtons = []
        self.toolPanel = None
        self.tools = []
        self.currentTool = None
        self.onTop = None
        # Why the last open() failed, for the magic word to show.
        self.lastError = None

    @staticmethod
    def canOpen():
        try:
            accessLevel = localAvatar.getAccessLevel()
        except NameError:
            return False
        mgr = getattr(base.cr, 'buildingLayoutMgr', None)
        return accessLevel >= MENU_ACCESS_LEVEL or bool(mgr and mgr.canEdit())

    def isOpen(self):
        return self.window is not None

    def toggle(self):
        if self.isOpen():
            self.close()
        else:
            self.open()

    def open(self):
        self.lastError = None
        if self.isOpen():
            self.bringToFront()
            return True
        if not self.canOpen():
            self.lastError = "You don't have access to the admin menu."
            return False
        try:
            import tkinter as tk
        except ImportError:
            self.lastError = "Can't open the admin menu: this Python has no Tkinter. " \
                             "Reinstall Python with the 'tcl/tk and IDLE' option ticked."
            return False
        try:
            self.__makeWindow(tk)
        except Exception as e:
            self.notify.warning('Could not open the admin menu window:\n%s' % traceback.format_exc())
            self.lastError = "Couldn't open the admin menu window: %s" % e
            self.__destroyWindow()
            return False
        return True

    def __makeWindow(self, tk):
        self.tk = tk
        # Reuse Panda's own Tk root when the game was started with want-tk; it already pumps it.
        tkRoot = getattr(base, 'tkRoot', None)
        self.ownsLoop = tkRoot is None
        self.window = tk.Tk() if tkRoot is None else tk.Toplevel(tkRoot)
        self.window.title('Admin Menu')
        self.window.geometry(WINDOW_SIZE)
        self.window.minsize(400, 480)
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        # F8 closes the menu from this window too, since the game doesn't see keys while it has focus.
        self.window.bind('<F8>', lambda e: self.close())

        header = tk.Frame(self.window)
        header.pack(side=tk.TOP, fill=tk.X, padx=8, pady=(8, 2))
        makeLabel(header, 'Admin Menu', size=14, bold=True).pack(side=tk.LEFT)
        self.onTop = tk.BooleanVar(master=self.window, value=True)
        tk.Checkbutton(header, text='Always on top', variable=self.onTop, font=getUiFont(),
                       command=self.updateOnTop).pack(side=tk.RIGHT)

        tabs = tk.Frame(self.window)
        tabs.pack(side=tk.TOP, fill=tk.X, padx=8, pady=4)
        self.tools = [cls(self) for cls in self.ToolClasses]
        self.toolButtons = []
        for i, tool in enumerate(self.tools):
            button = makeButton(tabs, tool.name, self.selectTool, extraArgs=[i], font=getUiFont(11, True))
            button.grid(row=0, column=i, sticky='ew', padx=(0 if i == 0 else 4, 0))
            tabs.grid_columnconfigure(i, weight=1, uniform='tabs')
            self.toolButtons.append(button)

        tk.Frame(self.window, height=2, bd=1, relief=tk.SUNKEN).pack(side=tk.TOP, fill=tk.X, padx=8, pady=4)
        self.toolPanel = tk.Frame(self.window)
        self.toolPanel.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=8, pady=(2, 8))

        self.updateOnTop()
        if self.ownsLoop:
            taskMgr.add(self.__tkLoop, TASK_NAME)
        self.accept(localAvatar.uniqueName('disable'), self.close)
        if self.tools:
            self.selectTool(0)

    def __tkLoop(self, task):
        if self.window is None:
            return task.done
        try:
            self.window.update()
            if not self.window.winfo_exists():
                raise self.tk.TclError('window destroyed')
        except self.tk.TclError:
            # Tk itself shut the window down; tidy up the tools.
            self.window = None
            self.close()
            return task.done
        return task.cont

    def updateOnTop(self):
        if self.window is not None and self.onTop is not None:
            self.window.attributes('-topmost', bool(self.onTop.get()))

    def bringToFront(self):
        if self.window is None:
            return
        try:
            self.window.deiconify()
            self.window.lift()
            self.window.focus_force()
        except self.tk.TclError:
            pass

    def close(self):
        if self.window is None and not self.tools:
            return
        self.__exitCurrentTool()
        for tool in self.tools:
            try:
                tool.destroy()
            except Exception:
                self.notify.warning('Error closing %s:\n%s' % (tool.name, traceback.format_exc()))
        self.tools = []
        self.toolButtons = []
        self.toolPanel = None
        self.__destroyWindow()
        self.ignoreAll()

    def __destroyWindow(self):
        taskMgr.remove(TASK_NAME)
        window, self.window = self.window, None
        if window is not None:
            try:
                window.destroy()
            except Exception:
                pass

    def selectTool(self, index):
        self.__exitCurrentTool()
        for child in self.toolPanel.winfo_children():
            child.destroy()
        for i, button in enumerate(self.toolButtons):
            setActive(button, i == index)
        self.currentTool = self.tools[index]
        self.currentTool.enter(self.toolPanel)

    def __exitCurrentTool(self):
        if self.currentTool:
            try:
                self.currentTool.exit()
            except Exception:
                self.notify.warning('Error leaving %s:\n%s' % (self.currentTool.name, traceback.format_exc()))
            self.currentTool = None


_menu = None


def getAdminMenu():
    global _menu
    if _menu is None:
        _menu = AdminMenu()
    return _menu


def toggleAdminMenu():
    """Hotkey and magic word entry point. Returns False if the menu could not be opened (see lastError)."""
    menu = getAdminMenu()
    if menu.isOpen():
        menu.close()
        return True
    return menu.open()


class AdminMenuHotkey(DirectObject):
    """Listens for the menu hotkey. Use installHotkey/uninstallHotkey so only one ever exists."""

    def __init__(self):
        DirectObject.__init__(self)
        self.accept(MENU_HOTKEY, self.__toggle)

    def __toggle(self):
        if not AdminMenu.canOpen():
            return
        if not toggleAdminMenu() and _menu is not None and _menu.lastError:
            try:
                localAvatar.setSystemMessage(0, _menu.lastError)
            except Exception:
                pass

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
