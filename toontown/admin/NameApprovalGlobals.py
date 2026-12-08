"""
Shared by the UberDOG and the AI for typed name approval.

When a Toon types a name, the UberDOG's login manager marks the Toon PENDING
in the database and also adds it to a small queue file, so the AI can list
what is waiting without searching the whole database. Both processes run from
the repository folder and read the same Configrc, so they find the same file
in server-data-folder.

The database stays the source of truth: the AI checks a Toon is still PENDING
with that name before it approves or rejects it, and drops queue entries that
no longer match.
"""

import json
import os
import time

QUEUE_FILE_NAME = 'name_approval_queue.json'

# Access level needed to judge names, from the admin menu or magic words.
JUDGE_ACCESS_LEVEL_NAME = 'ADMIN'

# Where the Astron YAML database keeps its objects, relative to the folder the
# servers run from. Used to find names that were already PENDING before the
# queue file existed.
DEFAULT_ASTRON_DB_FOLDER = 'astron/databases/astrondb'

# Rows of names shown on one page of the admin menu's Names tab.
NAMES_PER_PAGE = 6


def getDataFolder():
    folder = config.GetString('server-data-folder', '')
    if folder and not folder.endswith('/'):
        folder += '/'
    return folder


def getQueuePath():
    return getDataFolder() + QUEUE_FILE_NAME


def loadQueue():
    """Returns {avId: {'name': wishName, 'oldName': name, 'time': seconds}}."""
    path = getQueuePath()
    if not os.path.exists(path):
        return {}
    try:
        with open(path, 'r') as f:
            data = json.load(f)
        return {int(avId): entry for avId, entry in data.items() if isinstance(entry, dict)}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def saveQueue(queue):
    path = getQueuePath()
    folder = os.path.dirname(path)
    if folder and not os.path.exists(folder):
        os.makedirs(folder)
    tempPath = path + '.tmp'
    with open(tempPath, 'w') as f:
        json.dump({str(avId): entry for avId, entry in queue.items()}, f, indent=2, sort_keys=True)
    # Atomic, so the other process never reads half a file.
    os.replace(tempPath, path)


def addToQueue(avId, wishName, oldName=''):
    queue = loadQueue()
    queue[avId] = {'name': wishName, 'oldName': oldName, 'time': int(time.time())}
    saveQueue(queue)


def removeFromQueue(avId):
    queue = loadQueue()
    if queue.pop(avId, None) is not None:
        saveQueue(queue)
