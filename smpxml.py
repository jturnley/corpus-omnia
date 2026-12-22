"""HP_Head.xml edits: register head shape names, stop the lips at the teeth, or hand the mouth to DeepFit."""
import re


def _read(path):
    raw = open(path, "rb").read()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    return text, bom, ("\r\n" if "\r\n" in text else "\n")


def patch(src, dst, shape_names, deepfit=False, template="FemaleHead"):
    """Write a copy of HP_Head.xml (or another head config, such as UBE_Head_SMP.xml) with a per-vertex-shape entry
    (cloned from `template`) for each shape name not already listed. With deepfit, the mouth bones DeepFit drives are made
    kinematic (see DEEPFIT_BONES). Every lip constraint also stops at the teeth (see guard_teeth).
    Returns (names added, bones handed to DeepFit, lip constraints stopped at the teeth)."""
    text, bom, nl = _read(src)
    m = re.search(rf'([ \t]*)<per-vertex-shape name="{re.escape(template)}">.*?</per-vertex-shape>', text, re.S)
    if not m:
        raise ValueError(f"{src}: no {template} per-vertex-shape to clone")
    have = set(re.findall(r'<per-vertex-shape name="([^"]+)"', text))
    added = [n for n in sorted(set(shape_names)) if n not in have]
    blocks = "".join(m.group(0).replace(f'name="{template}"', f'name="{n}"', 1) + nl + nl for n in added)
    end = text.rindex("</system>")
    text = text[:end] + blocks + text[end:]
    handed = []
    if deepfit:
        text, handed = hand_to_deepfit(text, nl)
    text, guarded = guard_teeth(text)
    with open(dst, "wb") as f:
        f.write((b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8"))
    return added, handed, guarded


# The teeth. Each lip bone's y axis points straight out of the mouth (checked on the FaceGen heads: the lip bones fan
# outward from the centre, y forward, z up), and each sits about 0.3 units in front of its "Pre" anchor. At rest the
# lips are only 0.05-0.3 units in front of the mouth mesh (teeth and gums), so any inward travel lets a lip swing
# behind the teeth when the head jerks: Predator allows 0.1. The mouth mesh
# can't be used as a collider instead: the inner lip already touches it at rest, so SMP would push the lips all the
# time. So the lips get a hard stop at their rest depth: linearLowerLimit y = 0. They still move outward, up, down and
# sideways; contact from outside can't push them past their rest position, which is what a closed mouth does anyway.
LIP_CONSTRAINT_NAMES = re.compile(r"(?:Upper|Bottom|Corner)?Lips\.Bones\.Constraint")


def guard_teeth(text):
    """Stop every lip constraint's inward travel at the rest position (y lower limit 0). Returns (text, number of
    constraint defaults changed). Idempotent."""
    count = 0

    def stop(m):
        nonlocal count
        block = m.group(0)
        def clamp(lim):
            nonlocal count
            y = float(lim.group(2))
            if y >= 0:
                return lim.group(0)
            count += 1
            return f'{lim.group(1)}0{lim.group(3)}'
        return re.sub(r'(<linearLowerLimit x="[^"]*" y=")([^"]*)(")', clamp, block, count=1)

    text = re.sub(r'<generic-constraint-default name="([^"]*)">.*?</generic-constraint-default>',
                  lambda m: stop(m) if LIP_CONSTRAINT_NAMES.fullmatch(m.group(1)) else m.group(0), text, flags=re.S)
    return text, count


# DeepFit (an SKSE plugin: github.com/nicklo8382-sys/DeepFit) moves these bones itself, every frame of an oral scene,
# out to the partner's shaft. Simulated by SMP as well, physics overwrites what it set and the lips don't follow
# (DeepFit leaves women's heads to their own physics for that reason unless "Women's heads too" is on). Made
# kinematic (mass 0), they follow DeepFit and still push the shapes they collide with. Nose Center stays physical:
# DeepFit drives a "Nose Base" bone that this head doesn't have.
DEEPFIT_TEMPLATE = "DeepFit.Bones.SMP.Head"
DEEPFIT_BONES = re.compile(r"(?:Upper|Bottom) Lip (?:Center|Left|Right)|Corner Lip (?:Left|Right)|Throat Center [123]|Cheeck Side [LR]")


def hand_to_deepfit(text, nl):
    """Make the mouth bones DeepFit drives kinematic: a mass-0 bone template, and those bones moved onto it.
    Returns (text, names of the bones handed over)."""
    if DEEPFIT_TEMPLATE in text:
        return text, []
    handed = []

    def swap(m):
        if DEEPFIT_BONES.fullmatch(m.group(2)):
            handed.append(m.group(2))
            return f'{m.group(1)}{m.group(2)}" template="{DEEPFIT_TEMPLATE}"'
        return m.group(0)

    text = re.sub(r'(<bone name=")([^"]+)" template="[^"]*"', swap, text)
    if not handed:
        raise ValueError("unexpected HP_Head.xml layout (no lip or throat bones)")
    template = nl.join([
        f'\t<bone-default name="{DEEPFIT_TEMPLATE}">\t\t<!-- kinematic: DeepFit moves these bones -->',
        '\t\t<mass>0</mass>',
        '\t</bone-default>']) + nl + nl
    i = text.find("\t<bone name=")
    text = text[:i] + template + text[i:]
    return text, handed


# ---------------------------------------------------------------- a hair's own SMP config, merged with HP_Head's
#
# HDT-SMP (FSMP) reads one "HDT Skinned Mesh Physics Object" string per FaceGen NIF: only the first counts (see
# DefaultBBP::scanBBP). A FaceGen head whose hair brings its own config (Vanilla Hair Remake SMP and the like) can't
# carry HP_Head.xml as well, so it gets one file with both: the hair's elements, then HP_Head.xml's. FSMP reads a config
# top to bottom with these rules (SkyrimSystemCreator in FSMP's hdtSkyrimSystem.cpp), which the merge keeps:
# - an unnamed <bone-default> (and each *-constraint-default) changes the running default, starting from the current
#   one; a bone or constraint with no template, or an unknown one, uses the running default, and so does every bone
#   FSMP creates without a <bone> element (a constraint's body, a shape's skin bone).
# - a named default is stored under its name; `extends` starts from that name, or from the running default.
# - the first <bone> with a name wins; later ones are skipped.
# - inside <constraint-group> only constraints and constraint defaults are read.
# - a bone made from a shape's skin (generateMeshBody) never reads its node's transform, unlike one made by <bone> or
#   as a constraint's body; a constraint built on it bakes its frame against the world origin. HP_Head.xml's head
#   shapes are skinned to NPC Head [Head], which hair configs declare and hang every strand on: with HP_Head.xml
#   first, the shape makes that bone, the hair's <bone> is skipped, and every strand is pinned to one far point.
# So the hair comes first, exactly as on its own; its named defaults are renamed under a prefix, and a template or
# `extends` that names none of the hair's own defaults is emptied, so it means the running default as it does on its
# own. Then each running default is set back to FSMP's built-in one (captured by name at the very top) before
# HP_Head.xml's elements, which so read as they do on their own. Neither part reads the other's settings. A bone both
# use is the hair's: HP_Head.xml declares none of the hair's (refused), so it only meets them as skin or constraint
# bodies. What the merge can't keep is refused (see namespace_hair).

MERGE_KINDS = ("bone", "generic-constraint", "stiffspring-constraint", "conetwist-constraint")
CONSTRAINT_ELEMENTS = {k for k in MERGE_KINDS if k != "bone"} | {k + "-default" for k in MERGE_KINDS if k != "bone"}
TOP_ELEMENTS = CONSTRAINT_ELEMENTS | {"bone", "bone-default", "constraint-group", "per-vertex-shape",
                                      "per-triangle-shape"}
SHAPES = ("per-vertex-shape", "per-triangle-shape")
PRISTINE = "HPH.Builtin.Default"
_TAG = re.compile(r"<(/?)([A-Za-z][\w.-]*)((?:\s+[\w:.-]+\s*=\s*(?:\"[^\"]*\"|'[^']*'))*)\s*(/?)>")
_ATTR = re.compile(r"([\w:.-]+)\s*=\s*(\"[^\"]*\"|'[^']*')")


def _system_body(text, src):
    m = re.search(r"<system\b[^>]*>", text)
    end = text.rfind("</system>")
    if not m or end < m.end():
        raise ValueError(f"{src}: no <system> element")
    return m, end


def _attrs(s):
    return {k: v[1:-1] for k, v in _ATTR.findall(s)}


def _set_attrs(attrs):
    """Attribute values are written back as they were read (still escaped); new ones are plain names."""
    return "".join(f' {k}="{v}"' for k, v in attrs.items())


def namespace_hair(text, prefix, src="hair config"):
    """The hair config's elements (the inside of its <system>, comments dropped), with its named defaults renamed
    under `prefix` (letters, digits and dots only) and references to anything else emptied, so they read the same
    inside the merged file (see _merged_text) as on their own.
    Returns (body, names of the per-vertex/per-triangle shapes, names of the bones).
    Raises ValueError for anything the merge can't carry over faithfully: an element FSMP reads that isn't handled
    here (<shape>, patterns), an element where FSMP skips it, or a shape shared as `private` (FSMP keeps a private
    shape from colliding with other systems, which HP_Head.xml's shapes would no longer be)."""
    if not re.fullmatch(r"[A-Za-z0-9.]+", prefix):
        raise ValueError(f"prefix {prefix!r} must be letters, digits and dots")
    m, end = _system_body(text, src)
    body = re.sub(r"<!--.*?-->", "", text[m.end():end], flags=re.S)
    if "<![CDATA[" in body or "${" in body or re.search(r"<\?", body):
        raise ValueError(f"{src}: has CDATA, a processing instruction or a pattern parameter")
    named = {k: set() for k in MERGE_KINDS}            # the hair's own named defaults, by kind
    shapes, bones, stack = [], [], []
    out, pos = [], 0

    def ref(kind, name):
        return f"{prefix}{name}" if name and name in named[kind] else ""

    for t in _TAG.finditer(body):
        closing, name, attr_s, selfclose = t.group(1), t.group(2), t.group(3), t.group(4)
        if closing:
            if not stack or stack.pop() != name:
                raise ValueError(f"{src}: unbalanced tags at </{name}>")
            continue
        parent = stack[-1] if stack else None
        if not selfclose:
            stack.append(name)
        if name in ("pattern", "pattern-default", "repeat"):
            raise ValueError(f"{src}: <{name}> isn't something the merge can carry over")
        if parent in SHAPES and name == "shared":
            close = body.find("</shared>", t.end())
            if body[t.end():close].strip().lower() == "private":
                raise ValueError(f"{src}: a shape shared as private would start colliding with HP_Head SMP's shapes")
        if parent is None:
            if name not in TOP_ELEMENTS:
                raise ValueError(f"{src}: <{name}> isn't something the merge can carry over")
        elif parent == "constraint-group":
            if name not in CONSTRAINT_ELEMENTS:
                raise ValueError(f"{src}: <{name}> inside <constraint-group>, where HDT-SMP skips it")
        else:
            continue                                   # a setting inside an element (<mass>, <tag>, ...)
        attrs = _attrs(attr_s)
        if name.endswith("-default"):
            kind = name[:-len("-default")]
            own = attrs.get("name", "")
            if "extends" in attrs:
                attrs["extends"] = ref(kind, attrs["extends"])
            if own:
                named[kind].add(own)
                attrs["name"] = f"{prefix}{own}"
        elif name in MERGE_KINDS:
            if "template" in attrs:
                attrs["template"] = ref(name, attrs["template"])
            if name == "bone":
                bones.append(attrs.get("name", ""))
        elif name in SHAPES:
            shapes.append(attrs.get("name", ""))
        else:
            continue                                   # constraint-group: nothing to rename
        tag = f"<{name}{_set_attrs(attrs)}{' /' if selfclose else ''}>"
        out.append(body[pos:t.start()] + tag)
        pos = t.end()
    out.append(body[pos:])
    if stack:
        raise ValueError(f"{src}: unbalanced tags")
    return "".join(out), shapes, bones


def _merged_text(head_text, hair, prefix, hair_src, nl="\n"):
    """HP_Head.xml's text with the hair config's elements put before its own (see namespace_hair and the notes above
    MERGE_KINDS for why first), and the hair's shape and bone names. Raises ValueError when the two can't share one
    file (a shape or bone both configure: FSMP would keep only the hair's, and HP_Head.xml's would be lost)."""
    if isinstance(hair, bytes):
        hair = hair.decode("utf-8-sig")
    body, shapes, bones = namespace_hair(hair, prefix, hair_src)
    plain = re.sub(r"<!--.*?-->", "", head_text, flags=re.S)
    for what, names, mine in (("configures", r'<per-(?:vertex|triangle)-shape name="([^"]+)"', shapes),
                              ("simulates", r'<bone name="([^"]+)"', bones)):
        both = sorted(set(re.findall(names, plain)) & set(mine))
        if both:
            raise ValueError(f"{hair_src} {what} {both[0]}, which HP_Head.xml {what} too")
    m, end = _system_body(head_text, "HP_Head.xml")
    pristine = "".join(f'\t<{k}-default name="{PRISTINE}"></{k}-default>{nl}' for k in MERGE_KINDS)
    reset = "".join(f'\t<{k}-default extends="{PRISTINE}"></{k}-default>{nl}' for k in MERGE_KINDS)
    label = re.sub(r"-+", "-", hair_src).strip("-")    # "--" can't be inside a comment
    text = (head_text[:m.end()] + nl + pristine
            + f"\t<!-- {label}, merged by Corpus Renovatum -->{nl}" + body.strip("\r\n") + nl
            + f"\t<!-- HP_Head.xml -->{nl}" + reset + head_text[m.end():end].lstrip("\r\n")
            + head_text[end:])
    return text, shapes, bones


def check_hair(head_xml, hair, prefix, hair_src="hair config"):
    """Whether a hair config can share one file with HP_Head.xml (`head_xml`, a path): raises ValueError if not.
    Returns the names of the shapes it configures, which mustn't include the head it's merged for."""
    return _merged_text(_read(head_xml)[0], hair, prefix, hair_src)[1]


def merge_hair(head_xml, hair, dst, prefix, hair_src="hair config"):
    """Write `dst`: HP_Head.xml (`head_xml`, the copy this run wrote) with the hair config's elements after it (see
    namespace_hair and _merged_text). Returns the hair's bone names."""
    text, bom, nl = _read(head_xml)
    text, _, bones = _merged_text(text, hair, prefix, hair_src, nl)
    with open(dst, "wb") as f:
        f.write((b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8"))
    return bones
