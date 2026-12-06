"""
Ready-to-run snippets for the Python Injector window's Examples menu.

Each entry is (button label, code). All of them only change your own client,
except the emote, which plays through the normal animation broadcast.
"""

EXAMPLES = [
    ('My toon info',
     "print('Name:', localAvatar.getName())\n"
     "print('Laff:', localAvatar.getHp(), '/', localAvatar.getMaxHp())\n"
     "print('Jellybeans:', localAvatar.getMoney(), ' Bank:', localAvatar.getBankMoney())\n"
     "print('Zone:', localAvatar.zoneId)\n"
     "print('Position:', localAvatar.getPos())\n"
     "print('Access level:', localAvatar.getAccessLevel())"),

    ('Nearby objects',
     "from collections import Counter\n"
     "counts = Counter(type(obj).__name__ for obj in cr.doId2do.values())\n"
     "for name, count in counts.most_common(15):\n"
     "    print(count, name)"),

    ('Nearby toons',
     "from toontown.toon.DistributedToon import DistributedToon\n"
     "for toon in cr.doId2do.values():\n"
     "    if isinstance(toon, DistributedToon):\n"
     "        dist = (toon.getPos(render) - localAvatar.getPos(render)).length()\n"
     "        print(toon.doId, toon.getName(), 'laff', toon.getHp(), 'dist %.0f' % dist)"),

    ('Giant toon',
     "# Only the model grows; collisions and camera stay normal.\n"
     "if 'normalScale' not in globals():\n"
     "    normalScale = localAvatar.getGeomNode().getScale()\n"
     "localAvatar.getGeomNode().setScale(normalScale * 2.5)"),

    ('Tiny toon',
     "if 'normalScale' not in globals():\n"
     "    normalScale = localAvatar.getGeomNode().getScale()\n"
     "localAvatar.getGeomNode().setScale(normalScale * 0.4)"),

    ('Spin forever',
     "spin = localAvatar.getGeomNode().hprInterval(1.5, (360, 0, 0), startHpr=(0, 0, 0))\n"
     "spin.loop()\n"
     "# Stop it later with: spin.finish()"),

    ('Rainbow tint',
     "from direct.interval.IntervalGlobal import Sequence, LerpColorScaleInterval\n"
     "colors = [(1, 0.3, 0.3, 1), (1, 1, 0.3, 1), (0.3, 1, 0.3, 1), (0.3, 0.6, 1, 1), (0.8, 0.3, 1, 1)]\n"
     "rainbow = Sequence(*[LerpColorScaleInterval(localAvatar, 0.5, c) for c in colors])\n"
     "rainbow.loop()\n"
     "# Stop it later with: rainbow.finish(); localAvatar.clearColorScale()"),

    ('Ghost mode',
     "from panda3d.core import TransparencyAttrib\n"
     "localAvatar.setTransparency(TransparencyAttrib.MAlpha)\n"
     "localAvatar.setAlphaScale(0.35)"),

    ('Say something',
     "from panda3d.otp import CFSpeech, CFTimeout\n"
     "localAvatar.setChatAbsolute('Hello from the code injector!', CFSpeech | CFTimeout)"),

    ('Victory dance',
     "localAvatar.b_setAnimState('victory')"),

    ('Hop forward 20 ft',
     "localAvatar.setPos(localAvatar, 0, 20, 0)"),

    ('Toggle super speed',
     "from direct.showbase.InputStateGlobal import inputState\n"
     "inputState.set('debugRunning', not inputState.isSet('debugRunning'))\n"
     "print('Super speed:', inputState.isSet('debugRunning'))"),

    ('Wide camera (FOV 90)',
     "base.camLens.setFov(90)\n"
     "# Back to normal: from toontown.toonbase import ToontownGlobals; base.camLens.setFov(ToontownGlobals.DefaultCameraFov)"),

    ('Toggle wireframe',
     "base.toggleWireframe()"),

    ('Toggle FPS meter',
     "base.setFrameRateMeter(not base.frameRateMeter)"),

    ('Magic Cat badge size',
     "# Tweak the ~magicCat face badge on your screen (1.0 is the default).\n"
     "from toontown.toon import MagicCatFace\n"
     "MagicCatFace.SCALE = 1.2    # bigger or smaller badge\n"
     "MagicCatFace.LIFT = 0.0     # move it up (+) or down (-)\n"
     "MagicCatFace.FORWARD = 0.9  # how far in front of the head it floats\n"
     "MagicCatFace.refreshAll()"),

    ('Reset my toon',
     "for name in ('spin', 'rainbow'):\n"
     "    if name in globals():\n"
     "        globals()[name].finish()\n"
     "if 'normalScale' in globals():\n"
     "    localAvatar.getGeomNode().setScale(normalScale)\n"
     "localAvatar.getGeomNode().setH(0)\n"
     "localAvatar.clearColorScale()\n"
     "localAvatar.clearTransparency()\n"
     "print('Toon reset.')"),
]
