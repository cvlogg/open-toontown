"""
Python code injector in its own desktop window, outside the Toontown window.

Opened with the ~in Magic Word (see Injector in MagicWordIndex). It is a Tkinter
window that lives in the game's own process: Panda's task manager pumps the Tk
event loop every frame, so code runs on the game's main thread and can touch
anything in the client.

Code runs in a namespace that persists between runs and has base, render,
aspect2d, render2d, localAvatar and cr already defined. The value of a bare
expression is shown like the Python REPL does, print() output is shown in the
output box, and any exception is shown as a traceback instead of crashing the game.

Keys in the code box:
  Ctrl+Enter or F5     run (only the selected text, if there is a selection)
  Ctrl+Up / Ctrl+Down  step back and forward through code you ran before
  Ctrl+S               save the code under the name in the Name box

Saved code is kept in injector_snippets.json in the game folder (see
CodeInjectorSnippets) and picked from the Saved Code menu.
  Tab                  insert four spaces
"""

import ast
import builtins
import contextlib
import io
import sys
import traceback

from direct.directnotify import DirectNotifyGlobal

from toontown.spellbook.CodeInjectorExamples import EXAMPLES
from toontown.spellbook.CodeInjectorSnippets import SnippetStore

INDENT = '    '
TASK_NAME = 'codeInjectorTkLoop'


class InjectorSession:
    """The part that runs code. Kept apart from the window so the namespace outlives it."""
    notify = DirectNotifyGlobal.directNotify.newCategory('CodeInjector')
    MaxHistory = 100

    def __init__(self):
        self.namespace = {'__name__': '__injector__', '__builtins__': builtins}
        self.history = []
        self.snippets = SnippetStore()

    def refreshNamespace(self):
        ns = self.namespace
        ns['base'] = base
        for name in ('render', 'aspect2d', 'render2d', 'cr', 'localAvatar'):
            ns[name] = getattr(base, name, None)
        ns['injector'] = self

    def remember(self, source):
        if not self.history or self.history[-1] != source:
            self.history.append(source)
            self.history = self.history[-self.MaxHistory:]

    def runCode(self, source):
        """Run source in the injector namespace. Returns (output text, whether it raised)."""
        self.refreshNamespace()
        self.notify.info('Running injected code:\n%s' % source)
        buffer = io.StringIO()
        failed = False
        try:
            with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
                tree = ast.parse(source, '<injector>', 'exec')
                # Like the REPL, show the value of a trailing expression, e.g. "x = 5\nx * 2" shows 10.
                last = None
                if tree.body and isinstance(tree.body[-1], ast.Expr):
                    last = ast.Expression(tree.body.pop().value)
                if tree.body:
                    exec(compile(tree, '<injector>', 'exec'), self.namespace)
                if last is not None:
                    result = eval(compile(last, '<injector>', 'eval'), self.namespace)
                    if result is not None:
                        self.namespace['_'] = result
                        print(repr(result))
        except BaseException:
            # BaseException so that sys.exit() or a KeyboardInterrupt in injected code can't close the game.
            failed = True
            excType, excValue, tb = sys.exc_info()
            # Skip this method's own frame so the traceback starts at the injected code.
            buffer.write(''.join(traceback.format_exception(excType, excValue, tb.tb_next)))
            self.notify.info('Injected code raised %s' % excType.__name__)
        return buffer.getvalue(), failed


class CodeInjectorWindow:
    notify = DirectNotifyGlobal.directNotify.newCategory('CodeInjectorWindow')

    def __init__(self, session):
        import tkinter as tk
        from tkinter import font as tkfont

        self.tk = tk
        self.session = session
        self.historyIndex = len(session.history)

        # Reuse Panda's own Tk root when the game was started with want-tk; it already pumps it.
        tkRoot = getattr(base, 'tkRoot', None)
        self.ownsLoop = tkRoot is None
        if tkRoot is None:
            self.window = tk.Tk()
        else:
            self.window = tk.Toplevel(tkRoot)
        self.window.title('Python Injector')
        self.window.geometry('680x800')
        self.window.minsize(420, 400)
        self.window.protocol('WM_DELETE_WINDOW', self.destroy)
        self.alive = True

        mono = tkfont.Font(family='Consolas' if sys.platform == 'win32' else 'Courier', size=10)

        # Code box
        codeFrame = tk.Frame(self.window)
        codeFrame.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=6, pady=(6, 3))
        self.code = tk.Text(codeFrame, font=mono, undo=True, wrap=tk.NONE, height=18,
                            bg='#ffffff', fg='#111111', insertbackground='#111111')
        codeScroll = tk.Scrollbar(codeFrame, command=self.code.yview)
        self.code.configure(yscrollcommand=codeScroll.set)
        codeScroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.code.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Buttons
        bar = tk.Frame(self.window)
        bar.pack(side=tk.TOP, fill=tk.X, padx=6, pady=3)
        tk.Button(bar, text='Submit Code', width=14, command=self.runFromBox,
                  font=('Helvetica', 10, 'bold')).pack(side=tk.LEFT)
        examples = tk.Menubutton(bar, text='Examples ▾', relief=tk.RAISED, width=12)
        examplesMenu = tk.Menu(examples, tearoff=0)
        for label, source in EXAMPLES:
            examplesMenu.add_command(label=label, command=lambda l=label, s=source: self.loadExample(l, s))
        examples.configure(menu=examplesMenu)
        examples.pack(side=tk.LEFT, padx=6)
        tk.Button(bar, text='Clear Code', command=lambda: self.code.delete('1.0', tk.END)).pack(side=tk.LEFT)
        tk.Button(bar, text='Clear Output', command=self.clearOutput).pack(side=tk.LEFT, padx=6)
        self.onTop = tk.BooleanVar(value=True)
        tk.Checkbutton(bar, text='Always on top', variable=self.onTop,
                       command=self.updateOnTop).pack(side=tk.RIGHT)

        # Saved code
        saveBar = tk.Frame(self.window)
        saveBar.pack(side=tk.TOP, fill=tk.X, padx=6, pady=3)
        tk.Label(saveBar, text='Name:').pack(side=tk.LEFT)
        self.snippetName = tk.Entry(saveBar, width=22)
        self.snippetName.pack(side=tk.LEFT, padx=(2, 6))
        self.snippetName.bind('<Return>', lambda e: self.saveSnippet())
        tk.Button(saveBar, text='Save Code', command=self.saveSnippet).pack(side=tk.LEFT)
        self.savedButton = tk.Menubutton(saveBar, text='Saved Code ▾', relief=tk.RAISED, width=14)
        self.savedMenu = tk.Menu(self.savedButton, tearoff=0)
        self.savedButton.configure(menu=self.savedMenu)
        self.savedButton.pack(side=tk.LEFT, padx=6)
        self.deleteButton = tk.Button(saveBar, text='Delete Saved', width=13, command=self.deleteSnippet)
        self.deleteButton.pack(side=tk.LEFT)
        self.deleteButtonFg = self.deleteButton.cget('fg')
        self.deleteArmed = None
        self.runOnPick = tk.BooleanVar(value=False)
        self.rebuildSavedMenu()

        tk.Label(self.window, text='Ctrl+Enter or F5: run (selection only, if any)    '
                                   'Ctrl+Up/Down: history    Ctrl+S: save    Tab: indent',
                 fg='#666666', anchor='w').pack(side=tk.TOP, fill=tk.X, padx=8)

        # Output box
        outFrame = tk.Frame(self.window)
        outFrame.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=6, pady=(3, 6))
        self.output = tk.Text(outFrame, font=mono, height=14, wrap=tk.WORD, state=tk.DISABLED,
                              bg='#16181d', fg='#d8f0d8')
        outScroll = tk.Scrollbar(outFrame, command=self.output.yview)
        self.output.configure(yscrollcommand=outScroll.set)
        outScroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.output.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.output.tag_configure('echo', foreground='#8fb4ff')
        self.output.tag_configure('error', foreground='#ff7b7b')
        self.output.tag_configure('note', foreground='#bbbbbb')

        for sequence in ('<Control-Return>', '<Control-KP_Enter>', '<F5>'):
            self.code.bind(sequence, self.__handleRunKey)
        self.code.bind('<Tab>', self.__handleTab)
        self.code.bind('<Control-Up>', lambda e: self.__historyStep(-1))
        self.code.bind('<Control-Down>', lambda e: self.__historyStep(1))
        for sequence in ('<Control-s>', '<Control-S>'):
            self.code.bind(sequence, self.__handleSaveKey)
            self.snippetName.bind(sequence, self.__handleSaveKey)

        self.updateOnTop()
        self.writeOutput('Python %s. Names ready: base, render, aspect2d, render2d, localAvatar, cr.\n'
                         % sys.version.split()[0], 'note')
        store = session.snippets
        if store.loadProblem:
            self.writeOutput(store.loadProblem + '\n', 'error')
        elif store.snippets:
            self.writeOutput('%d saved snippet(s) in the Saved Code menu.\n' % len(store.snippets), 'note')
        if self.ownsLoop:
            taskMgr.add(self.__tkLoop, TASK_NAME)
        self.code.focus_set()

    # ---------------------------------------------------------------- window

    def __tkLoop(self, task):
        if not self.alive:
            return task.done
        try:
            self.window.update()
        except self.tk.TclError:
            # The window was torn down outside of destroy(), e.g. Tk itself shut down.
            self.alive = False
            return task.done
        return task.cont

    def destroy(self):
        if not self.alive:
            return
        self.alive = False
        taskMgr.remove(TASK_NAME)
        try:
            self.window.destroy()
        except self.tk.TclError:
            pass

    def bringToFront(self):
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()
        self.code.focus_set()

    def updateOnTop(self):
        self.window.attributes('-topmost', bool(self.onTop.get()))

    # ---------------------------------------------------------------- code box

    def __handleRunKey(self, event):
        self.runFromBox()
        return 'break'

    def __handleTab(self, event):
        self.code.insert(self.tk.INSERT, INDENT)
        return 'break'

    def __historyStep(self, step):
        history = self.session.history
        if history:
            self.historyIndex = max(0, min(len(history), self.historyIndex + step))
            self.code.delete('1.0', self.tk.END)
            if self.historyIndex < len(history):
                self.code.insert('1.0', history[self.historyIndex])
        return 'break'

    def loadExample(self, label, source):
        self.code.delete('1.0', self.tk.END)
        self.code.insert('1.0', source)
        self.code.focus_set()
        self.writeOutput('Loaded example "%s". Press Submit Code or Ctrl+Enter to run it.\n' % label, 'note')

    # ---------------------------------------------------------------- saved code

    def __handleSaveKey(self, event):
        self.saveSnippet()
        return 'break'

    def rebuildSavedMenu(self):
        menu = self.savedMenu
        menu.delete(0, self.tk.END)
        names = self.session.snippets.names()
        if not names:
            menu.add_command(label='(nothing saved yet)', state=self.tk.DISABLED)
        for name in names:
            menu.add_command(label=name, command=lambda n=name: self.pickSnippet(n))
        menu.add_separator()
        menu.add_checkbutton(label='Run when picked', variable=self.runOnPick)
        self.savedButton.configure(text='Saved Code (%d) ▾' % len(names) if names else 'Saved Code ▾')

    def saveSnippet(self):
        name = self.snippetName.get().strip()
        code = self.code.get('1.0', 'end-1c')
        if not code.strip():
            self.writeOutput('Nothing to save: the code box is empty.\n', 'error')
            return
        if not name:
            # Default to the first line of the code so one click always saves something.
            name = code.strip().splitlines()[0].strip()[:40]
            self.snippetName.delete(0, self.tk.END)
            self.snippetName.insert(0, name)
        try:
            replaced = self.session.snippets.put(name, code)
        except OSError as e:
            self.writeOutput("Couldn't save \"%s\": %s\n" % (name, e), 'error')
            return
        self.rebuildSavedMenu()
        self.writeOutput('%s "%s" in %s\n' % ('Updated' if replaced else 'Saved', name,
                                              self.session.snippets.path), 'note')

    def pickSnippet(self, name):
        code = self.session.snippets.get(name)
        if code is None:
            return
        self.code.delete('1.0', self.tk.END)
        self.code.insert('1.0', code)
        self.snippetName.delete(0, self.tk.END)
        self.snippetName.insert(0, name)
        self.disarmDelete()
        self.code.focus_set()
        if self.runOnPick.get():
            self.runFromBox()
        else:
            self.writeOutput('Loaded saved code "%s". Press Submit Code or Ctrl+Enter to run it.\n' % name,
                             'note')

    def deleteSnippet(self):
        name = self.snippetName.get().strip()
        store = self.session.snippets
        if store.get(name) is None:
            self.writeOutput('Pick a saved snippet first (Saved Code menu), then press Delete Saved.\n'
                             if not name else 'No saved code is named "%s".\n' % name, 'error')
            return
        if self.deleteArmed != name:
            # First press only asks; a second press within a few seconds deletes.
            self.disarmDelete()
            self.deleteArmed = name
            self.deleteButton.configure(text='Really delete?', fg='#b00000')
            self.deleteTimer = self.window.after(4000, self.disarmDelete)
            return
        self.disarmDelete()
        try:
            store.delete(name)
        except OSError as e:
            self.writeOutput("Couldn't delete \"%s\": %s\n" % (name, e), 'error')
            return
        self.rebuildSavedMenu()
        self.writeOutput('Deleted saved code "%s". The code box still has it if you want it back.\n' % name,
                         'note')

    def disarmDelete(self):
        if self.deleteArmed is None:
            return
        self.deleteArmed = None
        try:
            self.window.after_cancel(self.deleteTimer)
            self.deleteButton.configure(text='Delete Saved', fg=self.deleteButtonFg)
        except self.tk.TclError:
            pass

    # ---------------------------------------------------------------- running

    def runFromBox(self):
        try:
            source = self.code.get(self.tk.SEL_FIRST, self.tk.SEL_LAST)
        except self.tk.TclError:
            source = self.code.get('1.0', 'end-1c')
        if not source.strip():
            return
        self.session.remember(source)
        self.historyIndex = len(self.session.history)

        lines = source.rstrip().splitlines()
        echo = '>>> ' + lines[0] + ''.join('\n... ' + line for line in lines[1:]) + '\n'
        self.writeOutput(echo, 'echo')
        text, failed = self.session.runCode(source)
        if text:
            self.writeOutput(text if text.endswith('\n') else text + '\n', 'error' if failed else None)

    def writeOutput(self, text, tag=None):
        self.output.configure(state=self.tk.NORMAL)
        self.output.insert(self.tk.END, text, tag or ())
        self.output.configure(state=self.tk.DISABLED)
        self.output.see(self.tk.END)

    def clearOutput(self):
        self.output.configure(state=self.tk.NORMAL)
        self.output.delete('1.0', self.tk.END)
        self.output.configure(state=self.tk.DISABLED)


_session = None
_window = None


def openInjector():
    """Open the injector window, or bring it to the front. Returns a message for the Magic Word."""
    global _session, _window
    if _window is not None and _window.alive:
        _window.bringToFront()
        return 'The Python Injector window is already open; brought it to the front.'
    try:
        import tkinter
    except ImportError:
        return "Can't open the Python Injector: this Python has no Tkinter. " \
               "Reinstall Python with the 'tcl/tk and IDLE' option ticked."
    if _session is None:
        _session = InjectorSession()
    try:
        _window = CodeInjectorWindow(_session)
    except Exception as e:
        CodeInjectorWindow.notify.warning('Could not open injector window:\n%s' % traceback.format_exc())
        return "Couldn't open the Python Injector window: %s" % e
    return 'Opened the Python Injector window.'
