from direct.directnotify import DirectNotifyGlobal
from direct.distributed import DistributedObject

from toontown.building import BuildingLayoutGlobals
from toontown.building import BuildingLayoutView
from toontown.building import CharacterRoutes

# How often to look for newly loaded interiors and boss rooms to give a layout view.
PLACE_WATCH_PERIOD = 0.2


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
        # {NodePath key: BuildingLayoutView} for interiors and boss rooms found by the place watcher.
        self.placeViews = {}

    def generate(self):
        DistributedObject.DistributedObject.generate(self)
        self.cr.buildingLayoutMgr = self

    def announceGenerate(self):
        DistributedObject.DistributedObject.announceGenerate(self)
        # The admin menu hotkey lives as long as a layout manager does; the menu checks access itself.
        from toontown.admin import AdminMenu
        AdminMenu.installHotkey()
        taskMgr.add(self.__watchPlaces, self.uniqueName('watchPlaces'))
        # A street or playground may already be loaded (e.g. after a district switch).
        for view in BuildingLayoutView.getActiveViews():
            for key in view.getKeys():
                view.resetBuilding(key, live=True)
            view.applyOverrides(self.getZoneOverrides(view.layoutZoneId))
        for route in CharacterRoutes.getRoutes():
            transform = self.getZoneOverrides(route.layoutZoneId).get(route.key)
            if transform:
                route.applyOverride(route.key, *transform)
            else:
                route.resetBuilding(route.key)

    def disable(self):
        taskMgr.remove(self.uniqueName('watchPlaces'))
        for view in self.placeViews.values():
            view.destroy()
        self.placeViews = {}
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
        for target in self.__getTargets(layoutZoneId, key):
            target.applyOverride(key, x, y, z, h, live=True)
        messenger.send(BuildingLayoutGlobals.OVERRIDE_CHANGED_EVENT, [layoutZoneId, key])

    def clearOverride(self, layoutZoneId, key):
        zoneOverrides = self.overrides.get(layoutZoneId, {})
        zoneOverrides.pop(key, None)
        if not zoneOverrides:
            self.overrides.pop(layoutZoneId, None)
        for target in self.__getTargets(layoutZoneId, key):
            target.resetBuilding(key, live=True)
        messenger.send(BuildingLayoutGlobals.OVERRIDE_CHANGED_EVENT, [layoutZoneId, key])

    def __getTargets(self, layoutZoneId, key):
        # Loaded streets/playgrounds holding this object, plus a character whose route it is.
        targets = [view for view in BuildingLayoutView.getActiveViews(layoutZoneId) if view.hasBuilding(key)]
        route = CharacterRoutes.getRoute(layoutZoneId, key)
        if route:
            targets.append(route)
        return targets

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
        views = BuildingLayoutView.getActiveViews(layoutZoneId) if layoutZoneId is not None else []
        if views:
            return views[-1]
        # Not on a street, playground or HQ area: a facility room, boss room or interior.
        try:
            view = BuildingLayoutView.findModelViewAt(localAvatar.getPos(render))
        except Exception:
            import traceback
            self.__warnOnce(zoneId, 'Could not find the room the toon is in:\n%s' % traceback.format_exc())
            return None
        if view is None:
            self.__warnOnce(zoneId, 'No movable place loaded in zone %s (%d layout views loaded, %d of them '
                                    'model places).' % (zoneId, len(BuildingLayoutView.getActiveViews()),
                                                        len(BuildingLayoutView.getModelViews())))
        return view

    def __warnOnce(self, zoneId, text):
        # getCurrentView runs every frame while the mover is open; say each problem once per zone.
        if getattr(self, 'lastWarnedZone', None) != zoneId:
            self.lastWarnedZone = zoneId
            self.notify.warning(text)

    def getViewProblem(self):
        """A short reason, for the mover to show, why the place the toon is in can't be edited."""
        try:
            zoneId = localAvatar.zoneId
        except NameError:
            return ''
        error = BuildingLayoutView.lastError
        return 'Zone %s, %d rooms loaded.%s' % (zoneId, len(BuildingLayoutView.getModelViews()),
                                                 ' Last error: %s' % error if error else '')

    # Interiors and boss rooms

    def __watchPlaces(self, task):
        """
        Gives every loaded building interior and Cog boss room a layout view, so its pieces can be
        moved and saved moves show up. Facility rooms get theirs from their LevelMgr instead.
        """
        task.delayTime = PLACE_WATCH_PERIOD
        try:
            self.__updatePlaceViews()
        except Exception:
            # Never let the admin mover break moving around the game.
            import traceback
            self.notify.warning('Place watcher failed:\n%s' % traceback.format_exc())
        return task.again

    def __updatePlaceViews(self):
        from toontown.hood import ZoneUtil
        from toontown.suit.DistributedBossCog import DistributedBossCog
        seen = set()
        for do in list(self.cr.doId2do.values()):
            if isinstance(do, DistributedBossCog):
                root = getattr(do, 'geom', None)
                name = 'boss:%s' % do.__class__.__name__
            else:
                root = getattr(do, 'interior', None)
                if root is None:
                    continue
                zoneId = getattr(do, 'zoneId', None)
                if zoneId and not ZoneUtil.isDynamicZone(zoneId):
                    # Toon interiors are laid out per building, so each interior zone has its own layout.
                    name = 'interior:%d' % ZoneUtil.getCanonicalZoneId(zoneId)
                else:
                    name = 'interior:%s' % do.__class__.__name__
            if not hasattr(root, 'isEmpty') or root.isEmpty() or root.getParent().isEmpty():
                continue
            nodeId = root.getKey()
            seen.add(nodeId)
            if nodeId not in self.placeViews:
                self.placeViews[nodeId] = BuildingLayoutView.makeModelView(name, root)
        for nodeId in list(self.placeViews.keys()):
            view = self.placeViews[nodeId]
            if nodeId not in seen or view.root is None or view.root.isEmpty():
                view.destroy()
                del self.placeViews[nodeId]

    # Requests, checked again on the AI

    def d_requestMoveBuilding(self, layoutZoneId, key, x, y, z, h):
        self.sendUpdate('requestMoveBuilding', [layoutZoneId, key, x, y, z, h])

    def d_requestResetBuilding(self, layoutZoneId, key):
        self.sendUpdate('requestResetBuilding', [layoutZoneId, key])

    def d_requestDropCog(self, suitId, x, y, z):
        self.sendUpdate('requestDropCog', [suitId, x, y, z])
