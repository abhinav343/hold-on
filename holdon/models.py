"""Simple rules and learned models. Each gives a probability for every place, at every frame."""
from __future__ import annotations

import numpy as np
import torch
from torch import nn

from .features import NAMES

# A rule scores places with one feature. The sign says which way is better.
RULES = {
    "Closest place": ("distance", -1.0),
    "Where it is heading": ("heading", 1.0),
    "Direction since the start": ("path so far", 1.0),
}


class Scorer(nn.Module):
    """The same small network scores every place; softmax turns the scores into probabilities.

    Because the network is shared, it works for any number of places in any layout.
    """

    def __init__(self, columns: list[int], hidden: int = 0, recurrent: bool = False, dropout: float = 0.0):
        super().__init__()
        self.columns, self.recurrent = columns, recurrent
        n = len(columns)
        self.register_buffer("mean", torch.zeros(n))
        self.register_buffer("std", torch.ones(n))
        if recurrent:
            self.gru = nn.GRU(n, hidden, batch_first=True)
            self.head = nn.Linear(hidden, 1)
        elif hidden:
            self.head = nn.Sequential(nn.Linear(n, hidden), nn.ReLU(), nn.Dropout(dropout),
                                      nn.Linear(hidden, hidden), nn.ReLU(), nn.Dropout(dropout),
                                      nn.Linear(hidden, 1))
        else:
            self.head = nn.Linear(n, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:        # reaches x frames x places x features
        x = (x[..., self.columns] - self.mean) / self.std
        if self.recurrent:
            b, t, k, f = x.shape
            h, _ = self.gru(x.permute(0, 2, 1, 3).reshape(b * k, t, f))
            return self.head(h).reshape(b, k, t).permute(0, 2, 1)
        return self.head(x).squeeze(-1)


def pad(feats: list[np.ndarray]) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    T, K = max(len(f) for f in feats), max(f.shape[1] for f in feats)
    x = torch.zeros(len(feats), T, K, len(NAMES))
    frames = torch.zeros(len(feats), T, dtype=torch.bool)
    places = torch.zeros(len(feats), K, dtype=torch.bool)
    for i, f in enumerate(feats):
        x[i, : len(f), : f.shape[1]] = torch.as_tensor(f, dtype=torch.float32)
        frames[i, : len(f)] = True
        places[i, : f.shape[1]] = True
    return x, frames, places


SPECS = {
    **{name: dict(columns=[NAMES.index(c)], hidden=0) for name, (c, _) in RULES.items()},
    "Logistic model": dict(columns=list(range(len(NAMES))), hidden=0),
    "Small network": dict(columns=list(range(len(NAMES))), hidden=32, dropout=0.1),
    "Network with memory": dict(columns=list(range(len(NAMES))), hidden=24, recurrent=True),
}


def _loss(logits: torch.Tensor, y: torch.Tensor, w: torch.Tensor) -> torch.Tensor:
    return (nn.functional.cross_entropy(logits, y, reduction="none") * w).sum() / w.sum()


def fit(name: str, feats: list[np.ndarray], goals: np.ndarray, seed: int = 0, epochs: int = 30) -> Scorer:
    """Fit by maximum likelihood. Rules go through the same fit, which sets how sharply they decide."""
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    model = Scorer(**SPECS[name])
    flat = np.concatenate([f.reshape(-1, f.shape[-1]) for f in feats])[:, model.columns]
    model.mean[:] = torch.as_tensor(flat.mean(0), dtype=torch.float32)
    model.std[:] = torch.as_tensor(np.maximum(flat.std(0), 1e-3), dtype=torch.float32)
    x, frames, places = pad(feats)
    y = torch.as_tensor(goals)[:, None].expand(-1, x.shape[1])
    w = frames / frames.sum(1, keepdim=True)                    # every reach counts the same

    if not model.recurrent:                                     # frames stand alone, so drop the padding
        blocked = ~places[:, None, :].expand(-1, x.shape[1], -1)[frames]
        x, y, w = x[frames], y[frames], w[frames]

        def score(i):
            return model(x[i][:, None])[:, 0].masked_fill(blocked[i], -1e9), y[i], w[i]
    else:
        length = frames.sum(1)

        def score(i):
            n = int(length[i].max())
            z = model(x[i][:, :n]).masked_fill(~places[i][:, None, :], -1e9)
            keep = frames[i][:, :n]
            return z[keep], y[i][:, :n][keep], w[i][:, :n][keep]

    if not SPECS[name].get("hidden"):                           # few numbers to fit: solve it exactly
        everything = torch.arange(len(x))
        opt = torch.optim.LBFGS(model.parameters(), max_iter=100, line_search_fn="strong_wolfe")

        def closure():
            opt.zero_grad()
            loss = _loss(*score(everything)) + 1e-4 * sum((p**2).sum() for p in model.parameters())
            loss.backward()
            return loss

        opt.step(closure)
        return model.eval()

    batch = 64 if model.recurrent else 1024
    opt = torch.optim.AdamW(model.parameters(), lr=4e-3, weight_decay=1e-2)
    steps = epochs * int(np.ceil(len(x) / batch))
    plan = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=4e-3 if model.recurrent else 1e-2, total_steps=steps)
    model.train()
    for _ in range(epochs):
        order = torch.as_tensor(rng.permutation(len(x)))
        for s in range(0, len(order), batch):
            opt.zero_grad()
            _loss(*score(order[s : s + batch])).backward()
            opt.step()
            plan.step()
    return model.eval()


@torch.no_grad()
def predict(model: Scorer, feats: list[np.ndarray]) -> list[np.ndarray]:
    x, _, places = pad(feats)
    p = torch.softmax(model(x).masked_fill(~places[:, None, :], -1e9), dim=2).numpy()
    return [p[i, : len(f), : f.shape[1]] for i, f in enumerate(feats)]
