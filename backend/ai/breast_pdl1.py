"""Breast PD-L1 CPS V5 detector for the shared Quanti marker pipeline."""
import math

import torch
from torch import nn
from torch.nn import functional as F

from ai.nets.nn import Conv, CSP, Head, SPP


class CellLogits(nn.Module):
    """Compose conditional logits in T-, I-, T+, I+, Other order."""

    def __init__(self, channels, stride):
        super().__init__()
        self.cell = nn.Conv2d(channels, 1, 1)
        self.kind = nn.Conv2d(channels, 3, 1)
        self.positive = nn.Conv2d(channels, 2, 1)
        nn.init.constant_(self.cell.bias, math.log(5 / (640 / stride) ** 2))
        nn.init.zeros_(self.kind.bias)
        nn.init.zeros_(self.positive.bias)

    def forward(self, x):
        kind = F.log_softmax(self.kind(x), dim=1)
        pos = self.positive(x)
        logp = F.logsigmoid(self.cell(x)) + torch.cat((
            kind[:, :2] + F.logsigmoid(-pos),
            kind[:, :2] + F.logsigmoid(pos),
            kind[:, 2:],
        ), dim=1)
        return logp - (-torch.expm1(logp)).clamp_min(1e-7).log()


def stage(cin, cout):
    return nn.Sequential(Conv(cin, cout, nn.SiLU(), k=3, s=2, p=1),
                         CSP(cout, cout, 1, False, r=2))


class BreastDetectorV5(nn.Module):
    def __init__(self):
        super().__init__()
        self.stem = Conv(3, 32, nn.SiLU(), k=3, s=2, p=1)
        self.p2 = stage(32, 80)
        self.p3 = stage(80, 160)
        self.context = nn.Sequential(stage(160, 320), SPP(320, 320))
        self.merge3 = CSP(480, 160, 1, False, r=2)
        self.merge2 = CSP(240, 80, 1, False, r=2)
        self.head = Head(5, (80, 160))
        self.stride = self.head.stride = torch.tensor([4., 8.])
        self.head.initialize_biases()
        for tower, stride in zip(self.head.cls, (4, 8)):
            tower[-1] = CellLogits(tower[-1].in_channels, stride)
        basis = torch.tensor([[.650, .704, .286], [.268, .570, .776]])
        self.register_buffer("unmix", torch.linalg.pinv(basis).T.contiguous())
        self.stain = nn.Sequential(Conv(2, 16, nn.SiLU(), k=3, s=2, p=1),
                                   Conv(16, 32, nn.SiLU(), k=3, s=2, p=1),
                                   Conv(32, 80, nn.Identity()))

    def forward(self, x):
        p2 = self.p2(self.stem(x))
        od = -x.clamp_min(1 / 255).log()
        hd = F.conv2d(od, self.unmix[:, :, None, None]).clamp_min(0)
        p2 = p2 + self.stain(hd)
        p3 = self.p3(p2)
        context = self.context(p3)
        p3 = self.merge3(torch.cat((p3, F.interpolate(context, size=p3.shape[-2:])), 1))
        p2 = self.merge2(torch.cat((p2, F.interpolate(p3, size=p2.shape[-2:])), 1))
        return self.head([p2, p3])
