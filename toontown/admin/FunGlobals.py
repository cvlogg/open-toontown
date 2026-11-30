"""
Shared names and limits for the admin menu's Fun tab and the fun magic words.
"""

# Toon size presets for ~toonSize; any number between the limits also works.
SIZE_PRESETS = {'giant': 3.0, 'big': 1.8, 'normal': 1.0, 'small': 0.6, 'tiny': 0.35}
MIN_TOON_SIZE = 0.1
MAX_TOON_SIZE = 6.0

# Movement multipliers for ~gravity and ~speed.
GRAVITY_PRESETS = {'moon': 0.15, 'low': 0.35, 'normal': 1.0, 'heavy': 2.5}
MIN_GRAVITY = 0.05
MAX_GRAVITY = 5.0
SPEED_PRESETS = {'normal': 1.0, 'fast': 2.0, 'super': 4.0, 'slow': 0.5}
MIN_SPEED = 0.2
MAX_SPEED = 8.0

# How long ~freeze lasts when no time is given, and the longest it may last.
DEFAULT_FREEZE_TIME = 30
MAX_FREEZE_TIME = 600

# ~species names to ToonDNA species letters.
SPECIES = {'dog': 'd', 'cat': 'c', 'horse': 'h', 'mouse': 'm', 'rabbit': 'r', 'duck': 'f',
           'monkey': 'p', 'bear': 'b', 'pig': 's'}

# ~cheesy names to OTPGlobals cheesy effect constants (looked up by name so this file imports nothing).
CHEESY_EFFECTS = {'normal': 'CENormal', 'bighead': 'CEBigHead', 'smallhead': 'CESmallHead', 'biglegs': 'CEBigLegs',
                  'smalllegs': 'CESmallLegs', 'flat': 'CEFlatPortrait', 'profile': 'CEFlatProfile',
                  'transparent': 'CETransparent', 'nocolor': 'CENoColor', 'invisible': 'CEInvisible',
                  'pumpkin': 'CEPumpkin', 'white': 'CEBigWhite', 'snowman': 'CESnowMan', 'green': 'CEGreenToon'}

# World effects, set per playground (and the streets of that playground).
SKY_MODES = ['normal', 'day', 'dusk', 'night', 'spooky']
WEATHER_MODES = ['clear', 'rain', 'snow']

# ~holiday names to ToontownGlobals holiday constants.
HOLIDAYS = {'winter': ('WINTER_DECORATIONS', 'WINTER_CAROLING'),
            'wackywinter': ('WACKY_WINTER_DECORATIONS', 'WACKY_WINTER_CAROLING'),
            'halloween': ('HALLOWEEN_PROPS', 'HALLOWEEN_COSTUMES'),
            'spooky': ('SPOOKY_PROPS', 'SPOOKY_COSTUMES'),
            'aprilfools': ('APRIL_FOOLS_COSTUMES',),
            'valentines': ('VALENTINES_DAY',)}

# Jellybeans each toon in the zone gets from ~beanRain unless another amount is given.
DEFAULT_BEAN_RAIN_AMOUNT = 10
MAX_BEAN_GIFT = 10000

# Props ~dropProp can drop on a toon: name -> (BattleProps prop name, scale).
DROP_PROPS = {'piano': ('piano', 1.0), 'safe': ('safe', 1.0), 'anvil': ('anvil', 1.0),
              'weight': ('weight', 1.0), 'sandbag': ('sandbag', 1.0), 'flowerpot': ('flowerpot', 1.0)}
# Characters ~dropProp can make appear next to a toon, as giants: name -> (CharDNA name, scale).
GIANT_CHARACTERS = {'mickey': ('mk', 4.0), 'minnie': ('mn', 4.0), 'goofy': ('g', 3.5), 'donald': ('d', 4.0),
                    'pluto': ('p', 4.0), 'daisy': ('dd', 4.0)}
GIANT_CHARACTER_TIME = 20.0

# Cog department names for ~cogSuit and ~cogBuilding, in SuitDNA.suitDepts order.
COG_DEPTS = {'bossbot': 'c', 'lawbot': 'l', 'cashbot': 'm', 'sellbot': 's'}

# Toon effects played on every client that can see the toon (DistributedAdminFunMgr.playToonEffect).
EFFECT_DROP = 'drop'
EFFECT_GIANT = 'giant'
EFFECT_BEAN_RAIN = 'beanRain'
# Played on a street Cog (the avId is the Cog's doId): its defeated animation, gears and explosion.
EFFECT_COG_DEATH = 'cogDeath'
# How long the AI keeps a destroyed Cog around so every client can finish its defeated animation.
COG_DEATH_TIME = 7.5
# How far away a Cog may be for the Fun tab's "nearby" option, in feet.
NEARBY_COG_DISTANCE = 120.0

# Keys in a toon's state (DistributedAdminFunMgr.setToonStates).
STATE_SIZE = 'size'
STATE_GRAVITY = 'gravity'
STATE_SPEED = 'speed'
STATE_FROZEN_UNTIL = 'frozenUntil'


def parsePreset(text, presets, low, high):
    """Returns a number from a preset name or a number string, clamped to [low, high], or None."""
    text = text.strip().lower()
    if text in presets:
        return presets[text]
    try:
        value = float(text)
    except ValueError:
        return None
    if value != value:  # NaN
        return None
    return max(low, min(high, value))
