"""Shadow-owned CNN probe, based on pinned LilyExtractor topology, not weights."""
import torch
from torch import nn
from .adapter import WORKER_VECTOR_SIZE


class ShadowExtractor(nn.Module):
    def __init__(self):
        super().__init__()
        self.cnn = nn.Sequential(nn.Conv2d(16,32,3,padding=1),nn.ReLU(),
            nn.Conv2d(32,64,3,padding=1),nn.ReLU(),
            nn.Conv2d(64,64,3,stride=2,padding=1),nn.ReLU(),nn.Flatten())
        self.mlp = nn.Sequential(nn.Linear(WORKER_VECTOR_SIZE*2,64),nn.ReLU())
        self.out = nn.Sequential(nn.Linear(5376+64,192),nn.ReLU())

    def forward(self, obs):
        v, mask = obs['vec'], obs['valid']
        return self.out(torch.cat((self.cnn(obs['map']),self.mlp(torch.cat((v*mask,mask.to(v.dtype)),dim=1))),dim=1))


class RawMLP(nn.Module):
    """Exploratory baseline: scalar masks, map plane occupancy, availability."""
    def __init__(self, classes):
        super().__init__()
        self.body = nn.Sequential(nn.Linear(121,64), nn.ReLU(), nn.Linear(64,64), nn.ReLU())
        self.raw = nn.Linear(64,classes)
        self.duration = nn.Linear(64,1)

    def forward(self, x):
        h = self.body(x)
        return self.raw(h), self.duration(h).squeeze(-1)
