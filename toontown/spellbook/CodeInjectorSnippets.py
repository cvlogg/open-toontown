"""
Saved code snippets for the Python Injector window.

Snippets are kept in a JSON file in the game folder (the client's working
directory, next to useropt.json), so they survive restarts. The file name can be
changed with the injector-snippets-file config variable.

File layout:
    {"version": 1, "snippets": [{"name": "...", "code": "..."}, ...]}
"""

import json
import os

from direct.directnotify import DirectNotifyGlobal
from panda3d.core import ConfigVariableString

DEFAULT_FILE_NAME = 'injector_snippets.json'
FILE_VERSION = 1


def getDefaultPath():
    name = ConfigVariableString('injector-snippets-file', DEFAULT_FILE_NAME).getValue()
    return os.path.abspath(name)


class SnippetStore:
    notify = DirectNotifyGlobal.directNotify.newCategory('CodeInjectorSnippets')

    def __init__(self, path=None):
        self.path = path or getDefaultPath()
        self.snippets = []  # list of [name, code], in the order they were first saved
        self.loadProblem = None
        self.load()

    def load(self):
        self.snippets = []
        self.loadProblem = None
        if not os.path.isfile(self.path):
            return
        try:
            with open(self.path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            entries = data.get('snippets', []) if isinstance(data, dict) else data
            for entry in entries:
                name, code = entry.get('name'), entry.get('code')
                if isinstance(name, str) and isinstance(code, str) and name.strip():
                    self._put(name.strip(), code)
        except (OSError, ValueError, AttributeError, TypeError) as e:
            # Keep the unreadable file instead of overwriting it on the next save.
            backup = self.path + '.bad'
            try:
                os.replace(self.path, backup)
                self.loadProblem = "Couldn't read saved code (%s). Moved the file to %s." % (e, backup)
            except OSError:
                self.loadProblem = "Couldn't read saved code (%s)." % e
            self.notify.warning(self.loadProblem)
            self.snippets = []

    def save(self):
        data = {'version': FILE_VERSION,
                'snippets': [{'name': name, 'code': code} for name, code in self.snippets]}
        folder = os.path.dirname(self.path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        # Write to a temp file first so a crash mid-write can't wipe the saved code.
        tmpPath = self.path + '.tmp'
        with open(tmpPath, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmpPath, self.path)

    def names(self):
        return [name for name, code in self.snippets]

    def get(self, name):
        for entryName, code in self.snippets:
            if entryName == name:
                return code
        return None

    def _put(self, name, code):
        """Add or replace a snippet in memory. Returns True if it replaced one."""
        for entry in self.snippets:
            if entry[0] == name:
                entry[1] = code
                return True
        self.snippets.append([name, code])
        return False

    def put(self, name, code):
        """Save a snippet to disk. Returns True if a snippet with that name was replaced."""
        replaced = self._put(name, code)
        self.save()
        return replaced

    def delete(self, name):
        """Delete a snippet from disk. Returns True if it existed."""
        before = len(self.snippets)
        self.snippets = [entry for entry in self.snippets if entry[0] != name]
        if len(self.snippets) == before:
            return False
        self.save()
        return True
