"""
Admin tool: click something to select it, drag it along the ground to move it.

What can be picked:
  * buildings, props, tunnels, signs and NPC Toon spots (BuildingLayoutView),
  * classic characters such as Mickey, whose whole walking route moves
    (CharacterRoutes.CharacterRoute),
  * street Cogs, which are dropped onto the nearest suit path point (CogTarget).

For the first two the drag is a local preview. When the mouse button is
released the final position goes to the AI's layout manager, which checks
the admin's access, saves it and broadcasts it to every client. A Cog drag
moves a marker; on release the AI replaces the Cog with one that flies in
at the marker.
"""

from panda3d.core import (CollisionHandlerQueue, CollisionNode, CollisionRay, CollisionTraverser, GeomNode,
                          LineSegs, NodePath, Plane, Point3, Vec3)

from direct.directnotify import DirectNotifyGlobal

from toontown.admin.AdminMenu import destroyWidgets, HINT_COLOR, AdminTool, isOverGui, makeButton, makeLabel
from toontown.building import BuildingLayoutGlobals
from toontown.building import CharacterRoutes

SELECTED_COLOR_SCALE = (1.0, 0.85, 0.45, 1.0)
WHEEL_ROTATE_STEP = 5.0
BUTTON_ROTATE_STEP = 15.0
SNAP_STEPS = [0.0, 1.0, 5.0, 10.0]
UNDO_LIMIT = 20
MAX_DRAG_DISTANCE = 1000.0

# An overhead camera: (ideal pos, look-at, look-at page up, look-at page down, disable smart cam).
OVERHEAD_CAMERA = (Point3(0.0, -35.0, 85.0), Point3(0.0, -33.5, 82.5), Point3(0.0, 1.5, 12.38),
                   Point3(0.0, 1.5, -3.1), 1)


class CogTarget:
    """
    A street Cog picked by the tool. It has the same calls as BuildingLayoutView,
    but moves a ring marker instead of the Cog, since the Cog keeps walking
    until the AI replaces it.
    """
    isCog = True

    def __init__(self, suit, layoutZoneId):
        self.suit = suit
        self.layoutZoneId = layoutZoneId
        self.root = render
        self.key = 'Cog: %s' % suit.getName()
        segs = LineSegs('cogDropMarker')
        segs.setThickness(3)
        segs.setColor(1, 0.3, 0.2, 1)
        import math
        for i in range(33):
            angle = 2 * math.pi * i / 32
            point = (3 * math.cos(angle), 3 * math.sin(angle), 0.2)
            if i == 0:
                segs.moveTo(*point)
            else:
                segs.drawTo(*point)
        self.marker = render.attachNewNode(segs.create())
        self.marker.setPos(suit.getPos(render))
        self.marker.setLightOff()

    def destroy(self):
        self.marker.removeNode()
        self.suit = None

    def isValid(self):
        return self.suit is not None and not self.suit.isEmpty() and self.suit.doId in base.cr.doId2do

    def getNodePaths(self, key):
        return [self.suit] if self.isValid() else []

    def getTransform(self, key):
        pos = self.marker.getPos(render)
        return (pos[0], pos[1], pos[2], 0.0)

    def getRootPos(self, key):
        return self.marker.getPos(render)

    def rootPointToFrame(self, key, point):
        return Point3(point)

    def applyOverride(self, key, x, y, z, h, live=False):
        self.marker.setPos(render, x, y, z)
        return True

    def resetBuilding(self, key, live=False):
        if self.isValid():
            self.marker.setPos(self.suit.getPos(render))
        return True


class BuildingMoverTool(AdminTool):
    notify = DirectNotifyGlobal.directNotify.newCategory('BuildingMoverTool')
    name = 'Move objects'

    def __init__(self, menu):
        AdminTool.__init__(self, menu)
        # The street or playground the local toon is in.
        self.view = None
        # What the selection belongs to: self.view, a CharacterRoute or a CogTarget.
        self.source = None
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
        destroyWidgets(self.widgets)
        self.widgets = []
        if self.pickerNP:
            self.pickerNP.removeNode()
            self.pickerNP = None
        self.traverser = None
        self.undoStack = []
        AdminTool.exit(self)

    # GUI

    def __makeGui(self, panel):
        panel.grid_columnconfigure(0, weight=1, uniform='mover')
        panel.grid_columnconfigure(1, weight=1, uniform='mover')
        self.selectedLabel = makeLabel(panel, '', size=11, bold=True)
        self.selectedLabel.grid(row=0, column=0, columnspan=2, sticky='ew', pady=(4, 2))
        self.positionLabel = makeLabel(panel, '')
        self.positionLabel.grid(row=1, column=0, columnspan=2, sticky='ew')
        self.statusLabel = makeLabel(panel, '')
        self.statusLabel.grid(row=2, column=0, columnspan=2, sticky='ew', pady=(2, 8))
        self.rotateLeftButton = makeButton(panel, 'Turn left 15', self.__rotateSelected,
                                           extraArgs=[BUTTON_ROTATE_STEP])
        self.rotateRightButton = makeButton(panel, 'Turn right 15', self.__rotateSelected,
                                            extraArgs=[-BUTTON_ROTATE_STEP])
        self.undoButton = makeButton(panel, 'Undo', self.__undo)
        self.resetButton = makeButton(panel, 'Reset position', self.__resetSelected)
        self.snapButton = makeButton(panel, '', self.__cycleSnap)
        self.cameraButton = makeButton(panel, 'Overhead camera', self.__toggleOverhead)
        buttons = [self.rotateLeftButton, self.rotateRightButton, self.undoButton, self.resetButton,
                   self.snapButton, self.cameraButton]
        for i, button in enumerate(buttons):
            button.grid(row=3 + i // 2, column=i % 2, sticky='ew', padx=(0 if i % 2 == 0 else 4, 0), pady=2)
        self.helpLabel = makeLabel(
            panel, 'Click a building, prop, NPC, character or Cog in the game window, then drag it along '
                   'the ground. The mouse wheel turns it. Moves save when you let go. '
                   'Characters move their whole walking route; Cogs drop in at the nearest path point.',
            fg=HINT_COLOR)
        self.helpLabel.grid(row=6, column=0, columnspan=2, sticky='ew', pady=(10, 0))
        self.widgets = [self.selectedLabel, self.positionLabel, self.statusLabel, self.rotateLeftButton,
                        self.rotateRightButton, self.undoButton, self.resetButton, self.snapButton,
                        self.cameraButton, self.helpLabel]

    def __isCog(self):
        return getattr(self.source, 'isCog', False)

    def __hasGui(self):
        # False once the tool has left, or Tk tore the window down under it.
        try:
            return bool(self.widgets) and bool(self.selectedLabel.winfo_exists())
        except Exception:
            return False

    def __updateLabels(self):
        if not self.__hasGui():
            return
        if self.view is None:
            self.selectedLabel['text'] = "Objects can't be moved here."
        elif self.selectedKey is None:
            self.selectedLabel['text'] = 'Nothing selected.'
        elif CharacterRoutes.getRoute(self.view.layoutZoneId, self.selectedKey) is self.source:
            self.selectedLabel['text'] = '%s (whole route)' % self.selectedKey
        else:
            self.selectedLabel['text'] = self.selectedKey
        transform = self.source.getTransform(self.selectedKey) if self.source and self.selectedKey else None
        if transform:
            x, y, z, h = transform
            self.positionLabel['text'] = 'x %.1f   y %.1f   z %.1f   h %.0f' % (x, y, z, h)
        else:
            self.positionLabel['text'] = ''
        snap = SNAP_STEPS[self.snapIndex]
        self.snapButton['text'] = 'Snap: %d ft' % snap if snap else 'Snap: off'
        self.cameraButton['text'] = 'Normal camera' if self.overhead else 'Overhead camera'
        canTurn = self.selectedKey is not None and not self.__isCog()
        for button in (self.rotateLeftButton, self.rotateRightButton, self.resetButton):
            button['state'] = 'normal' if canTurn else 'disabled'
        self.undoButton['state'] = 'normal' if self.undoStack else 'disabled'

    def __setStatus(self, text):
        if self.__hasGui():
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

    def __pick(self):
        """Returns (source, key) for what is under the mouse, or (None, None)."""
        if not self.view or not base.mouseWatcherNode.hasMouse():
            return None, None
        self.pickerRay.setFromLens(base.camNode, base.mouseWatcherNode.getMouse())
        self.pickerQueue.clearEntries()
        self.traverser.traverse(render)
        self.pickerQueue.sortEntries()
        for i in range(self.pickerQueue.getNumEntries()):
            hit = self.pickerQueue.getEntry(i).getIntoNodePath()
            if hit.isHidden() or hit.isStashed():
                continue
            key = self.view.findKeyForNodePath(hit)
            if key is not None:
                return self.view, key
            route = CharacterRoutes.findRouteForNodePath(hit)
            if route is not None and route.layoutZoneId == self.view.layoutZoneId:
                return route, route.key
            suit = self.__findSuit(hit)
            if suit is not None:
                target = CogTarget(suit, self.view.layoutZoneId)
                return target, target.key
            # The first visible thing hit that can't move (the ground, a toon) blocks the click.
            return None, None
        return None, None

    def __findSuit(self, nodePath):
        from toontown.suit.DistributedSuit import DistributedSuit
        suitKeys = {}
        for do in base.cr.doId2do.values():
            if isinstance(do, DistributedSuit) and not do.isEmpty():
                suitKeys[do.node()] = do
        np = NodePath(nodePath)
        while not np.isEmpty():
            suit = suitKeys.get(np.node())
            if suit is not None:
                return suit
            np = np.getParent()
        return None

    def __mouseGroundPoint(self, z):
        """Where the mouse ray meets the horizontal plane at height z, in the source root's space."""
        if not base.mouseWatcherNode.hasMouse():
            return None
        nearPoint, farPoint = Point3(), Point3()
        if not base.camLens.extrude(base.mouseWatcherNode.getMouse(), nearPoint, farPoint):
            return None
        root = self.source.root
        nearPoint = root.getRelativePoint(base.cam, nearPoint)
        farPoint = root.getRelativePoint(base.cam, farPoint)
        hit = Point3()
        if not Plane(Vec3(0, 0, 1), Point3(0, 0, z)).intersectsLine(hit, nearPoint, farPoint):
            return None
        # Ignore hits behind the camera or near the horizon, where a tiny mouse move flings the object.
        if (hit - nearPoint).dot(farPoint - nearPoint) <= 0 or (hit - nearPoint).length() > MAX_DRAG_DISTANCE:
            return None
        return hit

    # Selection

    def __select(self, source, key):
        if source is self.source and key == self.selectedKey:
            return
        self.__deselect()
        self.source = source
        self.selectedKey = key
        for np in source.getNodePaths(key):
            np.setColorScale(*SELECTED_COLOR_SCALE)
        self.__setStatus('')
        self.__updateLabels()

    def __deselect(self):
        if self.selectedKey is not None and self.source:
            for np in self.source.getNodePaths(self.selectedKey):
                if not np.isEmpty():
                    np.clearColorScale()
            if self.__isCog():
                self.source.destroy()
        self.source = None
        self.selectedKey = None
        self.__updateLabels()

    # Mouse

    def __handleMouseDown(self):
        if isOverGui() or not self.view:
            return
        source, key = self.__pick()
        if key is None:
            self.__deselect()
            return
        self.__select(source, key)
        self.__startDrag()

    def __handleMouseUp(self):
        self.__stopDrag(send=True)

    def __startDrag(self):
        # Dragging happens on a horizontal plane through the object, in the root's space;
        # each frame the point is converted into the object's own frame (see BuildingLayoutView).
        rootPos = self.source.getRootPos(self.selectedKey)
        hit = self.__mouseGroundPoint(rootPos[2])
        if hit is None:
            return
        self.dragging = True
        self.dragZ = rootPos[2]
        self.dragStart = self.source.getTransform(self.selectedKey)
        self.dragOffset = rootPos - hit
        taskMgr.add(self.__dragTask, self.__taskName('drag'))

    def __dragTask(self, task):
        if not self.dragging or not self.source or self.selectedKey is None:
            return task.done
        hit = self.__mouseGroundPoint(self.dragZ)
        if hit is not None:
            local = self.source.rootPointToFrame(self.selectedKey, hit + self.dragOffset)
            x, y, z = local[0], local[1], self.dragStart[2]
            snap = SNAP_STEPS[self.snapIndex]
            if snap:
                x, y = round(x / snap) * snap, round(y / snap) * snap
            h = self.source.getTransform(self.selectedKey)[3]
            self.source.applyOverride(self.selectedKey, x, y, z, h)
            self.__updateLabels()
        return task.cont

    def __stopDrag(self, send):
        if not self.dragging:
            return
        self.dragging = False
        taskMgr.remove(self.__taskName('drag'))
        if not send or not self.source or self.selectedKey is None:
            return
        transform = self.source.getTransform(self.selectedKey)
        if self.__samePlace(transform, self.dragStart):
            return
        if self.__isCog():
            self.__dropCog(transform)
        else:
            self.__requestMove(self.selectedKey, transform, self.dragStart)

    # Actions

    def __dropCog(self, transform):
        mgr = base.cr.buildingLayoutMgr
        if not mgr or not mgr.canEdit() or not self.source.isValid():
            self.__setStatus("You can't move that Cog.")
            return
        mgr.d_requestDropCog(self.source.suit.doId, transform[0], transform[1], transform[2])
        self.__setStatus('Dropping the Cog in at the nearest path point...')
        self.__deselect()

    def __rotateSelected(self, degrees):
        if self.selectedKey is None or not self.source or self.__isCog():
            return
        before = self.source.getTransform(self.selectedKey)
        x, y, z, h = before
        after = (x, y, z, BuildingLayoutGlobals.normalizeHeading(h + degrees))
        self.source.applyOverride(self.selectedKey, *after)
        if not self.dragging:
            self.__requestMove(self.selectedKey, after, before)
        self.__updateLabels()

    def __requestMove(self, key, transform, previous):
        mgr = base.cr.buildingLayoutMgr
        layoutZoneId = self.source.layoutZoneId
        if not mgr or not mgr.canEdit():
            self.__setStatus("You don't have access to move objects.")
            self.source.applyOverride(key, *previous)
            self.__updateLabels()
            return
        wasMoved = key in mgr.getZoneOverrides(layoutZoneId)
        self.undoStack.append((layoutZoneId, key, previous if wasMoved else None))
        del self.undoStack[:-UNDO_LIMIT]
        mgr.d_requestMoveBuilding(layoutZoneId, key, *transform)
        self.__expectConfirmation(self.source, key)
        self.__setStatus('Saving...')
        self.__updateLabels()

    def __expectConfirmation(self, source, key):
        # The AI answers an accepted request with a broadcast. If none comes, it was
        # rejected, so put the object back where the server says it is.
        taskMgr.remove(self.__taskName('confirm'))
        taskMgr.doMethodLater(3.0, self.__confirmTimeout, self.__taskName('confirm'), extraArgs=[source, key])

    def __confirmTimeout(self, source, key):
        mgr = base.cr.buildingLayoutMgr
        if not mgr or source is None or source.root is None:
            return
        transform = mgr.getZoneOverrides(source.layoutZoneId).get(key)
        if transform:
            source.applyOverride(key, *transform)
        else:
            source.resetBuilding(key)
        self.__setStatus("The server didn't accept that change.")
        self.__updateLabels()

    def __resetSelected(self):
        mgr = base.cr.buildingLayoutMgr
        if self.selectedKey is None or not mgr or not self.source or self.__isCog():
            return
        layoutZoneId = self.source.layoutZoneId
        if self.selectedKey not in mgr.getZoneOverrides(layoutZoneId):
            self.__setStatus('This is already where it started.')
            return
        before = self.source.getTransform(self.selectedKey)
        self.undoStack.append((layoutZoneId, self.selectedKey, before))
        mgr.d_requestResetBuilding(layoutZoneId, self.selectedKey)
        self.__expectConfirmation(self.source, self.selectedKey)
        self.__setStatus('Resetting...')
        self.__updateLabels()

    def __undo(self):
        mgr = base.cr.buildingLayoutMgr
        if not self.undoStack or not mgr:
            return
        layoutZoneId, key, savedTransform = self.undoStack.pop()
        if not self.view or layoutZoneId != self.view.layoutZoneId:
            self.__setStatus('That move was in another area.')
            self.__updateLabels()
            return
        source = self.view if self.view.hasBuilding(key) else CharacterRoutes.getRoute(layoutZoneId, key)
        if savedTransform is None:
            mgr.d_requestResetBuilding(layoutZoneId, key)
        else:
            mgr.d_requestMoveBuilding(layoutZoneId, key, *savedTransform)
        if source is not None:
            self.__expectConfirmation(source, key)
            self.__select(source, key)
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
        lost = self.__isCog() and not self.source.isValid()
        if view is not self.view or lost:
            self.__stopDrag(send=False)
            self.__deselect()
            self.view = view
            self.__setStatus('That Cog is gone.' if lost else '')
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
