"""
Shared settings for Cogs that walk around Toon playgrounds (see
PlaygroundSuitManagerAI and DistributedPlaygroundSuit).

Both the AI and the client read this file, so it imports nothing heavy.
"""

# Config (AI Configrc.prc). Admins can change these while the server runs with
# ~playgroundCogs, or the admin menu's Fun tab (Cogs > Playground Cogs).
CONFIG_WANT = 'want-playground-cogs'
CONFIG_COUNT = 'playground-cogs-per-playground'
DEFAULT_WANT = True
DEFAULT_COUNT = 4
MAX_PER_PLAYGROUND = 20

# What a Cog is doing, sent with every setPath update.
MODE_OFF = 0         # gone / not shown
MODE_FROM_SKY = 1    # flying down onto the "to" point
MODE_WALK = 2        # walking from the "from" point to the "to" point
MODE_BATTLE = 3      # standing still; a battle owns it
MODE_FLY_AWAY = 4    # flying up from where it stands
MODE_DANCE_FLY = 5   # victory dance, then flying up

# How long a Cog patrols before it flies off and another one comes in (seconds).
PATROL_TIME_MIN = 90.0
PATROL_TIME_MAX = 240.0
# Wait before a replacement Cog lands after one leaves (seconds).
RESPAWN_DELAY_MIN = 4.0
RESPAWN_DELAY_MAX = 15.0

# Path graph: extra spots (treasure spawn points) link to their nearest
# neighbors within this distance, so Cogs reach every corner Toons can.
LINK_NEIGHBORS = 3
LINK_MAX_DISTANCE = 75.0
# Long straight walks get split into steps this long, so a Cog that bumps
# into a Toon stops close to where every client shows it.
MAX_STEP = 30.0

# Battles: Cogs don't walk to points this close to a battle in progress, and
# Cogs this close to a new battle may join it, like Cogs on streets do.
BATTLE_AVOID_RADIUS = 30.0
BATTLE_JOIN_RADIUS = 40.0
