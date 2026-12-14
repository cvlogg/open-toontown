"""
Every clothing item and accessory in the game, for the estate wardrobe and
accessory trunk. The lists are built once and cached.
"""
from toontown.toon import ToonDNA

_tops = {}
_bottoms = {}
_accessories = None


def getAllTops(gender):
    if gender not in _tops:
        _tops[gender] = sorted(set(ToonDNA.getAllTops(gender)))
    return _tops[gender]


def getAllBottoms(gender):
    if gender not in _bottoms:
        _bottoms[gender] = sorted(set(ToonDNA.getAllBottoms(gender)))
    return _bottoms[gender]


def getAllAccessories():
    """Returns {ToonDNA.HAT: [(idx, tex, color), ...], ...}, 'none' first."""
    global _accessories
    if _accessories is None:
        _accessories = {}
        for which, styles in ((ToonDNA.HAT, ToonDNA.HatStyles),
                              (ToonDNA.GLASSES, ToonDNA.GlassesStyles),
                              (ToonDNA.BACKPACK, ToonDNA.BackpackStyles),
                              (ToonDNA.SHOES, ToonDNA.ShoesStyles)):
            items = sorted(set(tuple(style) for style in styles.values()))
            if (0, 0, 0) in items:
                items.remove((0, 0, 0))
            _accessories[which] = [(0, 0, 0)] + items
    return _accessories


def flatten(items, exclude=None):
    """Flattens a list of tuples into the uint8[] the closet GUIs expect,
    leaving out the item the toon is already wearing (the GUI adds that one
    itself as the first choice)."""
    out = []
    for item in items:
        if exclude is not None and tuple(item) == tuple(exclude):
            continue
        out.extend(item)
    return out
