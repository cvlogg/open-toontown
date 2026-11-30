from direct.directnotify import DirectNotifyGlobal
from direct.distributed import DistributedObject

from toontown.building import BuildingLayoutGlobals
from toontown.building import BuildingLayoutView


class DistributedBuildingLayoutMgr(DistributedObject.DistributedObject):
    """
    Client side of the building layout. Keeps the district's table of
    building overrides and applies changes to whatever street or playground
    is loaded. Also the entry point for admin tools that move buildings.
    """
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedBuildingLayoutMgr')
    neverDisable = 1

    def __init__(self, cr):
        DistributedObject.DistributedObject.__init__(self, cr)
        # {layoutZoneId: {key: (x, y, z, h)}}
        self.overrides = {}
        self.editorAccessLevel = None

    def generate(self):
        DistributedObject.DistributedObject.generate(self)
        self.cr.buildingLayoutMgr = self

    def announceGenerate(self):
        DistributedObject.DistributedObject.announceGenerate(self)
        # The admin menu hotkey lives as long as a layout manager does; the menu checks access itself.
        from toontown.admin import AdminMenu
        AdminMenu.installHotkey()
        # A street or playground may already be loaded (e.g. after a district switch).
        for view in BuildingLayoutView.getActiveViews():
            for key in view.getKeys():
                view.resetBuilding(key, live=True)
            for key, transform in self.getZoneOverrides(view.layoutZoneId).items():
                view.applyOverride(key, *transform, live=True)

    def disable(self):
        if self.cr.buildingLayoutMgr is self:
            # Only the current manager owns the hotkey; an old district's manager may disable later.
            from toontown.admin import AdminMenu
            AdminMenu.uninstallHotkey()
            self.cr.buildingLayoutMgr = None
        DistributedObject.DistributedObject.disable(self)

    def delete(self):
        self.overrides = {}
        DistributedObject.DistributedObject.delete(self)

    # Required fields

    def setEditorAccessLevel(self, accessLevel):
        self.editorAccessLevel = accessLevel

    def setOverrides(self, overrides):
        self.overrides = {}
        for layoutZoneId, key, x, y, z, h in overrides:
            self.overrides.setdefault(layoutZoneId, {})[key] = (x, y, z, h)

    # Broadcasts

    def setOverride(self, layoutZoneId, key, x, y, z, h):
        self.overrides.setdefault(layoutZoneId, {})[key] = (x, y, z, h)
        for view in BuildingLayoutView.getActiveViews(layoutZoneId):
            view.applyOverride(key, x, y, z, h, live=True)
        messenger.send(BuildingLayoutGlobals.OVERRIDE_CHANGED_EVENT, [layoutZoneId, key])

    def clearOverride(self, layoutZoneId, key):
        zoneOverrides = self.overrides.get(layoutZoneId, {})
        zoneOverrides.pop(key, None)
        if not zoneOverrides:
            self.overrides.pop(layoutZoneId, None)
        for view in BuildingLayoutView.getActiveViews(layoutZoneId):
            view.resetBuilding(key, live=True)
        messenger.send(BuildingLayoutGlobals.OVERRIDE_CHANGED_EVENT, [layoutZoneId, key])

    # Queries

    def getZoneOverrides(self, layoutZoneId):
        return dict(self.overrides.get(layoutZoneId, {}))

    def canEdit(self):
        if self.editorAccessLevel is None:
            return False
        try:
            return localAvatar.getAccessLevel() >= self.editorAccessLevel
        except NameError:
            return False

    def getCurrentView(self):
        """Returns the BuildingLayoutView for the street or playground the local toon is in, or None."""
        try:
            zoneId = localAvatar.zoneId
        except NameError:
            return None
        layoutZoneId = BuildingLayoutGlobals.getLayoutZoneId(zoneId)
        views = BuildingLayoutView.getActiveViews(layoutZoneId)
        if views:
            return views[-1]
        return None

    # Requests, checked again on the AI

    def d_requestMoveBuilding(self, layoutZoneId, key, x, y, z, h):
        self.sendUpdate('requestMoveBuilding', [layoutZoneId, key, x, y, z, h])

    def d_requestResetBuilding(self, layoutZoneId, key):
        self.sendUpdate('requestResetBuilding', [layoutZoneId, key])
