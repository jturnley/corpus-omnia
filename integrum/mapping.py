"""A conditional face model: an overhaul-style face predicted from what is known about an NPC, plus a residual model
for everything the overhaul authors chose freely.

Learned from pairs (work/pairs): the same NPC's vanilla head and an overhaul's head, both on HPH+ in the head-bone
frame every FaceGen head shares. The overhaul face is described by its coordinates in a PCA of overhaul faces. A
ridge regression predicts them from any of:
  - the vanilla face (its coordinates in a PCA of vanilla faces), when use_vanilla;
  - numeric record fields, for example weight (NPC_ NAM7, which reshapes the neck and jaw);
  - categories, each level with its own intercept, for example the overhaul mod, so each mod's style stays available.
What the regression can't predict is kept as a residual model (a PCA of the training residuals), so a new face gets
that part drawn at random, seeded per NPC.

A delta mapping (delta=True) predicts the change an overhaul makes to the vanilla face instead of the overhaul
face itself, and adds it to the NPC's own face. It needs few pairs, keeps each NPC's identity and race, and is the
one to use when the corpus is a small set of hand-made faces (Bijin: 46 women over eight races, pooled).

Finding (2026-12-07, Modpocalypse): apart from weight, the vanilla face hardly predicts the overhaul face; the
authors made new faces rather than refining Bethesda's. cross_validate compares the inputs.

That finding is why the mapping step no longer fits those: a fit judged only by how close it comes to the authors'
own faces shrinks every face toward the average, and on a real corpus every group ended up with the average face plus
random detail, the NPC's own sculpt thrown away. A restyle mapping (restyle=True, FaceMapping.restyle, what the
mapping step makes) keeps each NPC's own face instead and redraws it in the corpus's style:

    new = mu_race + d_race (+ d_mod) + s * [ P^T S z + r ],   z = P (v - mu_race),   r = (v - mu_race) - P^T z

mu_race is the mean of every vanilla face of the NPC's race and sex (the vanilla step's), d the average change the
overhauls make (as delta), P a basis of the ways vanilla and corpus faces vary (PCA of both, RS_K directions), S the
shape part of the Gaussian optimal-transport map from the vanilla faces' spread to the corpus's in that basis, taken
only partly (RS_ANISO; the full map matches the corpus's spread exactly but loses who the NPC is), and s one scale
for the whole deviation, so faces vary about as much as the corpus's. Only the deviation's smooth part (RS_SMOOTH
passes of averaging each vertex with its neighbours over the head's triangles) is scaled and reshaped; its fine
surface detail is kept as it is, since scaling it crumples the skin (on Nord men, two thirds of the faces came out
rougher than any corpus face). The reshaping S reads each basis direction only up to RS_CLIP times the vanilla
faces' spread along it: a head from a mod can lie far out along a direction Bethesda's faces barely vary in, where
the map's stretch is large and was never learned from any face, and unclipped it blew such heads up (one 194
spreads out before the span reading below; that reading now keeps such heads in range, and the clip is a safety).

Before any of that, an NPC's face is read through the span of the vanilla faces (their directions of variation up to
RS_SPAN of it): Bethesda's FaceGen heads are a linear morph model, so every vanilla
head lies in that span (a held-out one within 0.003 units), but a mod's FaceGen head built on another base mesh can
lie far off it (one 0.111 units, more than half its whole deviation), and the vanilla-to-corpus change, learned on
Bethesda heads, folds such a head's surface where it was added. The NPC keeps all of its sculpt that Bethesda's
system can express; the rest is left out. One scale changes no NPC's likeness to any other;
S moves the deviations toward the directions the corpus authors vary faces in. On a test corpus (2026-12-18) this
kept every NPC as recognisable as delta does (correlation of the distances between NPCs' faces 0.96 or more) with a
third to two thirds of delta's distance from the corpus's style, at 0.05-0.09 units more error against the authors'
own versions of the paired NPCs.
"""
import json
from dataclasses import dataclass, field

from pathlib import Path

import numpy as np

FORMAT = 4                      # 4 added restyle; 3 added delta; 2 and 3 still load
# The RS_ constants below the fit's own (RS_K to RS_SHRINK, RS_SMOOTH, RS_SPAN) are saved into each mapping; RS_CLIP and
# _restyle are read at prediction time: raise fingerprint.GENERATE_VERSION when either changes, or generate keeps old
# faces.
RS_K = 50                       # restyle: directions of the basis the faces are reshaped in
RS_LAM = 10.0                   # restyle: the corpus's spread is shrunk toward the vanilla faces' by this many faces
RS_ANISO = 0.40                 # restyle: how much of the transport map's shape is taken (0 none, 1 all)
RS_QUANTILE = 0.25              # restyle: the vertex whose spread is matched to the corpus's, by quantile
RS_SHRINK = 10.0                # restyle: a race's or mod's own average change counts as this many pairs less
RS_SMOOTH = 10                  # restyle: smoothing passes that part the sculpt from the fine surface detail
RS_CLIP = 5.0                   # restyle: the reshaping reads each direction only this many vanilla spreads out
RS_SPAN = 0.9999                # restyle: share of the vanilla faces' variation the span NPCs are read through keeps
RS_SPAN_MAX = 200               # restyle: and at most this many directions of it



def _svd_rows(Xc):
    """Singular values and right singular vectors of Xc (n, d). LAPACK's fast SVD (gesdd) now and then fails to
    converge, depending on the matrix and on how many threads OpenBLAS uses; then the same comes from the
    eigen-decomposition of the n x n Gram matrix, which always converges (n is a few hundred heads, d is thousands
    of coordinates)."""
    try:
        _, s, vt = np.linalg.svd(Xc, full_matrices=False)
        return s, vt
    except np.linalg.LinAlgError:
        w, U = np.linalg.eigh(Xc @ Xc.T)
        order = np.argsort(w)[::-1]
        w, U = np.clip(w[order], 0, None), U[:, order]
        s = np.sqrt(w)
        keep = s > s[0] * 1e-7 if len(s) and s[0] > 0 else np.zeros(len(s), dtype=bool)
        vt = np.zeros((len(s), Xc.shape[1]))
        vt[keep] = (U[:, keep].T @ Xc) / s[keep, None]
        signs = np.sign(vt[np.arange(len(vt)), np.abs(vt).argmax(axis=1)])      # sign convention: largest entry +
        vt *= np.where(signs == 0, 1, signs)[:, None]
        return s, vt


def _gram_rows(Xc):
    """_svd_rows through the n x n Gram matrix, for n rows much fewer than d columns: the same singular values and
    vectors (up to each vector's sign, which a restyle mapping doesn't depend on), several times faster."""
    w, U = np.linalg.eigh(Xc @ Xc.T)
    order = np.argsort(w)[::-1]
    w, U = np.clip(w[order], 0, None), U[:, order]
    s = np.sqrt(w)
    keep = s > s[0] * 1e-7 if len(s) and s[0] > 0 else np.zeros(len(s), dtype=bool)
    return s[keep], (U[:, keep].T @ Xc) / s[keep, None]


def _weights(w, n):
    """Row weights scaled to average 1 (so a weighted fit of n rows is still on the scale of n), or None."""
    if w is None:
        return None
    w = np.asarray(w, dtype=np.float64).reshape(-1)
    if len(w) != n or (w < 0).any() or w.sum() <= 0:
        raise ValueError("row weights must be one non-negative number per row, not all zero")
    return w * (n / w.sum())


def _wmean(X, w):
    return X.mean(axis=0) if w is None else (w[:, None] * X).sum(axis=0) / w.sum()


def _pca(X, keep_variance, max_k=None, w=None):
    """Mean, components and standard deviations of X's rows; with row weights `w` (average 1), a row of weight 0.5
    counts as half a face."""
    mean = _wmean(X, w)
    Xc = X - mean if w is None else (X - mean) * np.sqrt(w)[:, None]
    s, vt = _svd_rows(Xc)
    var = s ** 2 / max(len(X) - 1, 1)
    total = var.sum() or 1.0
    k = int(np.searchsorted(np.cumsum(var) / total, keep_variance) + 1)
    k = max(1, min(k, int((var > total * 1e-10).sum()), len(X) - 1, max_k or k))
    return mean, vt[:k], np.sqrt(var[:k])


def _kept(a):
    """An array as saved: None as an empty one (a restyle mapping has no regression)."""
    return np.zeros(0) if a is None else a


def _none(a):
    return None if a.size == 0 else a


def _sym_pow(C, p, eps=1e-9):
    """A symmetric matrix to the power p, its eigenvalues kept above eps times the largest."""
    w, U = np.linalg.eigh((C + C.T) / 2)
    w = np.clip(w, eps * max(float(w.max()), 1e-12), None)
    return (U * w ** p) @ U.T


def _onehot(values, levels):
    values = np.atleast_1d(values).astype(str)
    return (values[:, None] == np.asarray(levels, dtype=str)[None, :]).astype(np.float64)


@dataclass
class FaceMapping:
    group: str
    o_mean: np.ndarray
    o_comp: np.ndarray
    o_sd: np.ndarray
    W: np.ndarray = None               # (inputs, k_o)
    x_mean: np.ndarray = None
    y_mean: np.ndarray = None
    use_vanilla: bool = False
    v_mean: np.ndarray = None
    v_comp: np.ndarray = None
    v_sd: np.ndarray = None
    numeric: dict = field(default_factory=dict)       # name -> (mean, sd) used to standardise it
    levels: dict = field(default_factory=dict)        # category name -> levels, in column order
    r_comp: np.ndarray = None
    r_sd: np.ndarray = None
    alpha: float = 1.0
    delta: bool = False                               # predicts (overhaul - vanilla), added to the NPC's own face
    same_as: dict = None                              # {category: {untrained level: trained level it uses}}
    restyle: bool = False                             # keeps the NPC's own face, redrawn in the corpus's style
    rs_P: np.ndarray = None                           # (k, d) basis
    rs_M: np.ndarray = None                           # (k, k) s * (S - I)
    rs_scale: float = 1.0                             # s
    rs_races: list = None                             # race levels of rs_mu and rs_d, "" for a group's own
    rs_mu: np.ndarray = None                          # (races, d) each race's mean vanilla face
    rs_d: np.ndarray = None                           # (races, d) each race's average change
    rs_mods: list = None                              # mod levels of rs_mod
    rs_mod: np.ndarray = None                         # (mods, d) each mod's change beyond the average one
    rs_tris: np.ndarray = None                        # (t, 3) the head's triangles, for the sculpt/detail parting
    rs_smooth: int = 0                                # smoothing passes of that parting (0: none)
    rs_sd: np.ndarray = None                          # (k,) the vanilla faces' spread along each basis direction
    rs_B: np.ndarray = None                           # (kb, d) the vanilla faces' span, NPCs are read through it
    rs_bsd: np.ndarray = None                         # (kb,) their spread along each of its directions

    @property
    def own_face(self):
        """Whether a prediction reads the NPC's own face."""
        return bool(self.use_vanilla or self.delta or self.restyle)

    @property
    def keeps_own(self):
        """Whether the NPC's own face carries through (its likeness, and a vampire's own gauntness)."""
        return bool(self.delta or self.restyle)

    @classmethod
    def restyled(cls, group, V, O, V_all, *, races=None, all_races=None, mods=None, weights=None, tris=None,
                 k=RS_K, lam=RS_LAM, aniso=RS_ANISO, q=RS_QUANTILE, shrink=RS_SHRINK, smooth=RS_SMOOTH):
        """A restyle mapping (see the module's notes). V, O (n, d): the pairs' vanilla and overhaul faces; V_all
        (m, d): every vanilla face of the group's races, the pairs' included; races (n,) and all_races (m,): their
        races, for a mapping over several (None: one); mods (n,): the overhaul each pair is from; weights (n,): how
        much each pair counts; tris (t, 3): the head's triangles, which part a deviation's smooth sculpt from its
        fine detail (None: no parting). A race with vanilla faces but no pairs takes the pairs' average change."""
        V, O, V_all = (np.asarray(x, dtype=np.float64) for x in (V, O, V_all))
        n = len(V)
        w = np.ones(n) if weights is None else _weights(weights, n)
        races = np.asarray([""] * n if races is None else races).astype(str)
        all_races = np.asarray([""] * len(V_all) if all_races is None else all_races).astype(str)
        levels = sorted(set(all_races) | set(races))
        mu, dd = {}, {}
        d_all = _wmean(O - V, w)
        for r in levels:
            mine = all_races == r
            mu[r] = V_all[mine].mean(axis=0) if mine.any() else _wmean(V[races == r], w[races == r])
            pr = races == r
            nr = float(w[pr].sum())
            dd[r] = (nr * _wmean(O[pr] - V[pr], w[pr]) + shrink * d_all) / (nr + shrink) if nr else d_all
        Xa = V_all - np.array([mu[r] for r in all_races])                     # each face from its own race's mean
        o_mu = {r: _wmean(O[races == r], w[races == r]) for r in set(races)}
        Oc = O - np.array([o_mu[r] for r in races])
        rows = np.vstack([Xa, Oc * np.sqrt(w)[:, None] * np.sqrt(len(Xa) / max(n, 1))])
        sv, vt = _gram_rows(rows)
        k = int(max(1, min(k, (sv > sv[0] * 1e-6).sum() if len(sv) and sv[0] > 0 else 1)))
        P = vt[:k]
        Za = Xa @ P.T
        Cs = np.cov(Za.T, ddof=1).reshape(k, k) if len(Za) > 1 else np.eye(k)
        ev, U = np.linalg.eigh((Cs + Cs.T) / 2)               # only directions the vanilla faces vary in: one they
        keep = ev > max(float(ev.max()), 1e-12) * 1e-6          # don't carries no NPC's identity, and its tiny spread
        P = U[:, keep].T @ P                                    # would blow the map up
        k = len(P)
        Za = Xa @ P.T
        Zo = Oc @ P.T
        Cs = np.cov(Za.T, ddof=1).reshape(k, k) if len(Za) > 1 else np.eye(k)
        Co = (Zo * w[:, None]).T @ Zo / max(w.sum() - 1, 1)
        Ct = (n * Co + lam * Cs * (np.trace(Co) / max(np.trace(Cs), 1e-12))) / (n + lam)
        Ch, Chi = _sym_pow(Cs, 0.5), _sym_pow(Cs, -0.5)
        A = Chi @ _sym_pow(Ch @ Ct @ Ch, 0.5) @ Chi                        # Gaussian optimal transport, Cs -> Ct
        ev, U = np.linalg.eigh((A + A.T) / 2)
        ev = np.clip(ev, 1e-6, None)
        S = (U * (ev / np.exp(np.log(ev).mean())) ** aniso) @ U.T
        Y = Za @ S @ P + (Xa - Za @ P)                                          # reshaped, before the scale
        vy = (Y.reshape(len(Y), -1, 3) ** 2).sum(axis=2).mean(axis=0)
        vo = (w[:, None] * (Oc.reshape(n, -1, 3) ** 2).sum(axis=2)).sum(axis=0) / max(w.sum() - 1, 1)
        moving = (vo > 1e-12) & (vy > 1e-12)          # vertices no face moves (a pinned seam) say nothing of spread
        scale = float(np.sqrt(np.quantile(vo[moving] / vy[moving], q))) if moving.any() else 1.0
        scale = scale if np.isfinite(scale) and scale > 0 else 1.0
        m = cls(group, O.mean(axis=0), np.zeros((0, O.shape[1])), np.zeros(0), restyle=True)
        m.rs_P, m.rs_M, m.rs_scale = P, (S - np.eye(k)) * scale, scale
        m.rs_sd = np.sqrt(np.clip(np.diag(Cs), 0, None))
        if len(Xa) > 1:                               # the span NPCs are read through
            bsv, bvt = _gram_rows(Xa)
            e = np.cumsum(bsv ** 2) / max(float((bsv ** 2).sum()), 1e-30)
            kb = int(min(np.searchsorted(e, RS_SPAN) + 1, RS_SPAN_MAX, (bsv > bsv[0] * 1e-6).sum()))
            m.rs_B, m.rs_bsd = bvt[:kb], bsv[:kb] / np.sqrt(len(Xa) - 1)
        m.rs_races = levels
        m.rs_mu = np.array([mu[r] for r in levels])
        m.rs_d = np.array([dd[r] for r in levels])
        mods = np.asarray([""] * n if mods is None else mods).astype(str)
        m.rs_mods = sorted(set(mods))
        m.rs_mod = np.array([(float(w[mods == lv].sum()) * (_wmean(O[mods == lv] - V[mods == lv], w[mods == lv])
                                                            - d_all)) / (float(w[mods == lv].sum()) + shrink)
                             for lv in m.rs_mods]) if m.rs_mods else np.zeros((0, O.shape[1]))
        m.levels = {"mod": list(m.rs_mods)}
        m.rs_tris = None if tris is None or not smooth else np.asarray(tris, dtype=np.int32).reshape(-1, 3)
        m.rs_smooth = int(smooth) if m.rs_tris is not None else 0
        return m

    def _sculpt(self, x):
        """The smooth part of a deviation x (d,): rs_smooth passes of halfway to the mean of each vertex's
        neighbours."""
        if self.rs_tris is None or not self.rs_smooth:
            return x
        X = x.reshape(-1, 3)
        if getattr(self, "_rs_adj", None) is None or self._rs_adj[0].shape[0] != len(X):
            from scipy.sparse import coo_matrix
            t = self.rs_tris
            i = np.concatenate([t[:, 0], t[:, 1], t[:, 2], t[:, 1], t[:, 2], t[:, 0]])
            j = np.concatenate([t[:, 1], t[:, 2], t[:, 0], t[:, 0], t[:, 1], t[:, 2]])
            A = coo_matrix((np.ones(len(i)), (i, j)), shape=(len(X), len(X))).tocsr()
            A.data[:] = 1.0
            deg = np.maximum(np.asarray(A.sum(axis=1)).ravel(), 1.0)
            self._rs_adj = (A, deg[:, None])
        A, deg = self._rs_adj
        for _ in range(self.rs_smooth):
            X = 0.5 * X + 0.5 * (A @ X) / deg
        return X.reshape(-1)

    def _restyle(self, v, mod="", race="", strength=1.0):
        """The NPC's face `v` redrawn; `strength` 1 as learned, 0 its own face plus the average change only (delta),
        between them a blend."""
        races = self.rs_races or [""]
        r = races.index(race) if race in races else (races.index("") if "" in races else None)
        if r is None:                                 # a race the mapping didn't see: no mean to measure its sculpt
            out = np.asarray(v, dtype=np.float64).reshape(-1) + self.rs_d.mean(axis=0)   # from; the change only
            if mod in (self.rs_mods or []):
                out = out + self.rs_mod[self.rs_mods.index(mod)]
            return out
        mu, d = self.rs_mu[r], self.rs_d[r]
        x = np.asarray(v, dtype=np.float64).reshape(-1) - mu
        if self.rs_B is not None and self.rs_B.shape[1] == len(x):
            x = (x @ self.rs_B.T) @ self.rs_B         # read through the vanilla faces' span
        lo = self._sculpt(x)                          # the sculpt is redrawn; the fine detail stays as it is
        z = lo @ self.rs_P.T
        if self.rs_sd is not None and len(self.rs_sd) == len(z):
            lim = RS_CLIP * self.rs_sd                # only as far out as the vanilla faces go; the rest is kept
            z = np.clip(z, -lim, lim)
            lo = z @ self.rs_P
        out = mu + d + x + strength * ((self.rs_scale - 1) * lo + (z @ self.rs_M) @ self.rs_P)
        if mod in (self.rs_mods or []):
            out = out + self.rs_mod[self.rs_mods.index(mod)]
        return out

    # ------------------------------------------------------------------ fit
    @classmethod
    def fit(cls, O, group, *, V=None, numeric=None, categories=None, alpha=1.0, keep_variance=0.999,
            residual_variance=0.95, delta=False, weights=None):
        """O (n, d): overhaul faces. V (n, d): the same NPCs' vanilla faces, used as input when given.
        numeric: {name: (n,) values}; categories: {name: (n,) labels}. delta: learn O - V (V required) and add it
        back to the face given at prediction time; V is then not an input. weights (n,): how much each pair counts
        (a related race's lent pairs count less than the borrowing race's own); None counts every pair once."""
        O = np.asarray(O, dtype=np.float64)
        w = _weights(weights, len(O))
        if delta:
            if V is None:
                raise ValueError("a delta mapping needs the vanilla faces")
            O = O - np.asarray(V, dtype=np.float64)
            V = None
        o_mean, o_comp, o_sd = _pca(O, keep_variance, w=w)
        m = cls(group, o_mean, o_comp, o_sd, alpha=alpha, delta=delta)
        if V is not None:
            m.use_vanilla = True
            m.v_mean, m.v_comp, m.v_sd = _pca(np.asarray(V, dtype=np.float64), keep_variance, w=w)
        for k, v in (numeric or {}).items():
            v = np.asarray(v, dtype=np.float64)
            mu = float(_wmean(v[:, None], w)[0])
            sd = float(np.sqrt(_wmean((v[:, None] - mu) ** 2, w)[0]))
            m.numeric[k] = (mu, sd or 1.0)
        m.levels = {k: sorted(set(np.asarray(v).astype(str))) for k, v in (categories or {}).items()}
        X = m._inputs(V, numeric or {}, categories or {}, len(O))
        Y = (O - o_mean) @ o_comp.T / o_sd
        m.x_mean, m.y_mean = _wmean(X, w), _wmean(Y, w)
        Xc, Yc = X - m.x_mean, Y - m.y_mean
        Xw = Xc if w is None else Xc * w[:, None]
        m.W = np.linalg.solve(Xw.T @ Xc + alpha * np.eye(X.shape[1]), Xw.T @ Yc)
        R = O - m._predict(X)
        if len(R) > 2:
            _, m.r_comp, m.r_sd = _pca(R, residual_variance, w=w)
        return m

    def _inputs(self, V, numeric, categories, n):
        """The input rows. A category level the mapping wasn't trained on (a race with no pairs of its own in a pool)
        gets the training faces' mix of that category, so it is predicted as their average, not as no level at all."""
        cols = [np.zeros((n, 0))]
        if self.use_vanilla:
            cols.append((np.atleast_2d(V) - self.v_mean) @ self.v_comp.T / self.v_sd)
        for k, (mu, sd) in self.numeric.items():
            cols.append(((np.atleast_1d(numeric[k]).astype(np.float64) - mu) / sd)[:, None])
        at = sum(c.shape[1] for c in cols)
        for k, lv in self.levels.items():
            hot = _onehot(categories.get(k, [""] * n), lv)
            if self.x_mean is not None and len(lv):
                hot[hot.sum(axis=1) == 0] = self.x_mean[at:at + len(lv)]
            cols.append(hot)
            at += len(lv)
        return np.hstack(cols)

    def _predict(self, X):
        Y = (X - self.x_mean) @ self.W + self.y_mean
        return self.o_mean + (Y * self.o_sd) @ self.o_comp

    # ------------------------------------------------------------------ use
    def predict(self, v=None, **fields):
        """The predicted face (d,) for one NPC: its vanilla face v (when the mapping uses it) and its record fields
        and categories by name, for example weight=50, mod="Visions NPCs Recasted". A category level the mapping
        wasn't trained on is predicted as the average of the levels it was trained on."""
        num = {k: [fields[k]] for k in self.numeric}
        alias = self.same_as or {}
        cat = {k: [alias.get(k, {}).get(str(fields.get(k, "")), str(fields.get(k, "")))] for k in self.levels}
        if self.restyle:
            if v is None:
                raise ValueError("a restyle mapping needs the NPC's own face")
            race = alias.get("race", {}).get(str(fields.get("race", "")), str(fields.get("race", "")))
            return self._restyle(v, str(fields.get("mod", "")), race, float(fields.get("strength", 1.0)))
        if self.delta:
            if v is None:
                raise ValueError("a delta mapping needs the NPC's own face")
            return np.asarray(v, dtype=np.float64).reshape(-1) + self._predict(self._inputs(None, num, cat, 1))[0]
        V = None if v is None else np.asarray(v, dtype=np.float64)[None]
        return self._predict(self._inputs(V, num, cat, 1))[0]

    def detail(self, rng, scale=1.0, clip=2.5):
        """A random draw from the residual model: what the inputs don't decide, as varied as the training faces at
        scale 1."""
        if self.r_comp is None or self.restyle:      # restyle: the NPC's own detail, no drawn one
            return 0.0
        z = np.clip(rng.standard_normal(len(self.r_sd)), -clip, clip) * scale
        return (z * self.r_sd) @ self.r_comp

    # ------------------------------------------------------------------ files
    def save(self, path):
        f32 = (lambda a: np.zeros(0, np.float32) if a is None else np.asarray(a, dtype=np.float32))
        np.savez_compressed(
            path, format=FORMAT, group=self.group, alpha=self.alpha, use_vanilla=self.use_vanilla,
            o_mean=f32(self.o_mean), o_comp=f32(self.o_comp), o_sd=self.o_sd, W=_kept(self.W), x_mean=_kept(self.x_mean),
            y_mean=_kept(self.y_mean), v_mean=f32(self.v_mean), v_comp=f32(self.v_comp), v_sd=f32(self.v_sd),
            meta=json.dumps({"numeric": self.numeric, "levels": self.levels, "same_as": self.same_as or {}}),
            r_comp=f32(self.r_comp), r_sd=f32(self.r_sd), delta=self.delta, restyle=self.restyle,
            rs_P=f32(self.rs_P), rs_M=f32(self.rs_M), rs_scale=self.rs_scale, rs_mu=f32(self.rs_mu),
            rs_d=f32(self.rs_d), rs_mod=f32(self.rs_mod), rs_tris=_kept(self.rs_tris), rs_smooth=self.rs_smooth,
            rs_sd=_kept(self.rs_sd), rs_B=_kept(None if self.rs_B is None else self.rs_B.astype(np.float32)),
            rs_bsd=_kept(self.rs_bsd),
            rs_meta=json.dumps({"races": self.rs_races or [], "mods": self.rs_mods or []}))

    @classmethod
    def load(cls, path):
        f64 = (lambda a: None if a.size == 0 else a.astype(np.float64))
        with np.load(path) as f:
            if int(f["format"]) not in (2, 3, FORMAT):
                raise ValueError(f"mapping file format {int(f['format'])}, expected {FORMAT}")
            meta = json.loads(str(f["meta"]))
            m = cls(str(f["group"]), f64(f["o_mean"]), f64(f["o_comp"]), f64(f["o_sd"]), _none(f["W"]), _none(f["x_mean"]),
                       _none(f["y_mean"]), bool(f["use_vanilla"]), f64(f["v_mean"]), f64(f["v_comp"]), f64(f["v_sd"]),
                       {k: tuple(v) for k, v in meta["numeric"].items()}, meta["levels"], f64(f["r_comp"]),
                       f64(f["r_sd"]), float(f["alpha"]), bool(f["delta"]) if "delta" in f.files else False,
                       meta.get("same_as") or {})
            if "restyle" in f.files and bool(f["restyle"]):
                rs = json.loads(str(f["rs_meta"]))
                m.restyle, m.rs_scale = True, float(f["rs_scale"])
                m.rs_P, m.rs_M = f["rs_P"].astype(np.float64), f["rs_M"].astype(np.float64)
                m.rs_mu, m.rs_d = f["rs_mu"].astype(np.float64), f["rs_d"].astype(np.float64)
                m.rs_mod = f["rs_mod"].astype(np.float64).reshape(len(rs["mods"]), -1)
                m.rs_tris = _none(f["rs_tris"]) if "rs_tris" in f.files else None
                m.rs_smooth = int(f["rs_smooth"]) if "rs_smooth" in f.files else 0
                m.rs_sd = _none(f["rs_sd"]) if "rs_sd" in f.files else None
                m.rs_B = _none(f["rs_B"]).astype(np.float64) if "rs_B" in f.files and f["rs_B"].size else None
                m.rs_bsd = _none(f["rs_bsd"]) if "rs_bsd" in f.files else None
                m.rs_races, m.rs_mods = rs["races"], rs["mods"]
            return m


# ---------------------------------------------------------------------- evaluation

def vertex_error(a, b):
    """Mean distance between corresponding vertices (game units)."""
    return float(np.linalg.norm((np.asarray(a) - np.asarray(b)).reshape(-1, 3), axis=1).mean())


VARIANTS = {                     # name -> (use the vanilla face as input, numeric fields, delta)
    "weight": (False, ("weight",), False),
    "vanilla": (True, (), False),
    "vanilla+weight": (True, ("weight",), False),
    "delta": (False, (), True),
    "delta+weight": (False, ("weight",), True),
}


_CV_DATA = {}   # one worker's memory-mapped V and O, by file


def _region_rows(pred, true, regions):
    """region_errors as a (len(regions), len(MEASURES)) array in `regions`' order."""
    from .regions import MEASURES, region_errors
    e = region_errors(pred, true, regions)
    return np.array([e.get(r, (np.nan,) * len(MEASURES)) for r in regions], dtype=float)


def _cv_task(task):
    """Held-out errors of one (fold, input variant, alpha) fit, in test-index order, each with its per-region
    errors when `regions` is given; runs in a worker."""
    v_path, o_path, fold, f, use_v, nums, delta, a, numeric, categories, weights, regions = task
    for p in (v_path, o_path):
        if p not in _CV_DATA:
            _CV_DATA[p] = np.load(p, mmap_mode="r")
    V, O = _CV_DATA[v_path], _CV_DATA[o_path]
    te, tr = fold == f, fold != f
    m = FaceMapping.fit(np.asarray(O[tr]), "cv", V=np.asarray(V[tr]) if (use_v or delta) else None,
                        numeric={k: np.asarray(numeric[k])[tr] for k in nums},
                        categories={k: np.asarray(v)[tr] for k, v in categories.items()}, alpha=a, delta=delta,
                        weights=None if weights is None else np.asarray(weights)[tr])
    out = []
    for i in np.where(te)[0]:
        fields = {k: np.asarray(numeric[k])[i] for k in nums}
        fields.update({k: np.asarray(v)[i] for k, v in categories.items()})
        pred = m.predict(np.asarray(V[i]) if (use_v or delta) else None, **fields)
        out.append((vertex_error(pred, O[i]), _region_rows(pred, O[i], regions) if regions else None))
    return out


def cross_validate(V, O, numeric, categories, *, variants=VARIANTS, alphas=(1, 10, 100, 1000, 10000), folds=5,
                   seed=0, groups=None, workers=None, weights=None, regions=None):
    """Held-out error (mean vertex distance) of each input variant at its best alpha, and of three references:
      vanilla_as_is  the vanilla face itself;
      shift          the vanilla face plus the average overhaul change;
      average        the average overhaul face of the NPC's first category (mod).
    `groups` (n,) keeps all heads of one NPC in the same fold, so an NPC with two overhauls is never half in
    training. Returns {"refs": {..}, "variants": {name: (error, alpha)}, "n": n}. The fits (folds x variants x
    alphas) run on `workers` processes (parallel.default_workers() when None), each reading V and O from one
    memory-mapped copy; errors are gathered in the same order whatever the number of workers. `weights` (n,): how
    much each pair counts, in the fits and in the averaged errors (see FaceMapping.fit). `regions` ({region: vertex
    indices}, regions.face_regions): then "regions" holds each variant's per-region (error, position, size, shape)
    at its best alpha, and "ref_regions" the same for the average face."""
    V, O = np.asarray(V, dtype=np.float64), np.asarray(O, dtype=np.float64)
    n = len(V)
    w = np.ones(n) if weights is None else _weights(weights, n)
    keys = np.asarray(groups if groups is not None else np.arange(n)).astype(str)
    uniq = np.unique(keys)
    order = np.random.default_rng(seed).permutation(len(uniq))
    fold_of = {uniq[j]: i % folds for i, j in enumerate(order)}
    fold = np.array([fold_of[k] for k in keys])
    cat = np.asarray(next(iter(categories.values()))).astype(str) if categories else np.zeros(n).astype(str)
    refs = {"vanilla_as_is": [], "shift": [], "average": []}
    errs = {(v, a): [] for v in variants for a in alphas}
    regs = {(v, a): [] for v in variants for a in alphas}
    ref_regs = []
    ews = {(v, a): [] for v in variants for a in alphas}           # the weight of each error's test pair
    rws = []
    used = [f for f in range(folds) if (fold == f).sum() and (fold != f).sum() >= 5]
    import tempfile
    from .parallel import pmap
    with tempfile.TemporaryDirectory(prefix="corpus_integrum_cv_") as tmp:
        v_path, o_path = str(Path(tmp) / "V.npy"), str(Path(tmp) / "O.npy")
        np.save(v_path, V)
        np.save(o_path, O)
        num = {k: np.asarray(v) for k, v in numeric.items()}
        cats = {k: np.asarray(v) for k, v in categories.items()}
        keys = [(f, vname, a) for f in used for vname in variants for a in alphas]
        tasks = [(v_path, o_path, fold, f, *variants[vname], a, num, cats, None if weights is None else w, regions)
                 for f, vname, a in keys]
        for (f, vname, a), e in zip(keys, pmap(_cv_task, tasks, workers)):
            errs[(vname, a)].extend(x for x, _ in e)
            regs[(vname, a)].extend(r for _, r in e)
            ews[(vname, a)].extend(w[fold == f])
        _CV_DATA.clear()            # this process's maps, when it ran alone, before the folder goes
    for f in used:
        te, tr = fold == f, fold != f
        shift = _wmean(O[tr] - V[tr], w[tr])
        avg = {c: _wmean(O[tr & (cat == c)], w[tr & (cat == c)]) if (tr & (cat == c)).any() else _wmean(O[tr], w[tr])
               for c in np.unique(cat)}
        for i in np.where(te)[0]:
            rws.append(w[i])
            refs["vanilla_as_is"].append(vertex_error(V[i], O[i]))
            refs["shift"].append(vertex_error(V[i] + shift, O[i]))
            refs["average"].append(vertex_error(avg[cat[i]], O[i]))
            if regions:
                ref_regs.append(_region_rows(avg[cat[i]], O[i], regions))
    def by_region(rows, wts):
        R = np.array(rows)
        return {r: tuple(float(np.average(R[:, j, k], weights=wts)) for k in range(R.shape[2]))
                for j, r in enumerate(regions) if not np.isnan(R[:, j, 0]).any()}

    out, per_region = {}, {}
    for vname in variants:
        per = {a: float(np.average(errs[(vname, a)], weights=ews[(vname, a)])) for a in alphas if errs[(vname, a)]}
        best = min(per, key=per.get)
        out[vname] = (per[best], best)
        if regions:
            per_region[vname] = by_region(regs[(vname, best)], ews[(vname, best)])
    res = {"refs": {k: float(np.average(v, weights=rws)) for k, v in refs.items()}, "variants": out, "n": n}
    if regions:
        res["regions"], res["ref_regions"] = per_region, by_region(ref_regs, rws)
    return res
