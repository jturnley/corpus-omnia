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
"""
import json
from dataclasses import dataclass, field

from pathlib import Path

import numpy as np

FORMAT = 3                      # 3 added delta; 2 still loads (delta off)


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
        if self.delta:
            if v is None:
                raise ValueError("a delta mapping needs the NPC's own face")
            return np.asarray(v, dtype=np.float64).reshape(-1) + self._predict(self._inputs(None, num, cat, 1))[0]
        V = None if v is None else np.asarray(v, dtype=np.float64)[None]
        return self._predict(self._inputs(V, num, cat, 1))[0]

    def detail(self, rng, scale=1.0, clip=2.5):
        """A random draw from the residual model: what the inputs don't decide, as varied as the training faces at
        scale 1."""
        if self.r_comp is None:
            return 0.0
        z = np.clip(rng.standard_normal(len(self.r_sd)), -clip, clip) * scale
        return (z * self.r_sd) @ self.r_comp

    # ------------------------------------------------------------------ files
    def save(self, path):
        f32 = (lambda a: np.zeros(0, np.float32) if a is None else np.asarray(a, dtype=np.float32))
        np.savez_compressed(
            path, format=FORMAT, group=self.group, alpha=self.alpha, use_vanilla=self.use_vanilla,
            o_mean=f32(self.o_mean), o_comp=f32(self.o_comp), o_sd=self.o_sd, W=self.W, x_mean=self.x_mean,
            y_mean=self.y_mean, v_mean=f32(self.v_mean), v_comp=f32(self.v_comp), v_sd=f32(self.v_sd),
            meta=json.dumps({"numeric": self.numeric, "levels": self.levels, "same_as": self.same_as or {}}),
            r_comp=f32(self.r_comp), r_sd=f32(self.r_sd), delta=self.delta)

    @classmethod
    def load(cls, path):
        f64 = (lambda a: None if a.size == 0 else a.astype(np.float64))
        with np.load(path) as f:
            if int(f["format"]) not in (2, FORMAT):
                raise ValueError(f"mapping file format {int(f['format'])}, expected {FORMAT}")
            meta = json.loads(str(f["meta"]))
            return cls(str(f["group"]), f64(f["o_mean"]), f64(f["o_comp"]), f64(f["o_sd"]), f["W"], f["x_mean"],
                       f["y_mean"], bool(f["use_vanilla"]), f64(f["v_mean"]), f64(f["v_comp"]), f64(f["v_sd"]),
                       {k: tuple(v) for k, v in meta["numeric"].items()}, meta["levels"], f64(f["r_comp"]),
                       f64(f["r_sd"]), float(f["alpha"]), bool(f["delta"]) if "delta" in f.files else False,
                       meta.get("same_as") or {})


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
