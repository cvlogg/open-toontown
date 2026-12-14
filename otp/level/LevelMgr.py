from direct.showbase.PythonUtil import Functor
from panda3d.core import NodePath
from . import LevelMgrBase

class LevelMgr(LevelMgrBase.LevelMgrBase):

    def __init__(self, level, entId):
        LevelMgrBase.LevelMgrBase.__init__(self, level, entId)
        self.geom = loader.loadModel(self.modelFilename)
        if not self.geom:
            import pdb
            pdb.set_trace()
        self.layoutView = None
        self.__makeLayoutView()
        if self.layoutView:
            self.accept(self.level.getLevelPostCreateEvent(), self.__addModelEntities)
        self.zoneNums = []
        self.level.zoneNum2zoneId = {}
        self.level.zoneId2zoneNum = {}
        self.accept(self.level.getEntityOfTypeCreateEvent('zone'), self.handleZoneCreated)

    def __makeLayoutView(self):
        # Let the admin mover move this facility room's pieces (factory, mint, DA office, golf course).
        # Done now, before the level's own objects (crates, goons, platforms) are attached to the model.
        try:
            from toontown.building.BuildingLayoutView import makeModelView
            self.layoutView = makeModelView('level:%s' % self.modelFilename, self.geom)
        except Exception as e:
            import traceback
            self.notify.warning('Could not make a layout view for %s:\n%s' % (self.modelFilename,
                                                                              traceback.format_exc()))
            self.layoutView = None
            try:
                from toontown.building import BuildingLayoutView
                BuildingLayoutView.lastError = '%s: %s: %s' % (self.modelFilename, e.__class__.__name__, e)
            except Exception:
                pass

    def __addModelEntities(self):
        # The level's static props (crates, money stacks, barrels...) are model entities placed from
        # its spec, not part of the room model; make them movable too. Keyed by entity id.
        view = self.layoutView
        if not view or view.root is None:
            return
        try:
            for entId in self.level.entType2ids.get('model', []):
                entity = self.level.getEntity(entId)
                if entity is not None and not entity.isEmpty() and getattr(entity, 'model', None):
                    view.addPiece('hq:entity_%d' % entId, NodePath(entity))
        except Exception:
            import traceback
            self.notify.warning('Could not add model entities to the layout view:\n%s' % traceback.format_exc())

    def destroy(self):
        if self.layoutView:
            self.layoutView.destroy()
            self.layoutView = None
        del self.level.zoneIds
        del self.level.zoneId2zoneNum
        del self.level.zoneNum2zoneId
        self.geom.removeNode()
        del self.geom
        LevelMgrBase.LevelMgrBase.destroy(self)

    def handleZoneCreated(self, entId):
        zoneEnt = self.level.getEntity(entId)
        self.zoneNums.append(zoneEnt.entId)
        self.privAssignZoneIds()
        self.accept(self.level.getEntityDestroyEvent(entId), Functor(self.handleZoneDestroy, entId))

    def handleZoneDestroy(self, entId):
        zoneEnt = self.level.getEntity(entId)
        del self.level.zoneId2zoneNum[self.level.zoneNum2zoneId[zoneEnt.entId]]
        del self.level.zoneNum2zoneId[zoneEnt.entId]
        self.zoneNums.remove(zoneEnt.entId)
        self.privAssignZoneIds()

    def privAssignZoneIds(self):
        self.zoneNums.sort()
        for i in range(len(self.zoneNums)):
            zoneNum = self.zoneNums[i]
            zoneEnt = self.level.getEntity(zoneNum)
            zoneId = self.level.zoneIds[i]
            zoneEnt.setZoneId(zoneId)
            self.level.zoneNum2zoneId[zoneNum] = zoneId
            self.level.zoneId2zoneNum[zoneId] = zoneNum
