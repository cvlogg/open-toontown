"""
Avatar details (the "Details" of a Toon or a Doodle that isn't in view) for
Astron.

The old OTP server answered CLIENT_GET_AVATAR_DETAILS/CLIENT_GET_PET_DETAILS
itself. Astron has no such messages (sending one gets the client
disconnected), so the client asks the AI through its own Toon instead
(DistributedToon.requestAvatarDetails) and the AI answers with the object's
required fields read from the database, packed the way the old server did.
"""
from direct.directnotify import DirectNotifyGlobal
from panda3d.core import Datagram
from panda3d.direct import DCPacker

notify = DirectNotifyGlobal.directNotify.newCategory('AvatarDetailsAI')

# Which classes a client may ask about, and the database classes that count
# as each one.
ALLOWED_CLASSES = {'DistributedPet': ('DistributedPet', 'DistributedPetAI', 'DistributedPetUD'),
                   'DistributedToon': ('DistributedToon', 'DistributedToonAI', 'DistributedToonUD')}

DETAILS_OK = 0
DETAILS_FAILED = 1


def packRequiredFields(dclass, fields):
    """
    Packs every required field of dclass, in the order
    DCClass.receiveUpdateAllRequired reads them. fields is a dict of field
    name -> argument tuple (as the database returns it); missing fields get
    their dc default.
    """
    dg = Datagram()
    for i in range(dclass.getNumInheritedFields()):
        field = dclass.getInheritedField(i)
        if field.asMolecularField() or not field.isRequired():
            continue
        value = fields.get(field.getName())
        if value is None:
            dg.appendData(field.getDefaultValue())
            continue
        packer = DCPacker()
        packer.beginPack(field)
        field.packArgs(packer, value)
        if not packer.endPack():
            raise ValueError('could not pack %s.%s from %r' % (dclass.getName(), field.getName(), value))
        dg.appendData(packer.getBytes())
    return dg.getMessage()


def getDetails(air, avId, dclassName, callback):
    """
    Looks up avId and calls callback(avId, code, blob).
    """
    if dclassName not in ALLOWED_CLASSES or not avId or not hasattr(air, 'dbInterface'):
        callback(avId, DETAILS_FAILED, b'')
        return

    def gotObject(dclass, fields):
        if dclass is None or fields is None or dclass.getName() not in ALLOWED_CLASSES[dclassName]:
            notify.info('No %s details for %s (found %s).' % (dclassName, avId, dclass.getName() if dclass else None))
            callback(avId, DETAILS_FAILED, b'')
            return
        try:
            blob = packRequiredFields(air.dclassesByName[dclassName], fields)
        except Exception as e:
            notify.warning('Could not pack %s details for %s: %s' % (dclassName, avId, e))
            callback(avId, DETAILS_FAILED, b'')
            return
        callback(avId, DETAILS_OK, blob)

    air.dbInterface.queryObject(air.dbId, avId, gotObject)
