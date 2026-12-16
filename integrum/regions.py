"""Face regions on a head layout (eyes, nose, mouth, cheeks, chin, forehead, and the rest of the head), for judging a
mapping where it matters most: a small error around the eyes shows far more than one on the back of the skull, and
in the plain mean vertex error the face's features are a small share of the head's vertices.

Regions are vertex index sets of one layout, found on the group's average vanilla head (converted onto HPH+) from
three kinds of landmark: the eye centres and the front of the mouth, taken from the eye and mouth meshes in the
vanilla FaceGen heads (the vanilla step records them as "marks"), and the nose tip (the furthest-forward point on the
middle of the face). Every size is a multiple of half the distance between the eyes, so the regions follow the head.
Frame: x across the face, y forward, z up (the head-bone frame every FaceGen head shares).

For a predicted face against the real one, each region gets four numbers (region_errors):
  error     the mean distance between corresponding vertices;
  position  how far the region's centre is from where it should be;
  size      how much bigger or smaller the region is, as a share (its spread about its centre);
  shape     the mean distance left once the region is moved, turned and scaled onto the real one: its form alone.
            The shape of the eyes and lips is much of what makes one author's faces theirs.
"""
import numpy as np

from .i18n import noop

FACE = ("eyes", "nose", "mouth", "cheeks", "chin", "forehead")
REGIONS = FACE + ("rest",)
REGION_TEXT = {"eyes": noop("eyes"), "nose": noop("nose"), "mouth": noop("mouth"), "cheeks": noop("cheeks"),
               "chin": noop("chin"), "forehead": noop("forehead"), "rest": noop("rest of the head")}

FRONT_NORMAL = 0.2        # a vertex whose normal points at least this much forward is on the front of the head


def vertex_normals(V, T):
    V, T = np.asarray(V, dtype=float), np.asarray(T, dtype=np.int64)
    n = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    out = np.zeros_like(V)
    for k in range(3):
        np.add.at(out, T[:, k], n)
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)


def facegen_marks(shapes):
    """Landmarks from a FaceGen head's parts: [(name, vertices in the head's frame)] -> (3, 3) array of the right
    eye's centre (x < 0), the left eye's centre and the front of the mouth; a row is NaN when its part is missing."""
    marks = np.full((3, 3), np.nan)
    for name, pts in shapes:
        n, P = name.lower(), np.asarray(pts, dtype=float)
        if not len(P) or "brows" in n or "lash" in n:
            continue
        if "eye" in n:
            for row, side in ((0, P[:, 0] < 0), (1, P[:, 0] >= 0)):
                if side.any():
                    marks[row] = P[side].mean(axis=0)
        elif "mouth" in n:
            marks[2] = (P[:, 0].mean(), P[:, 1].max(), P[:, 2].mean())
    return marks


def face_regions(V, T, marks):
    """{region: vertex indices} on the layout of mesh (V, T), from landmarks `marks` (facegen_marks, averaged over
    the group). None when the eyes or mouth are missing. Every vertex is in exactly one region."""
    V = np.asarray(V, dtype=float)
    marks = np.asarray(marks, dtype=float)
    if np.isnan(marks).any():
        return None
    eye_r, eye_l, mouth = marks
    e = np.linalg.norm(eye_l - eye_r) / 2                       # half the distance between the eyes
    if not e > 0:
        return None
    nrm = vertex_normals(V, T)
    tip = (np.abs(V[:, 0] - mouth[0]) < 0.15 * e) & (V[:, 2] > mouth[2]) & (V[:, 2] < (eye_r[2] + eye_l[2]) / 2)
    if nrm[tip, 1].mean() < 0 if tip.any() else nrm[:, 1].sum() < 0:   # winding the other way round
        nrm = -nrm
    front = nrm[:, 1] > FRONT_NORMAL
    nose_tip = V[tip][V[tip, 1].argmax()] if tip.any() else (eye_r + eye_l + mouth) / 3
    x, z = V[:, 0] - mouth[0], V[:, 2]
    ax, eye_z = np.abs(x), (eye_r[2] + eye_l[2]) / 2
    left = np.full(len(V), True)
    out = {}

    def take(name, sel):
        sel &= left
        out[name] = np.where(sel)[0]
        left[sel] = False

    to_eye = np.minimum(((V[:, 0] - eye_r[0]) / (0.7 * e)) ** 2 + ((z - eye_r[2]) / (0.55 * e)) ** 2,
                        ((V[:, 0] - eye_l[0]) / (0.7 * e)) ** 2 + ((z - eye_l[2]) / (0.55 * e)) ** 2)
    take("eyes", front & (to_eye < 1))
    take("mouth", front & ((x / (1.2 * e)) ** 2 + ((z - mouth[2]) / (0.6 * e)) ** 2 < 1))
    take("nose", front & (ax < 0.75 * e) & (z > nose_tip[2] - 0.5 * e) & (z < eye_z))
    ahead = V[:, 1] > mouth[1] - 1.5 * e                       # the face, not the jaw's underside, ears or neck
    take("chin", front & ahead & (ax < 1.1 * e) & (z > mouth[2] - 1.9 * e) & (z < mouth[2] - 0.6 * e))
    take("forehead", front & (ax < 2.0 * e) & (z > eye_z + 0.55 * e) & (z < eye_z + 2.6 * e))
    take("cheeks", front & ahead & (ax > 0.6 * e) & (ax < 2.0 * e) & (z > mouth[2] - 0.3 * e)
         & (z < eye_z - 0.45 * e))
    take("rest", np.full(len(V), True))
    return out


MEASURES = ("error", "position", "size", "shape")


def region_errors(pred, true, regions):
    """{region: (error, position, size, shape)} of face `pred` against `true` (flat or (n, 3)) on `regions`."""
    from .geometry import rigid_align
    P = np.asarray(pred, dtype=float).reshape(-1, 3)
    Q = np.asarray(true, dtype=float).reshape(-1, 3)
    out = {}
    for name, idx in regions.items():
        if not len(idx):
            continue
        p, q = P[idx], Q[idx]
        cp, cq = p.mean(axis=0), q.mean(axis=0)
        sp = np.sqrt(((p - cp) ** 2).sum(axis=1).mean())
        sq = np.sqrt(((q - cq) ** 2).sum(axis=1).mean())
        fitted = rigid_align(cq + (p - cp) * (sq / sp), q) if sp > 0 else np.repeat(cq[None], len(q), axis=0)
        out[name] = (float(np.linalg.norm(p - q, axis=1).mean()), float(np.linalg.norm(cp - cq)),
                     float(abs(sp / sq - 1)) if sq > 0 else 0.0, float(np.linalg.norm(fitted - q, axis=1).mean()))
    return out


def face_error(errs):
    """One number for the face: the mean error over FACE's regions, each counting the same whatever its vertex
    count (the rest of the head doesn't count)."""
    vals = [errs[r][0] for r in FACE if r in errs]
    return float(np.mean(vals)) if vals else None


def regions_picture(V, T, regions, size=480):
    """A front view of the head with each region's vertices in its own colour (a PIL RGB image), to check them."""
    from PIL import ImageDraw

    from .render import render
    colours = {"eyes": (90, 160, 255), "nose": (255, 120, 60), "mouth": (230, 60, 90), "cheeks": (120, 210, 120),
               "chin": (210, 170, 60), "forehead": (190, 110, 230), "rest": None}
    V = np.asarray(V, dtype=float)
    img = render(V, T, "front", size).convert("RGB")
    c = (V.max(0) + V.min(0)) / 2
    half = max(np.ptp(V[:, 0]), np.ptp(V[:, 2])) / 2 * 1.05
    nrm = vertex_normals(V, T)
    draw = ImageDraw.Draw(img)
    for name, idx in regions.items():
        if colours.get(name) is None:
            continue
        for i in idx:
            if nrm[i, 1] <= 0:
                continue
            sx = ((V[i, 0] - c[0]) / half * 0.5 + 0.5) * (size - 1)
            sy = (0.5 - (V[i, 2] - c[2]) / half * 0.5) * (size - 1)
            draw.ellipse((sx - 1, sy - 1, sx + 1, sy + 1), fill=colours[name])
    return img
