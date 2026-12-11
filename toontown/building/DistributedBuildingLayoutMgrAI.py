import json
import os
import sys
import traceback

from panda3d.core import ConfigVariableString, Point3

from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI

from otp.otpbase import OTPGlobals

from toontown.building import BuildingLayoutGlobals


class DistributedBuildingLayoutMgrAI(DistributedObjectAI):
    """
    Owns the building layout: a table of DNA building position overrides that
    every client applies on top of the DNA files it loads.

    The table is saved to <server-data-folder>/building_layout.json, shared by
    every district running from the same data folder, and loaded at startup.
    Changes are broadcast to every client on this district.
    """
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedBuildingLayoutMgrAI')

    def __init__(self, air):
        DistributedObjectAI.__init__(self, air)
        # {layoutZoneId: {key: (x, y, z, h)}}
        self.overrides = {}
        self.backupExtension = '.bu'
        accessName = ConfigVariableString('building-editor-access-level', BuildingLayoutGlobals.DEFAULT_ACCESS_LEVEL).getValue()
        if accessName not in OTPGlobals.AccessLevelName2Int:
            self.notify.warning('Unknown building-editor-access-level "%s", using %s.' % (
                accessName, BuildingLayoutGlobals.DEFAULT_ACCESS_LEVEL))
            accessName = BuildingLayoutGlobals.DEFAULT_ACCESS_LEVEL
        self.accessLevel = OTPGlobals.AccessLevelName2Int[accessName]
        self.load()

    # Required fields

    def getEditorAccessLevel(self):
        return self.accessLevel

    def getOverrides(self):
        overrides = []
        for layoutZoneId, zoneOverrides in self.overrides.items():
            for key, (x, y, z, h) in zoneOverrides.items():
                overrides.append([layoutZoneId, key, x, y, z, h])
        return overrides

    # Client requests

    def requestMoveBuilding(self, layoutZoneId, key, x, y, z, h):
        avId = self.air.getAvatarIdFromSender()
        if not self.__checkAccess(avId, 'requestMoveBuilding'):
            return
        result = self.moveBuilding(layoutZoneId, key, x, y, z, h)
        if result:
            self.air.writeServerEvent('suspicious', avId, 'requestMoveBuilding rejected: %s' % result)

    def requestResetBuilding(self, layoutZoneId, key):
        avId = self.air.getAvatarIdFromSender()
        if not self.__checkAccess(avId, 'requestResetBuilding'):
            return
        self.resetBuilding(layoutZoneId, key)

    def requestDropCog(self, suitId, x, y, z):
        avId = self.air.getAvatarIdFromSender()
        if not self.__checkAccess(avId, 'requestDropCog'):
            return
        try:
            result = self.dropCog(suitId, x, y, z)
        except Exception:
            # An admin tool must never take the district down.
            self.notify.warning('requestDropCog failed:\n%s' % traceback.format_exc())
            return
        if result:
            self.notify.info('requestDropCog from %s: %s' % (avId, result))

    # Public API, also used by magic words. Each returns an error string or None.

    def dropCog(self, suitId, x, y, z):
        """
        Replaces a walking street Cog with an identical one that flies in at the
        suit path point nearest to (x, y, z) and walks on from there. Cogs only
        exist on suit paths, so this is as close to "put it here" as they allow.
        Nothing is saved: Cogs come and go on their own.
        """
        from toontown.suit.DistributedSuitAI import DistributedSuitAI
        suit = self.air.doId2do.get(suitId)
        if not isinstance(suit, DistributedSuitAI) or not suit.sp:
            return 'Not a street Cog.'
        if not BuildingLayoutGlobals.isValidTransform(x, y, z, 0):
            return 'Position is out of bounds.'
        if suit.pathState != 1:
            return 'That Cog is busy (in a battle or flying).'
        sp = suit.sp
        target = Point3(x, y, z)
        points = sorted(sp.streetPointList, key=lambda p: (p.getPos() - target).lengthSquared())
        for point in points[:BuildingLayoutGlobals.COG_DROP_POINT_TRIES]:
            newSuit = sp.createNewSuit([], [point], suitLevel=suit.getActualLevel(), suitName=suit.dna.name,
                                       skelecog=suit.isSkelecog, revives=suit.getSkeleRevives())
            if newSuit:
                # Stop the old Cog's walk first: removeSuit only requests the delete, and its
                # pending move task would otherwise run with no suit planner and crash the AI.
                suit.stopTasks()
                sp.removeSuit(suit)
                return None
        return 'No free suit path point near there.'

    def moveBuilding(self, layoutZoneId, key, x, y, z, h):
        if not self.__isValidLayoutZone(layoutZoneId):
            return 'Buildings in zone %s cannot be moved.' % layoutZoneId
        if not BuildingLayoutGlobals.isValidKey(key):
            return 'Invalid building name: %s' % key
        x, y, z, h = float(x), float(y), float(z), float(h)
        if not BuildingLayoutGlobals.isValidTransform(x, y, z, h):
            return 'Position is out of bounds.'
        zoneOverrides = self.overrides.setdefault(layoutZoneId, {})
        if key not in zoneOverrides and len(zoneOverrides) >= BuildingLayoutGlobals.MAX_OVERRIDES_PER_ZONE:
            return 'Too many moved buildings in zone %s.' % layoutZoneId
        h = BuildingLayoutGlobals.normalizeHeading(h)
        zoneOverrides[key] = (x, y, z, h)
        self.save()
        self.sendUpdate('setOverride', [layoutZoneId, key, x, y, z, h])
        return None

    def resetBuilding(self, layoutZoneId, key):
        zoneOverrides = self.overrides.get(layoutZoneId, {})
        if key not in zoneOverrides:
            return '%s has not been moved.' % key
        del zoneOverrides[key]
        if not zoneOverrides:
            del self.overrides[layoutZoneId]
        self.save()
        self.sendUpdate('clearOverride', [layoutZoneId, key])
        return None

    def resetZone(self, layoutZoneId):
        keys = list(self.overrides.get(layoutZoneId, {}).keys())
        for key in keys:
            self.resetBuilding(layoutZoneId, key)
        return len(keys)

    def getZoneOverrides(self, layoutZoneId):
        return dict(self.overrides.get(layoutZoneId, {}))

    # Internals

    def __checkAccess(self, avId, fieldName):
        av = self.air.doId2do.get(avId)
        if not av:
            self.notify.warning('%s: unknown avatar %s' % (fieldName, avId))
            return False
        if av.getAccessLevel() < self.accessLevel:
            self.air.writeServerEvent('suspicious', avId, '%s without access' % fieldName)
            self.notify.warning('%s: avatar %s does not have access' % (fieldName, avId))
            return False
        return True

    def __isValidLayoutZone(self, layoutZoneId):
        return BuildingLayoutGlobals.getLayoutZoneId(layoutZoneId) == layoutZoneId

    # Persistence

    def getFileName(self):
        return '%s%s' % (self.air.dataFolder, BuildingLayoutGlobals.LAYOUT_FILE_NAME)

    def save(self):
        fileName = self.getFileName()
        backup = fileName + self.backupExtension
        data = {'version': 1, 'zones': {}}
        for layoutZoneId, zoneOverrides in sorted(self.overrides.items()):
            data['zones'][str(layoutZoneId)] = {
                key: {'x': x, 'y': y, 'z': z, 'h': h} for key, (x, y, z, h) in sorted(zoneOverrides.items())}
        try:
            folder = os.path.dirname(fileName)
            if folder and not os.path.exists(folder):
                os.makedirs(folder)
            if os.path.exists(fileName):
                os.replace(fileName, backup)
            with open(fileName, 'w') as file:
                json.dump(data, file, indent=2)
            if os.path.exists(backup):
                os.remove(backup)
        except EnvironmentError:
            self.notify.warning('Could not save building layout: %s' % sys.exc_info()[1])

    def load(self):
        fileName = self.getFileName()
        backup = fileName + self.backupExtension
        # A leftover backup means the last save was interrupted, so it is the good copy.
        for path in (backup, fileName):
            if not os.path.exists(path):
                continue
            try:
                with open(path, 'r') as file:
                    data = json.load(file)
                self.overrides = self.__parse(data)
                self.notify.info('Loaded %d building overrides from %s.' % (
                    sum(len(z) for z in self.overrides.values()), path))
                return
            except (EnvironmentError, ValueError, KeyError, TypeError):
                self.notify.warning('Could not load building layout from %s: %s' % (path, sys.exc_info()[1]))
        self.overrides = {}

    def __parse(self, data):
        overrides = {}
        for zoneText, zoneOverrides in data.get('zones', {}).items():
            layoutZoneId = int(zoneText)
            if not self.__isValidLayoutZone(layoutZoneId):
                self.notify.warning('Skipping overrides for unsupported zone %s.' % layoutZoneId)
                continue
            for key, transform in zoneOverrides.items():
                x, y, z, h = (float(transform[k]) for k in ('x', 'y', 'z', 'h'))
                if not BuildingLayoutGlobals.isValidKey(key) or not BuildingLayoutGlobals.isValidTransform(x, y, z, h):
                    self.notify.warning('Skipping invalid override %s in zone %s.' % (key, layoutZoneId))
                    continue
                overrides.setdefault(layoutZoneId, {})[key] = (x, y, z, h)
        return overrides
