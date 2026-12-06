"""
Shared settings for the wandering NPC Toons that walk around playgrounds and
streets so the game doesn't feel empty.

The AI decides where each Toon walks and when it emotes or chats; clients only
play it back. Both sides read this file, so it imports nothing heavy.
"""

# Config defaults (override in the AI's Configrc.prc).
CONFIG_WANT = 'want-wander-toons'
CONFIG_PLAYGROUND_COUNT = 'wander-toons-per-playground'
CONFIG_STREET_COUNT = 'wander-toons-per-street'
DEFAULT_WANT = True
DEFAULT_PLAYGROUND_COUNT = 8
DEFAULT_STREET_COUNT = 6
MAX_PER_AREA = 40

# Feet per second, matching the walk and run animations.
WALK_SPEED = 6.0
RUN_SPEED = 16.0
RUN_CHANCE = 0.15

# How long a Toon stands around between walks, in seconds.
IDLE_MIN = 3.0
IDLE_MAX = 14.0
# How many path points a Toon walks through before stopping again.
HOPS_MIN = 1
HOPS_MAX = 5
# Chance, each time a Toon stops, that it emotes or says something.
EMOTE_CHANCE = 0.3
CHAT_CHANCE = 0.25

# Playground paths: each spawn point links to its nearest neighbors only, so
# Toons take short hops instead of walking straight across the whole map.
PLAYGROUND_NEIGHBORS = 4
PLAYGROUND_MAX_HOP = 90.0

# Emote index -> animation. The client swaps bow for curtsy on girls.
EMOTES = ['wave', 'applause', 'victory', 'bow', 'shrug', 'think', 'confused', 'jump']
EMOTE_MAX_TIME = 4.0

# SpeedChat phrase ids (OTPLocalizer.SpeedChatStaticText) the Toons say.
CHAT_PHRASES = [
    100, 101, 102, 103, 104, 105, 106, 107, 108,
    203, 204, 205,
    301, 302, 303, 304, 305, 306, 308, 309, 310, 311, 313, 315,
    505, 506, 508, 509, 510, 513,
    601, 602, 705,
    1000, 1003, 1009, 1100, 1102, 1103,
]

# Phrases a Toon says to you when you bump into it while it's standing still
# (only you see these).
GREET_PHRASES = [100, 101, 102, 104, 107, 108, 510, 600, 701]
GREET_COOLDOWN = 20.0

# Laff and gags. Each Toon gets a random "progress" from new to maxed; laff,
# gag tracks, gag levels and pouch size all follow it.
MIN_LAFF = 15
MAX_LAFF = 137
MIN_TRACKS = 2
MAX_TRACKS = 6
MIN_CARRY = 20
MAX_CARRY = 80
FULL_LAFF_CHANCE = 0.5

# Sad Toons (0 laff, like after losing a Cog battle) shuffle around with the
# sad walk, don't run or emote, and say gloomy things. They stay sad for a
# while, then heal back up a little at a time.
SAD_WALK_SPEED = 4.0
SAD_MIN_TIME = 60.0
SAD_MAX_TIME = 120.0
HEAL_INTERVAL = 8.0
HEAL_AMOUNT = 1
SAD_PHRASES = [400, 401, 402, 403, 404, 407, 409, 410]
SAD_CHAT_CHANCE = 0.35
CHEER_PHRASES = [301, 302, 304, 309, 310, 315, 500]
