"""
On-screen Python code injector for developers and admins.

Opened with the ~in Magic Word (see Injector in MagicWordIndex). Code typed in the
panel runs inside this client, in a namespace that persists between runs and has
base, render, aspect2d, localAvatar and cr already defined. The value of a bare
expression is shown like the Python REPL does, print() output is shown in the
panel, and any exception is shown as a traceback instead of crashing the game.

The Examples button loads ready-made snippets into the code box.
Drag the title bar to move the panel; the _ button minimizes it to just the title bar.

Keys while typing in the panel:
  Enter           new line
  Shift+Enter     run the code
  Page Up/Down    step back and forward through code you ran before
  Tab             insert four spaces
"""

import builtins
import contextlib
import io
import sys
import traceback

from direct.directnotify import DirectNotifyGlobal
from direct.gui import DirectGuiGlobals as DGG
from direct.gui.DirectGui import DirectButton, DirectEntry, DirectFrame, DirectLabel
from direct.showbase.DirectObject import DirectObject
from panda3d.core import KeyboardButton, Point3, TextNode

from toontown.spellbook.CodeInjectorExamples import EXAMPLES

INDENT = '    '


class CodeInjectorPanel(DirectObject):
    notify = DirectNotifyGlobal.directNotify.newCategory('CodeInjectorPanel')

    EntryLines = 10
    OutputLines = 20
    MaxLineChars = 160
    MaxHistory = 50

    def __init__(self):
        DirectObject.__init__(self)
        # The namespace survives closing and reopening the panel, like a REPL session.
        self.namespace = {'__name__': '__injector__', '__builtins__': builtins}
        self.history = []
        self.historyIndex = 0
        self.outputLines = []
        self.frame = None
        self.entry = None
        self.output = None
        self.typeGrabbed = False
        self.minimized = False
        self.dragOffset = None
        # Chat entries whose background focus we turned off, so we can turn it back on when we close.
        self.suppressedChatEntries = []

    # ---------------------------------------------------------------- GUI

    def load(self):
        if self.frame:
            return

        # Root node: the title bar and body hang off it, so dragging moves both.
        self.frame = DirectFrame(parent=aspect2d, relief=None, pos=(0, 0, 0.05),
                                 sortOrder=DGG.FOREGROUND_SORT_INDEX)

        # Title bar: drag it to move the panel. Holds the minimize and close buttons.
        self.titleBar = DirectFrame(parent=self.frame, relief=DGG.FLAT, frameColor=(0.16, 0.18, 0.26, 0.97),
                                    frameSize=(-1.0, 1.0, 0.72, 0.84), state=DGG.NORMAL)
        self.titleBar.bind(DGG.B1PRESS, self.__startDrag)
        self.titleBar.bind(DGG.B1RELEASE, self.__stopDrag)
        DirectLabel(parent=self.titleBar, relief=None, text='Code Injector', text_fg=(1, 0.85, 0.3, 1),
                    text_scale=0.055, text_align=TextNode.ACenter, pos=(0, 0, 0.76))
        titleButton = dict(parent=self.titleBar, relief=DGG.FLAT, frameSize=(-0.04, 0.04, -0.04, 0.04),
                           text_scale=0.05, text_fg=(1, 1, 1, 1))
        self.minimizeButton = DirectButton(text='_', frameColor=(0.3, 0.33, 0.45, 1), text_pos=(0, -0.005),
                                           pos=(0.84, 0, 0.78), command=self.toggleMinimized, **titleButton)
        DirectButton(text='X', frameColor=(0.7, 0.2, 0.2, 1), text_pos=(0, -0.018), pos=(0.94, 0, 0.78),
                     command=self.hide, **titleButton)

        # Everything below the title bar; hidden while minimized.
        self.body = DirectFrame(parent=self.frame, relief=DGG.FLAT, frameColor=(0.08, 0.09, 0.12, 0.92),
                                frameSize=(-1.0, 1.0, -0.84, 0.72), state=DGG.NORMAL)
        DirectLabel(parent=self.body, relief=None,
                    text='Enter: new line    Shift+Enter: run    PgUp/PgDn: history    Tab: indent',
                    text_fg=(0.7, 0.7, 0.75, 1), text_scale=0.032, text_align=TextNode.ACenter,
                    pos=(0, 0, 0.675))

        entryScale = 0.042
        self.entry = DirectEntry(parent=self.body, relief=DGG.SUNKEN, frameColor=(0.95, 0.95, 0.92, 1),
                                 borderWidth=(0.1, 0.1), scale=entryScale, pos=(-0.94, 0, 0.6),
                                 width=1.88 / entryScale, numLines=self.EntryLines, text_fg=(0.05, 0.05, 0.1, 1),
                                 text_align=TextNode.ALeft, cursorKeys=1, backgroundFocus=0, focus=0,
                                 command=self.__handleEnter, focusInCommand=self.__handleFocusIn,
                                 focusOutCommand=self.__handleFocusOut)

        outputBg = DirectFrame(parent=self.body, relief=DGG.FLAT, frameColor=(0, 0, 0, 0.6),
                               frameSize=(-0.96, 0.96, -0.66, 0.16), pos=(0, 0, 0))
        self.output = DirectLabel(parent=outputBg, relief=None, text='', text_fg=(0.85, 0.95, 0.85, 1),
                                  text_scale=0.034, text_align=TextNode.ALeft,
                                  text_wordwrap=1.88 / 0.034, pos=(-0.94, 0, 0.11), textMayChange=1)

        buttons = (('Run', self.runEntry, -0.66), ('Examples', self.toggleExamples, -0.22),
                   ('Clear', self.clearOutput, 0.22), ('Close', self.hide, 0.66))
        for label, command, x in buttons:
            DirectButton(parent=self.body, relief=DGG.RAISED, frameColor=(0.25, 0.45, 0.75, 1),
                         frameSize=(-0.19, 0.19, -0.045, 0.06), borderWidth=(0.01, 0.01), text=label,
                         text_scale=0.05, text_fg=(1, 1, 1, 1), pos=(x, 0, -0.76), command=command)

        # Examples menu: covers the output pane, two columns of snippet buttons.
        self.examplesFrame = DirectFrame(parent=self.body, relief=DGG.FLAT, frameColor=(0.12, 0.14, 0.2, 0.98),
                                         frameSize=(-0.96, 0.96, -0.66, 0.16), state=DGG.NORMAL)
        for i, (label, code) in enumerate(EXAMPLES):
            column, row = i % 2, i // 2
            DirectButton(parent=self.examplesFrame, relief=DGG.FLAT, frameColor=(0.22, 0.26, 0.36, 1),
                         frameSize=(-0.44, 0.44, -0.035, 0.05), text=label, text_scale=0.042,
                         text_fg=(1, 1, 1, 1), pos=(-0.47 + column * 0.94, 0, 0.09 - row * 0.095),
                         command=self.loadExample, extraArgs=[label, code])
        self.examplesFrame.hide()

        self.frame.hide()
        self.writeOutput('Python %s. Names ready: base, render, aspect2d, localAvatar, cr.' % sys.version.split()[0])

    def destroy(self):
        self.hide()
        self.ignoreAll()
        if self.frame:
            self.frame.destroy()
        self.frame = None
        self.entry = None
        self.output = None

    def isShown(self):
        return bool(self.frame) and not self.frame.isHidden()

    def show(self):
        self.load()
        self.frame.show()
        if not self.minimized:
            self.__startTyping()

    def hide(self):
        if not self.frame:
            return
        self.__stopDrag()
        self.__stopTyping()
        self.frame.hide()

    def toggleMinimized(self):
        self.minimized = not self.minimized
        if self.minimized:
            self.__stopTyping()
            self.body.hide()
            self.minimizeButton['text'] = '+'
        else:
            self.body.show()
            self.minimizeButton['text'] = '_'
            self.__startTyping()

    def toggleExamples(self):
        if self.examplesFrame.isHidden():
            self.examplesFrame.show()
        else:
            self.examplesFrame.hide()
            self.entry['focus'] = 1

    def loadExample(self, label, code):
        self.examplesFrame.hide()
        self.entry.enterText(code)
        self.entry['focus'] = 1
        self.entry.guiItem.setCursorPosition(len(code))
        self.writeOutput('Loaded example "%s". Press Shift+Enter or Run to run it.' % label)

    def __startTyping(self):
        # Give the code box the keyboard and keep the chat box from taking it.
        self.__closeChatBox()
        self.__suppressChat()
        taskMgr.remove('codeInjectorSuppressChat')
        taskMgr.add(self.__suppressChatTask, 'codeInjectorSuppressChat')
        self.entry['focus'] = 1
        self.accept('page_up', self.__historyStep, [-1])
        self.accept('page_down', self.__historyStep, [1])
        self.accept('tab', self.__insertText, [INDENT])

    def __stopTyping(self):
        self.ignore('page_up')
        self.ignore('page_down')
        self.ignore('tab')
        taskMgr.remove('codeInjectorSuppressChat')
        self.entry['focus'] = 0
        self.__releaseTyping()
        self.__restoreChat()

    # ---------------------------------------------------------------- dragging

    def __mousePos(self):
        if not base.mouseWatcherNode or not base.mouseWatcherNode.hasMouse():
            return None
        mouse = base.mouseWatcherNode.getMouse()
        return aspect2d.getRelativePoint(render2d, Point3(mouse[0], 0, mouse[1]))

    def __startDrag(self, event=None):
        mousePos = self.__mousePos()
        if mousePos is None:
            return
        self.dragOffset = self.frame.getPos() - mousePos
        self.accept('mouse1-up', self.__stopDrag)
        taskMgr.remove('codeInjectorDrag')
        taskMgr.add(self.__dragTask, 'codeInjectorDrag')

    def __dragTask(self, task):
        mousePos = self.__mousePos()
        if mousePos is not None and self.dragOffset is not None:
            pos = mousePos + self.dragOffset
            # Keep at least part of the title bar on screen so the panel can always be grabbed again.
            edge = base.getAspectRatio()
            pos.setX(max(-edge - 0.8, min(edge + 0.8, pos.getX())))
            pos.setZ(max(-1.7, min(0.16, pos.getZ())))
            self.frame.setPos(pos)
        return task.cont

    def __stopDrag(self, event=None):
        self.ignore('mouse1-up')
        taskMgr.remove('codeInjectorDrag')
        self.dragOffset = None

    def toggle(self):
        if self.isShown():
            self.hide()
        else:
            self.show()
        return self.isShown()

    # ---------------------------------------------------------------- chat box

    # The chat box normally has "background focus": any key typed while nothing else has focus
    # opens it and goes into it. While the injector is open we turn that off, and keep it off
    # (the chat manager turns it back on whenever it returns to its main menu state).

    def __getChatEntries(self):
        chatMgr = getattr(getattr(base, 'localAvatar', None), 'chatMgr', None)
        entries = []
        for name in ('chatInputNormal', 'chatInputWhiteList'):
            entry = getattr(getattr(chatMgr, name, None), 'chatEntry', None)
            if entry and entry not in entries:
                entries.append(entry)
        return entries

    def __closeChatBox(self):
        # If the chat box is open (for example it caught the first keys typed), close it.
        chatMgr = getattr(getattr(base, 'localAvatar', None), 'chatMgr', None)
        whiteList = getattr(chatMgr, 'chatInputWhiteList', None)
        try:
            if whiteList and whiteList.isActive():
                whiteList.cancelButtonPressed()
        except Exception:
            self.notify.warning('Could not close the chat box:\n%s' % traceback.format_exc())

    def __suppressChat(self):
        for entry in self.__getChatEntries():
            if entry['backgroundFocus']:
                entry['backgroundFocus'] = 0
                if entry not in self.suppressedChatEntries:
                    self.suppressedChatEntries.append(entry)

    def __suppressChatTask(self, task):
        self.__suppressChat()
        # If the chat box grabbed focus anyway, hand it back to the injector.
        if self.entry and not self.entry.guiItem.getFocus():
            for entry in self.__getChatEntries():
                if entry.guiItem.getFocus():
                    self.__closeChatBox()
                    self.entry['focus'] = 1
                    break
        return task.cont

    def __restoreChat(self):
        chatMgr = getattr(getattr(base, 'localAvatar', None), 'chatMgr', None)
        inMainMenu = chatMgr is not None and chatMgr.fsm.getCurrentState().getName() == 'mainMenu'
        for entry in self.suppressedChatEntries:
            # Only give background focus back if the chat manager would have it on right now.
            if inMainMenu and not entry.isEmpty():
                entry['backgroundFocus'] = 1
        self.suppressedChatEntries = []

    # ---------------------------------------------------------------- typing

    def __handleFocusIn(self):
        # Stop the chat box from grabbing keystrokes while we are typing code.
        if not self.typeGrabbed:
            self.typeGrabbed = True
            messenger.send('typeEntryGrab')

    def __handleFocusOut(self):
        self.__releaseTyping()

    def __releaseTyping(self):
        if self.typeGrabbed:
            self.typeGrabbed = False
            messenger.send('typeEntryRelease')

    def __handleEnter(self, text):
        if base.mouseWatcherNode and base.mouseWatcherNode.isButtonDown(KeyboardButton.shift()):
            self.runEntry()
        else:
            self.__insertText('\n')
        self.entry['focus'] = 1

    def __insertText(self, insert):
        if not self.entry or not self.entry.guiItem.getFocus():
            return
        text = self.entry.get()
        pos = self.entry.guiItem.getCursorPosition()
        self.entry.enterText(text[:pos] + insert + text[pos:])
        self.entry.guiItem.setCursorPosition(pos + len(insert))

    def __historyStep(self, step):
        if not self.history or not self.entry.guiItem.getFocus():
            return
        self.historyIndex = max(0, min(len(self.history), self.historyIndex + step))
        if self.historyIndex == len(self.history):
            self.entry.enterText('')
        else:
            self.entry.enterText(self.history[self.historyIndex])
        self.entry.guiItem.setCursorPosition(len(self.entry.get()))

    # ---------------------------------------------------------------- output

    def writeOutput(self, text):
        for line in str(text).replace('\t', INDENT).splitlines() or ['']:
            if len(line) > self.MaxLineChars:
                line = line[:self.MaxLineChars - 3] + '...'
            self.outputLines.append(line)
        self.outputLines = self.outputLines[-self.OutputLines:]
        if self.output:
            self.output['text'] = '\n'.join(self.outputLines)

    def clearOutput(self):
        self.outputLines = []
        if self.output:
            self.output['text'] = ''

    # ---------------------------------------------------------------- running

    def runEntry(self):
        source = self.entry.get()
        if not source.strip():
            return
        if not self.history or self.history[-1] != source:
            self.history.append(source)
            self.history = self.history[-self.MaxHistory:]
        self.historyIndex = len(self.history)
        self.entry.enterText('')
        self.entry['focus'] = 1

        lines = source.rstrip().splitlines()
        self.writeOutput('>>> ' + lines[0])
        for line in lines[1:]:
            self.writeOutput('... ' + line)
        self.writeOutput(self.runCode(source).rstrip('\n'))

    def refreshNamespace(self):
        ns = self.namespace
        ns['base'] = base
        ns['render'] = getattr(base, 'render', None)
        ns['aspect2d'] = getattr(base, 'aspect2d', None)
        ns['cr'] = getattr(base, 'cr', None)
        ns['localAvatar'] = getattr(base, 'localAvatar', None)
        ns['injector'] = self

    def runCode(self, source):
        """Run source in the injector namespace and return everything it printed."""
        self.refreshNamespace()
        self.notify.info('Running injected code:\n%s' % source)
        buffer = io.StringIO()
        try:
            with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
                try:
                    code = compile(source, '<injector>', 'eval')
                except SyntaxError:
                    code = None
                if code is not None:
                    result = eval(code, self.namespace)
                    if result is not None:
                        self.namespace['_'] = result
                        print(repr(result))
                else:
                    exec(compile(source, '<injector>', 'exec'), self.namespace)
        except BaseException:
            # BaseException so that sys.exit() or a KeyboardInterrupt in injected code can't close the game.
            excType, excValue, tb = sys.exc_info()
            # Skip this method's own frame so the traceback starts at the injected code.
            buffer.write(''.join(traceback.format_exception(excType, excValue, tb.tb_next)))
            self.notify.info('Injected code raised %s' % excType.__name__)
        return buffer.getvalue()


_panel = None


def getInjector():
    global _panel
    if _panel is None:
        _panel = CodeInjectorPanel()
    return _panel


def toggleInjector():
    return getInjector().toggle()
