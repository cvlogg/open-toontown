"""
Client side visuals for the admin menu's Fun tab: sky and weather overrides,
toon sizes and freeze tints, and one-off effects such as a piano falling on
a toon. DistributedAdminFunMgr decides what to show; this file shows it.
"""

import random

from panda3d.core import CompassEffect, NodePath, OmniBoundingVolume, Point3, Vec3, Vec4

from direct.directnotify import DirectNotifyGlobal
from direct.interval.IntervalGlobal import (Func, LerpColorScaleInterval, LerpHprInterval, LerpPosInterval,
                                            LerpScaleInterval, Parallel, Sequence, SoundInterval, Wait)

from toontown.admin import FunGlobals

notify = DirectNotifyGlobal.directNotify.newCategory('FunEffects')

FROZEN_COLOR_SCALE = Vec4(0.55, 0.8, 1.3, 1.0)

# Sky mode -> (sky model or None for the hood's own sky, render tint).
SKY_LOOKS = {
    'normal': (None, None),
    'day': ('phase_3.5/models/props/TT_sky', Vec4(1.0, 1.0, 1.0, 1.0)),
    'dusk': ('phase_3.5/models/props/TT_sky', Vec4(1.0, 0.72, 0.55, 1.0)),
    'night': ('phase_8/models/props/DL_sky', Vec4(0.42, 0.48, 0.78, 1.0)),
    'spooky': ('phase_3.5/models/props/BR_sky', Vec4(0.55, 0.42, 0.7, 1.0)),
}
WEATHER_TINTS = {'clear': None, 'rain': Vec4(0.78, 0.8, 0.86, 1.0), 'snow': Vec4(0.95, 0.97, 1.05, 1.0)}

DROP_SOUNDS = {'flowerpot': 'AA_drop_flowerpot.ogg', 'sandbag': 'AA_drop_sandbag.ogg', 'anvil': 'AA_drop_anvil.ogg',
               'weight': 'AA_drop_bigweight.ogg', 'safe': 'AA_drop_safe.ogg', 'piano': 'AA_drop_piano.ogg'}
DROP_HEIGHT = 40.0
DROP_TIME = 0.9


# Toon looks

def getToonGeom(toon):
    try:
        geom = toon.getGeomNode()
    except Exception:
        return None
    if geom is None or geom.isEmpty():
        return None
    return geom


def getBodyScale(toon):
    """The scale the toon's own DNA gives its model (small, medium or big body)."""
    try:
        return toon.getAvatarScale() or 1.0
    except Exception:
        return 1.0


def applyToonSize(toon, size):
    """Scales a toon's model and moves its nametag to match. Size 1 is normal."""
    geom = getToonGeom(toon)
    if geom is None:
        return False
    geom.setScale(getBodyScale(toon) * size)
    try:
        toon.resetHeight()
        toon.setHeight(toon.getHeight() * size)
    except Exception:
        pass
    return True


def applyFrozenLook(toon, frozen):
    geom = getToonGeom(toon)
    if geom is None:
        return False
    if frozen:
        geom.setColorScale(FROZEN_COLOR_SCALE, 1)
    else:
        geom.clearColorScale()
        # Put back a cheesy effect tint (transparent toon and so on) if the toon has one.
        try:
            if getattr(toon, 'defaultColorScale', None):
                geom.setColorScale(toon.defaultColorScale)
        except Exception:
            pass
    return True


# Sky and weather

class WorldLook:
    """The sky and weather override currently shown on this client."""

    def __init__(self):
        self.hood = None
        self.sky = 'normal'
        self.weather = 'clear'
        self.skyModel = None
        self.hiddenSky = None
        self.weatherEffect = None
        self.weatherRender = None
        self.tinted = False

    def destroy(self):
        self.set(None, 'normal', 'clear')

    def set(self, hood, sky, weather):
        if hood is self.hood and sky == self.sky and weather == self.weather:
            return
        if hood is not self.hood or sky != self.sky:
            self.__clearSky()
        if hood is not self.hood or weather != self.weather:
            self.__clearWeather()
        oldHood = self.hood
        self.hood, self.sky, self.weather = hood, sky, weather
        if hood is not None:
            if oldHood is not hood or self.skyModel is None:
                self.__showSky()
            if self.weatherEffect is None:
                self.__showWeather()
        self.__applyTint()

    def __showSky(self):
        modelPath, tint = SKY_LOOKS.get(self.sky, (None, None))
        if not modelPath:
            return
        try:
            model = loader.loadModel(modelPath)
        except Exception:
            notify.warning('Could not load sky %s.' % modelPath)
            return
        if model is None or model.isEmpty():
            return
        hoodSky = getattr(self.hood, 'sky', None)
        if hoodSky is not None and not hoodSky.isEmpty():
            hoodSky.hide()
            self.hiddenSky = hoodSky
        model.reparentTo(base.camera)
        model.setZ(0.0)
        model.setHpr(0.0, 0.0, 0.0)
        model.setFogOff()
        model.node().setEffect(CompassEffect.make(NodePath(), CompassEffect.PRot | CompassEffect.PZ))
        model.setBin('background', 100)
        model.setDepthWrite(0)
        self.skyModel = model

    def __clearSky(self):
        if self.skyModel is not None:
            self.skyModel.removeNode()
            self.skyModel = None
        if self.hiddenSky is not None:
            if not self.hiddenSky.isEmpty():
                self.hiddenSky.show()
            self.hiddenSky = None

    def __showWeather(self):
        if self.weather == 'snow':
            try:
                from toontown.battle import BattleParticles
                effect = BattleParticles.loadParticleFile('snowdisk.ptf')
            except Exception:
                effect = None
            if effect is None:
                notify.warning('Could not load the snow particles.')
                return
            effect.setPos(0, 0, 5)
        elif self.weather == 'rain':
            effect = makeRain()
            if effect is None:
                return
        else:
            return
        self.weatherRender = render.attachNewNode('adminWeather')
        self.weatherRender.setDepthWrite(0)
        self.weatherRender.setBin('fixed', 1)
        self.weatherRender.setLightOff()
        effect.start(base.camera, self.weatherRender)
        self.weatherEffect = effect

    def __clearWeather(self):
        if self.weatherEffect is not None:
            try:
                self.weatherEffect.cleanup()
            except Exception:
                pass
            self.weatherEffect = None
        if self.weatherRender is not None:
            self.weatherRender.removeNode()
            self.weatherRender = None

    def __applyTint(self):
        tint = Vec4(1, 1, 1, 1)
        changed = False
        if self.hood is not None:
            skyTint = SKY_LOOKS.get(self.sky, (None, None))[1]
            weatherTint = WEATHER_TINTS.get(self.weather)
            for t in (skyTint, weatherTint):
                if t is not None:
                    tint = Vec4(tint[0] * t[0], tint[1] * t[1], tint[2] * t[2], 1.0)
                    changed = True
        if changed:
            render.setColorScale(tint)
            self.tinted = True
        elif self.tinted:
            render.clearColorScale()
            self.tinted = False


def makeRain():
    """Rain made from line particles, so it needs no particle file."""
    try:
        from direct.particles.ParticleEffect import ParticleEffect
        from direct.particles.Particles import Particles
        from panda3d.physics import BaseParticleEmitter, BaseParticleRenderer
    except Exception:
        notify.warning('Particles are not available, so there is no rain.')
        return None
    p = Particles('adminRain')
    p.setFactory('PointParticleFactory')
    p.setRenderer('LineParticleRenderer')
    p.setEmitter('DiscEmitter')
    p.setPoolSize(2000)
    p.setBirthRate(0.02)
    p.setLitterSize(25)
    p.setLitterSpread(5)
    p.setSystemLifespan(0.0)
    p.setLocalVelocityFlag(1)
    p.setSystemGrowsOlderFlag(0)
    p.factory.setLifespanBase(1.1)
    p.factory.setLifespanSpread(0.2)
    p.factory.setMassBase(1.0)
    p.factory.setTerminalVelocityBase(400.0)
    p.renderer.setAlphaMode(BaseParticleRenderer.PRALPHAUSER)
    p.renderer.setUserAlpha(0.6)
    p.renderer.setHeadColor(Vec4(0.75, 0.8, 0.95, 0.7))
    p.renderer.setTailColor(Vec4(0.75, 0.8, 0.95, 0.05))
    p.renderer.setLineScaleFactor(0.03)
    p.emitter.setEmissionType(BaseParticleEmitter.ETEXPLICIT)
    p.emitter.setExplicitLaunchVector(Vec3(0.0, 0.0, -70.0))
    p.emitter.setAmplitude(1.0)
    p.emitter.setAmplitudeSpread(0.1)
    p.emitter.setRadius(70.0)
    effect = ParticleEffect('adminRain')
    effect.addParticles(p)
    effect.setPos(0, 0, 45)
    return effect


# One-off toon effects

_running = []


def _track(ival, cleanup, watch=()):
    """
    Plays an effect and runs cleanup when it ends. If any node in watch is
    removed first (the toon or Cog left, logged off or was deleted), the effect
    stops right away: its lerps and sounds would otherwise run on an empty
    NodePath and crash the client.
    """
    entry = [ival, cleanup, None]

    def done():
        _stop(entry, finished=True)

    seq = Sequence(ival, Func(done))
    entry[0] = seq
    _running.append(entry)
    watch = [node for node in watch if node is not None]
    if watch:
        def check(task):
            for node in watch:
                if node.isEmpty():
                    _stop(entry)
                    return task.done
            return task.cont

        entry[2] = taskMgr.add(check, 'funEffectWatch-%d' % id(entry), sort=-60)
    seq.start()


def _stop(entry, finished=False):
    if entry not in _running:
        return
    _running.remove(entry)
    ival, cleanup, watchTask = entry
    if watchTask is not None:
        taskMgr.remove(watchTask)
    if not finished:
        ival.pause()
    try:
        cleanup()
    except Exception:
        notify.warning('Effect cleanup failed.')


def stopAll():
    for entry in list(_running):
        _stop(entry)


def dropProp(toon, name, getSize=lambda: 1.0):
    """Drops a gag prop on a toon from above; the toon is squashed for a moment."""
    propName, scale = FunGlobals.DROP_PROPS.get(name, FunGlobals.DROP_PROPS['piano'])
    from toontown.battle.BattleProps import globalPropPool
    prop = globalPropPool.getProp(propName)
    prop.reparentTo(render)
    prop.setScale(prop.getScale() * scale)
    prop.node().setBounds(OmniBoundingVolume())
    prop.node().setFinal(1)
    ground = toon.getPos(render)
    prop.setPos(ground + Vec3(0, 0, DROP_HEIGHT))
    prop.setH(toon.getH(render))
    geom = getToonGeom(toon)
    parts = [LerpPosInterval(prop, DROP_TIME, ground, blendType='easeIn')]
    try:
        from toontown.battle.BattleSounds import globalBattleSoundCache
        sound = globalBattleSoundCache.getSound(DROP_SOUNDS.get(propName, 'AA_drop_piano.ogg'))
        if sound:
            parts.append(Sequence(Wait(DROP_TIME * 0.6), SoundInterval(sound, node=toon)))
    except Exception:
        pass
    squash = Sequence(Wait(DROP_TIME))
    if geom is not None:
        size = getBodyScale(toon) * getSize()
        squash.append(LerpScaleInterval(geom, 0.08, Vec3(size * 1.3, size * 1.3, size * 0.12)))
        squash.append(Wait(1.6))
        squash.append(LerpScaleInterval(geom, 0.3, Vec3(size, size, size), blendType='easeOut'))
    parts.append(squash)
    parts.append(Sequence(Wait(DROP_TIME + 1.2), LerpColorScaleInterval(prop, 0.8, Vec4(1, 1, 1, 0),
                                                                        startColorScale=Vec4(1, 1, 1, 1))))

    def cleanup():
        if geom is not None and not geom.isEmpty():
            geom.setScale(getBodyScale(toon) * getSize())
        _removeProp(prop)

    prop.setTransparency(1)
    _track(Parallel(*parts), cleanup, watch=[toon, geom])


def _removeProp(prop):
    if prop is None or prop.isEmpty():
        return
    from direct.actor.Actor import Actor
    if isinstance(prop, Actor):
        prop.cleanup()
    prop.removeNode()


def giantCharacter(toon, name):
    """A giant classic character appears next to the toon for a while, then shrinks away."""
    charName, scale = FunGlobals.GIANT_CHARACTERS.get(name, FunGlobals.GIANT_CHARACTERS['mickey'])
    from toontown.char import Char, CharDNA
    char = Char.Char()
    dna = CharDNA.CharDNA()
    dna.newChar(charName)
    char.setDNA(dna)
    char.reparentTo(render)
    pos = toon.getPos(render) + render.getRelativeVector(toon, Vec3(0, 14, 0))
    char.setPos(pos)
    char.headsUp(toon)
    char.setScale(0.01)
    try:
        char.loop('neutral')
    except Exception:
        pass

    def cleanup():
        if not char.isEmpty():
            char.stop()
            char.delete()
            char.removeNode()

    _track(Sequence(LerpScaleInterval(char, 1.0, scale, startScale=0.01, blendType='easeOut'),
                    Wait(FunGlobals.GIANT_CHARACTER_TIME),
                    LerpScaleInterval(char, 0.8, 0.01, blendType='easeIn')), cleanup, watch=[char])


def beanRain(toon, count=40, radius=18.0, time=4.0):
    """Jellybeans of every colour fall around the toon and bounce away."""
    center = toon.getPos(render)
    beans = []
    parts = []
    try:
        model = loader.loadModel('phase_4/models/props/jellybean4')
    except Exception:
        notify.warning('Could not load the jellybean model.')
        return
    for i in range(count):
        bean = model.copyTo(render)
        bean.setColorScale(random.random(), random.random(), random.random(), 1)
        bean.setScale(random.uniform(1.5, 2.5))
        x = center[0] + random.uniform(-radius, radius)
        y = center[1] + random.uniform(-radius, radius)
        start = Point3(x, y, center[2] + random.uniform(25, 40))
        end = Point3(x, y, center[2] + 0.3)
        bean.setPos(start)
        bean.hide()
        fall = random.uniform(0.7, 1.2)
        parts.append(Sequence(Wait(random.uniform(0, time)), Func(bean.show),
                              Parallel(LerpPosInterval(bean, fall, end, blendType='easeIn'),
                                       LerpHprInterval(bean, fall, Vec3(random.uniform(-720, 720), 360, 0))),
                              Wait(1.0), LerpScaleInterval(bean, 0.3, 0.01)))
        beans.append(bean)
    model.removeNode()

    def cleanup():
        for bean in beans:
            if not bean.isEmpty():
                bean.removeNode()

    _track(Parallel(*parts), cleanup)


def _stopFacilitySuit(suit):
    """Freezes a factory, mint, DA office or golf course Cog so it stops walking, chasing or starting battles."""
    from toontown.suit.DistributedFactorySuit import DistributedFactorySuit
    if not isinstance(suit, DistributedFactorySuit):
        return
    try:
        suit.disableBattleDetect()
    except Exception:
        pass
    for name in ('returnTask', 'checkStray', 'chaseTask'):
        taskMgr.remove(suit.taskName(name))
    for attr in ('walkTrack', 'chaseTrack'):
        track = getattr(suit, attr, None)
        if track is not None:
            try:
                track.pause()
            except Exception:
                pass


def cogDeath(suit):
    """
    A Cog's defeated animation (street, playground or facility), as in battle: it spins, sputters gears and
    blows up. The AI removes the Cog itself once this is done.
    """
    from direct.interval.IntervalGlobal import ActorInterval, ParticleInterval
    from toontown.battle import BattleParticles, MovieUtil
    try:
        suit.stopPathNow()
    except Exception:
        pass
    _stopFacilitySuit(suit)
    pos = suit.getPos(render)
    hpr = suit.getHpr(render)
    deathSuit = suit.getLoseActor()
    MovieUtil.insertDeathSuit(suit, deathSuit)
    deathSuit.setPos(render, pos)
    deathSuit.setHpr(render, hpr)
    parts = [ActorInterval(deathSuit, 'lose', duration=MovieUtil.SUIT_LOSE_DURATION)]
    try:
        spinningSound = loader.loadSfx('phase_3.5/audio/sfx/Cog_Death.ogg')
        deathSound = loader.loadSfx('phase_3.5/audio/sfx/ENC_cogfall_apart.ogg')
        parts.append(Sequence(Wait(0.8),
                              SoundInterval(spinningSound, duration=1.2, startTime=1.5, volume=0.2, node=deathSuit),
                              SoundInterval(spinningSound, duration=3.0, startTime=0.6, volume=0.8, node=deathSuit),
                              SoundInterval(deathSound, volume=0.32, node=deathSuit)))
    except Exception:
        notify.warning('Could not load the Cog death sounds.')
    try:
        BattleParticles.loadParticles()
        gearPoint = Point3(pos[0], pos[1], pos[2] + getattr(suit, 'height', 5.0) - 0.2)
        smallGears = BattleParticles.createParticleEffect(file='gearExplosionSmall')
        singleGear = BattleParticles.createParticleEffect('GearExplosion', numParticles=1)
        smallGearExplosion = BattleParticles.createParticleEffect('GearExplosion', numParticles=10)
        bigGearExplosion = BattleParticles.createParticleEffect('BigGearExplosion', numParticles=30)
        for effect in (smallGears, singleGear, smallGearExplosion, bigGearExplosion):
            effect.setPos(gearPoint)
            effect.setDepthWrite(False)
        parts.append(Sequence(Wait(2.1), ParticleInterval(smallGears, render, worldRelative=0, duration=4.3,
                                                          cleanup=True)))
        parts.append(Sequence(Wait(0.7), ParticleInterval(singleGear, render, worldRelative=0, duration=5.7,
                                                          cleanup=True)))
        parts.append(Sequence(Wait(5.2), ParticleInterval(smallGearExplosion, render, worldRelative=0,
                                                          duration=1.2, cleanup=True)))
        parts.append(Sequence(Wait(5.4), ParticleInterval(bigGearExplosion, render, worldRelative=0,
                                                          duration=1.0, cleanup=True)))
        parts.append(Sequence(Wait(5.4), MovieUtil.createKapowExplosionTrack(render, explosionPoint=gearPoint)))
    except Exception:
        notify.warning('Could not load the Cog death particles.')

    def cleanup():
        if deathSuit is not None and not deathSuit.isEmpty():
            deathSuit.detachNode()
        try:
            if not suit.isEmpty():
                suit.cleanupLoseActor()
        except Exception:
            pass

    _track(Parallel(*parts), cleanup, watch=[deathSuit])
