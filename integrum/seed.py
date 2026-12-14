"""Seeds tied to an NPC record, so rebuilding gives every NPC the same face.

The seed depends on the plugin's file name (case ignored), the record's object ID (the FormID without its load-order
byte, so it survives load-order changes) and a salt that changes only when you want new faces for everyone.
"""
import hashlib

import numpy as np


# The salt keeps the tool's old name on purpose: a new one would give every NPC a different face.
def npc_seed(plugin, object_id, salt="face_synth/1"):
    key = f"{salt}|{plugin.lower()}|{object_id & 0xFFFFFF:06x}".encode("utf-8")
    return int.from_bytes(hashlib.blake2b(key, digest_size=8).digest(), "little")


def npc_rng(plugin, object_id, salt="face_synth/1"):
    return np.random.default_rng(npc_seed(plugin, object_id, salt))
