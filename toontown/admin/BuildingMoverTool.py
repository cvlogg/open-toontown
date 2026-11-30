"""
Admin tool: click a building, prop or NPC to select it, drag it along the ground to move it.

The drag is a local preview only. When the mouse button is released the
final position goes to the AI's building layout manager, which checks the
admin's access, saves it and broadcasts it to every client.
"""

from panda3d.core import (CollisionHandlerQueue, CollisionNode, CollisionRay, CollisionTraverser, GeomNode,
                          Plane, Point3, TextNode, Vec3)

from direct.directnotify import DirectNotifyGlobal
from direct.gui.DirectGui import DGG

from toontown.admin.AdminMenu import AdminTool, isOverGui, makeButton, makeLabel
from toontown.building import BuildingLayoutGlobals

SELECTED_COLOR_SCALE = (1.0, 0.85, 0.45, 1.0)
DISABLED_COLOR_SCALE = (0.55, 0.55, 0.55, 1.0)
WHEEL_ROTATE_STEP = 5.0
BUTTON_ROTATE_STEP = 15.0
SNAP_STEPS = [0.0, 1.0, 5.0, 10.0]
UNDO_LIMIT = 20
MAX_DRAG_DISTANCE = 1000.0

# An overhead camera: (ideal pos, look-at, look-at page up, look-at page down, disable smart cam).
OVERHEAD_CAMERA = (Point3(0.0, -35.0, 85.0), Point3(0.0, -33.5, 82.5), Point3(0.0, 1.5, 12.38),
                   Point3(0.0, 1.5, -3.1), 1)


class BuildingMoverTool(AdminTool):
    notify = DirectNotifyGlobal.directNotify.newCategory('BuildingMoverTool')
    name = 'Move objects'

    def __init__(self, menu):
        AdminTool.__init__(self, menu)
        self.view = None
        self.selectedKey = None
        self.dragging = False
        self.dragOffset = Vec3(0)
        self.dragStart = None
        self.dragZ = 0.0
        self.snapIndex = 0
        self.overhead = False
        self.undoStack = []
        self.widgets = []
        self.traverser = None
        self.pickerNP = None
        self.pickerRay = None
        self.pickerQueue = None

    # AdminTool

    def enter(self, panel):
        AdminTool.enter(self, panel)
        self.__makeGui(panel)
        self.__makePicker()
        self.accept('mouse1', self.__handleMouseDown)
        self.accept('mouse1-up', self.__handleMouseUp)
        self.accept('wheel_up', self.__rotateSelected, [WHEEL_ROTATE_STEP])
        self.accept('wheel_down', self.__rotateSelected, [-WHEEL_ROTATE_STEP])
        self.accept(BuildingLayoutGlobals.OVERRIDE_CHANGED_EVENT, self.__handleOverrideChanged)
        taskMgr.add(self.__watchZoneTask, self.__taskName('watchZone'))
        self.__refreshView()
        self.__updateLabels()

    def exit(self):
        self.__stopDrag(send=False)
        self.__deselect()
        if self.overhead:
            self.__toggleOverhead()
        taskMgr.remove(self.__taskName('watchZone'))
        taskMgr.remove(self.__taskName('confirm'))
        for widget in self.widgets:
            widget.destroy()
        self.widgets = []
        if self.pickerNP:
            self.pickerNP.removeNode()
            self.pickerNP = None
        self.traverser = None
        self.undoStack = []
        AdminTool.exit(self)

    # GUI

    def __makeGui(self, panel):
        self.selectedLabel = makeLabel(panel, '', (0.04, 0, -0.06), scale=0.038, wordwrap=20)
        self.positionLabel = makeLabel(panel, '', (0.04, 0, -0.2), scale=0.035)
        self.statusLabel = makeLabel(panel, '', (0.04, 0, -0.26), scale=0.033, wordwrap=22)
        self.rotateLeftButton = makeButton(panel, 'Turn left 15', self.__rotateSelected, (0.21, 0, -0.38),
                                           extraArgs=[BUTTON_ROTATE_STEP])
        self.rotateRightButton = makeButton(panel, 'Turn right 15', self.__rotateSelected, (0.61, 0, -0.38),
                                            extraArgs=[-BUTTON_ROTATE_STEP])
        self.undoButton = makeButton(panel, 'Undo', self.__undo, (0.21, 0, -0.47))
        self.resetButton = makeButton(panel, 'Reset position', self.__resetSelected, (0.61, 0, -0.47))
        self.snapButton = makeButton(panel, '', self.__cycleSnap, (0.21, 0, -0.56))
        self.cameraButton = makeButton(panel, 'Overhead camera', self.__toggleOverhead, (0.61, 0, -0.56))
        self.helpLabel = makeLabel(
            panel, 'Click a building, prop or NPC to select it, then drag it along the ground. '
                   'The mouse wheel turns it. Moves save when you let go.',
            (0.04, 0, -0.68), scale=0.032, wordwrap=24)
        self.widgets = [self.selectedLabel, self.positionLabel, self.statusLabel, self.rotateLeftButton,
                        self.rotateRightButton, self.undoButton, self.resetButton, self.snapButton,
                        self.cameraButton, self.helpLabel]

    def __updateLabels(self):
        if not self.widgets:
            return
        if self.view is None:
            self.selectedLabel['text'] = "Objects can't be moved here."
        elif self.selectedKey is None:
            self.selectedLabel['text'] = 'Nothing selected.'
        else:
            self.selectedLabel['text'] = self.selectedKey
        transform = self.view.getTransform(self.selectedKey) if self.view and self.selectedKey else None
        if transform:
            x, y, z, h = transform
            self.positionLabel['text'] = 'x %.1f   y %.1f   z %.1f   h %.0f' % (x, y, z, h)
        else:
            self.positionLabel['text'] = ''
        snap = SNAP_STEPS[self.snapIndex]
        self.snapButton['text'] = 'Snap: %d ft' % snap if snap else 'Snap: off'
        self.cameraButton['text'] = 'Normal camera' if self.overhead else 'Overhead camera'
        hasSelection = self.selectedKey is not None
        for button in (self.rotateLeftButton, self.rotateRightButton, self.resetButton):
            button['state'] = DGG.NORMAL if hasSelection else DGG.DISABLED
            button.setColorScale(*((1, 1, 1, 1) if hasSelection else DISABLED_COLOR_SCALE))
        self.undoButton['state'] = DGG.NORMAL if self.undoStack else DGG.DISABLED
        self.undoButton.setColorScale(*((1, 1, 1, 1) if self.undoStack else DISABLED_COLOR_SCALE))

    def __setStatus(self, text):
        if self.widgets:
            self.statusLabel['text'] = text

    # Picking

    def __makePicker(self):
        self.traverser = CollisionTraverser('buildingMoverPicker')
        self.pickerQueue = CollisionHandlerQueue()
        pickerNode = CollisionNode('buildingMoverRay')
        pickerNode.setFromCollideMask(GeomNode.getDefaultCollideMask())
        pickerNode.setIntoCollideMask(0)
        self.pickerRay = CollisionRay()
        pickerNode.addSolid(self.pickerRay)
        self.pickerNP = base.cam.attachNewNode(pickerNode)
        self.traverser.addCollider(self.pickerNP, self.pickerQueue)

    def __pickBuilding(self):
        if not self.view or not base.mouseWatcherNode.hasMouse():
            return None
        self.pickerRay.setFromLens(base.camNode, base.mouseWatcherNode.getMouse())
        self.pickerQueue.clearEntries()
        self.traverser.traverse(self.view.root)
        self.pickerQueue.sortEntries()
        for i in range(self.pickerQueue.getNumEntries()):
            entry = self.pickerQueue.getEntry(i)
            key = self.view.findKeyForNodePath(entry.getIntoNodePath())
            if key is not None:
                return key
            # The first thing hit that isn't a building (a tree, the ground) blocks the click.
            return None
        return None

    def __mouseGroundPoint(self, z):
        """Where the mouse ray meets the horizontal plane at height z, in the view root's space."""
        if not base.mouseWatcherNode.hasMouse():
            return None
        nearPoint, farPoint = Point3(), Point3()
        if not base.camLens.extrude(base.mouseWatcherNode.getMouse(), nearPoint, farPoint):
            return None
        root = self.view.root
        nearPoint = root.getRelativePoint(base.cam, nearPoint)
        farPoint = root.getRelativePoint(base.cam, farPoint)
        hit = Point3()
        if not Plane(Vec3(0, 0, 1), Point3(0, 0, z)).intersectsLine(hit, nearPoint, farPoint):
            return None
        # Ignore hits behind the camera or near the horizon, where a tiny mouse move flings the building.
        if (hit - nearPoint).dot(farPoint - nearPoint) <= 0 or (hit - nearPoint).length() > MAX_DRAG_DISTANCE:
            return None
        return hit

    # Selection

    def __select(self, key):
        if key == self.selectedKey:
            return
        self.__deselect()
        self.selectedKey = key
        for np in self.view.getNodePaths(key):
            np.setColorScale(*SELECTED_COLOR_SCALE)
        self.__setStatus('')
        self.__updateLabels()

    def __deselect(self):
        if self.selectedKey is not None and self.view:
            for np in self.view.getNodePaths(self.selectedKey):
                if not np.isEmpty():
                    np.clearColorScale()
        self.selectedKey = None
        self.__updateLabels()

    # Mouse

    def __handleMouseDown(self):
        if isOverGui() or not self.view:
            return
        key = self.__pickBuilding()
        if key is None:
            self.__deselect()
            return
        self.__select(key)
        self.__startDrag()

    def __handleMouseUp(self):
        self.__stopDrag(send=True)

    def __startDrag(self):
        # Dragging happens on a horizontal plane through the object, in the DNA root's space;
        # each frame the point is converted into the object's own frame (see BuildingLayoutView).
        rootPos = self.view.getRootPos(self.selectedKey)
        hit = self.__mouseGroundPoint(rootPos[2])
        if hit is None:
            return
        self.dragging = True
        self.dragZ = rootPos[2]
        self.dragStart = self.view.getTransform(self.selectedKey)
        self.dragOffset = rootPos - hit
        taskMgr.add(self.__dragTask, self.__taskName('drag'))

    def __dragTask(self, task):
        if not self.dragging or not self.view or self.selectedKey is None:
            return task.done
        hit = self.__mouseGroundPoint(self.dragZ)
        if hit is not None:
            local = self.view.rootPointToFrame(self.selectedKey, hit + self.dragOffset)
            x, y, z = local[0], local[1], self.dragStart[2]
            snap = SNAP_STEPS[self.snapIndex]
            if snap:
                x, y = round(x / snap) * snap, round(y / snap) * snap
            h = self.view.getTransform(self.selectedKey)[3]
            self.view.applyOverride(self.selectedKey, x, y, z, h)
            self.__updateLabels()
        return task.cont

    def __stopDrag(self, send):
        if not self.dragging:
            return
        self.dragging = False
        taskMgr.remove(self.__taskName('drag'))
        if not send or not self.view or self.selectedKey is None:
            return
        transform = self.view.getTransform(self.selectedKey)
        if self.__samePlace(transform, self.dragStart):
            return
        self.__requestMove(self.selectedKey, transform, self.dragStart)

    # Actions

    def __rotateSelected(self, degrees):
        if self.selectedKey is None or not self.view:
            return
        before = self.view.getTransform(self.selectedKey)
        x, y, z, h = before
        after = (x, y, z, BuildingLayoutGlobals.normalizeHeading(h + degrees))
        self.view.applyOverride(self.selectedKey, *after)
        if not self.dragging:
            self.__requestMove(self.selectedKey, after, before)
        self.__updateLabels()

    def __requestMove(self, key, transform, previous):
        mgr = base.cr.buildingLayoutMgr
        if not mgr or not mgr.canEdit():
            self.__setStatus("You don't have access to move objects.")
            self.view.applyOverride(key, *previous)
            self.__updateLabels()
            return
        wasMoved = key in mgr.getZoneOverrides(self.view.layoutZoneId)
        self.undoStack.append((self.view.layoutZoneId, key, previous if wasMoved else None, previous))
        del self.undoStack[:-UNDO_LIMIT]
        mgr.d_requestMoveBuilding(self.view.layoutZoneId, key, *transform)
        self.__expectConfirmation(key)
        self.__setStatus('Saving...')
        self.__updateLabels()

    def __expectConfirmation(self, key):
        # The AI answers an accepted request with a broadcast. If none comes, it was
        # rejected, so put the building back where the server says it is.
        taskMgr.remove(self.__taskName('confirm'))
        taskMgr.doMethodLater(3.0, self.__confirmTimeout, self.__taskName('confirm'), extraArgs=[key])

    def __confirmTimeout(self, key):
        if not self.view:
            return
        mgr = base.cr.buildingLayoutMgr
        transform = mgr.getZoneOverrides(self.view.layoutZoneId).get(key) if mgr else None
        if transform:
            self.view.applyOverride(key, *transform)
        else:
            self.view.resetBuilding(key)
        self.__setStatus("The server didn't accept that change.")
        self.__updateLabels()

    def __resetSelected(self):
        mgr = base.cr.buildingLayoutMgr
        if self.selectedKey is None or not mgr or not self.view:
            return
        if self.selectedKey not in mgr.getZoneOverrides(self.view.layoutZoneId):
            self.__setStatus('This is already where the DNA file has it.')
            return
        before = self.view.getTransform(self.selectedKey)
        self.undoStack.append((self.view.layoutZoneId, self.selectedKey, before, before))
        mgr.d_requestResetBuilding(self.view.layoutZoneId, self.selectedKey)
        self.__expectConfirmation(self.selectedKey)
        self.__setStatus('Resetting...')
        self.__updateLabels()

    def __undo(self):
        mgr = base.cr.buildingLayoutMgr
        if not self.undoStack or not mgr:
            return
        layoutZoneId, key, savedTransform, _ = self.undoStack.pop()
        if not self.view or layoutZoneId != self.view.layoutZoneId:
            self.__setStatus('That move was in another area.')
            self.__updateLabels()
            return
        if savedTransform is None:
            mgr.d_requestResetBuilding(layoutZoneId, key)
        else:
            mgr.d_requestMoveBuilding(layoutZoneId, key, *savedTransform)
        self.__expectConfirmation(key)
        self.__select(key)
        self.__setStatus('Undoing...')
        self.__updateLabels()

    def __cycleSnap(self):
        self.snapIndex = (self.snapIndex + 1) % len(SNAP_STEPS)
        self.__updateLabels()

    def __toggleOverhead(self):
        self.overhead = not self.overhead
        try:
            if self.overhead:
                localAvatar.setCameraSettings(OVERHEAD_CAMERA)
            else:
                localAvatar.setCameraPositionByIndex(localAvatar.cameraIndex)
        except NameError:
            pass
        self.__updateLabels()

    # Events

    def __handleOverrideChanged(self, layoutZoneId, key):
        if self.view and layoutZoneId == self.view.layoutZoneId:
            taskMgr.remove(self.__taskName('confirm'))
            if key == self.selectedKey:
                self.__setStatus('Saved.')
                self.__updateLabels()

    def __watchZoneTask(self, task):
        mgr = base.cr.buildingLayoutMgr
        view = mgr.getCurrentView() if mgr else None
        if view is not self.view:
            self.__stopDrag(send=False)
            self.__deselect()
            self.view = view
            self.__setStatus('')
            self.__updateLabels()
        return task.cont

    def __refreshView(self):
        mgr = base.cr.buildingLayoutMgr
        self.view = mgr.getCurrentView() if mgr else None

    # Helpers

    def __taskName(self, name):
        return 'BuildingMoverTool-%s-%d' % (name, id(self))

    @staticmethod
    def __samePlace(a, b):
        if a is None or b is None:
            return False
        return all(abs(i - j) < 0.01 for i, j in zip(a, b))
