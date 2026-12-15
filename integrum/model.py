"""Statistical face model for one group (head layout x race x sex x age).

Each face is a row of vertex positions (n_verts * 3) on one fixed layout, already aligned (geometry.rigid_align).
The model is a PCA: the mean face, the main ways faces differ (components, orthonormal rows) and the standard
deviation along each. A face's coordinates `z` are in standard deviations, so `z` of a typical corpus face has
values around +-1 and its length (the Mahalanobis distance) says how unusual the face is.

Nothing here reads game files; corpus.py feeds it arrays.
"""
from dataclasses import dataclass, field

import numpy as np

FORMAT = 1


@dataclass
class FaceModel:
    group: str
    mean: np.ndarray                 # (d,)
    components: np.ndarray           # (k, d), orthonormal rows
    stdev: np.ndarray                # (k,)
    sources: dict = field(default_factory=dict)   # mod name -> number of heads it gave

    # ------------------------------------------------------------------ fit
    @classmethod
    def fit(cls, faces, group, *, keep_variance=0.98, max_components=None, sources=None, weights=None):
        """PCA over `faces` (n, d). Keeps the fewest components that explain `keep_variance` of the variation, and
        never more than n - 1 (the rest is noise with so few faces). weights (n,): how much each face counts (a
        related race's lent head counts less than the group's own); None counts each once."""
        X = np.asarray(faces, dtype=np.float64)
        if X.ndim != 2 or len(X) < 3:
            raise ValueError("a face model needs at least three faces")
        if weights is None:
            mean = X.mean(axis=0)
            Xc = X - mean
        else:
            w = np.asarray(weights, dtype=np.float64).reshape(-1)
            if len(w) != len(X) or (w < 0).any() or w.sum() <= 0:
                raise ValueError("face weights must be one non-negative number per face, not all zero")
            w = w * (len(w) / w.sum())                # average 1: the variances stay on the scale of the face count
            mean = (w[:, None] * X).sum(axis=0) / w.sum()
            Xc = (X - mean) * np.sqrt(w)[:, None]
        _, s, vt = np.linalg.svd(Xc, full_matrices=False)
        var = s ** 2 / (len(X) - 1)
        total = var.sum()
        if total <= 0:
            raise ValueError("every face in the group is identical")
        k = int(np.searchsorted(np.cumsum(var) / total, keep_variance) + 1)
        rank = int((var > total * 1e-10).sum())       # components with real variation; the rest would divide by ~0
        k = min(k, rank, len(X) - 1, max_components or k)
        return cls(group, mean, vt[:k].copy(), np.sqrt(var[:k]), dict(sources or {}))

    @property
    def n_components(self):
        return len(self.stdev)

    # ------------------------------------------------------------------ use
    def project(self, face):
        """Coordinates of `face` (d,) in standard deviations."""
        return (np.asarray(face, dtype=np.float64) - self.mean) @ self.components.T / self.stdev

    def reconstruct(self, z):
        return self.mean + (np.asarray(z) * self.stdev) @ self.components

    def residual(self, face):
        """What the model can't express of `face` (d,): for a donor this is mostly the vanilla mesh's own
        artefacts, which the new face drops."""
        return np.asarray(face, dtype=np.float64) - self.reconstruct(self.project(face))

    def components_for(self, fraction):
        """How many leading components explain `fraction` of the variance this model keeps."""
        var = self.stdev ** 2
        return int(np.searchsorted(np.cumsum(var) / var.sum(), fraction) + 1)

    # ------------------------------------------------------------------ files
    def save(self, path):
        names = np.array(list(self.sources), dtype=object)
        counts = np.array(list(self.sources.values()), dtype=np.int64)
        np.savez_compressed(path, format=FORMAT, group=self.group, mean=self.mean.astype(np.float32),
                            components=self.components.astype(np.float32), stdev=self.stdev,
                            source_names=names, source_counts=counts)

    @classmethod
    def load(cls, path):
        with np.load(path, allow_pickle=True) as f:
            if int(f["format"]) != FORMAT:
                raise ValueError(f"model file format {int(f['format'])}, expected {FORMAT}")
            sources = dict(zip(f["source_names"].tolist(), f["source_counts"].tolist()))
            return cls(str(f["group"]), f["mean"].astype(np.float64), f["components"].astype(np.float64),
                       f["stdev"], sources)
