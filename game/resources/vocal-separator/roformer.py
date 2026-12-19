"""Mel-Band RoFormer vocal separation, inference only.

The model is the vocals Mel-Band RoFormer trained by Kimberley Jensen
(https://huggingface.co/KimberleyJSN/melbandroformer, MIT License). Its
weights are downloaded once, on first use, from a pinned revision and checked
against their SHA-256; they are not part of the game.

The network code is adapted from Music-Source-Separation-Training
(https://github.com/ZFTurbo/Music-Source-Separation-Training,
models/bs_roformer/mel_band_roformer.py and attend.py, utils/model_utils.py
demix), which builds on BS-RoFormer by Phil Wang
(https://github.com/lucidrains/BS-RoFormer). Paper: Ju-Chiang Wang, Wei-Tsung
Lu, Minz Won, "Mel-Band RoFormer for Music Source Separation", 2023.
Only what this checkpoint needs is kept (no training, loss, linear attention
or PoPE). The rotary embedding (rotary-embedding-torch, Phil Wang, MIT) and the
mel filter bank (librosa.filters.mel, Slaney formula) are written again here,
so that only PyTorch and NumPy are needed. The module and parameter names
match the checkpoint.

Both upstream projects are under the MIT License:

  Copyright (c) 2023 Phil Wang
  Copyright (c) 2024 Roman Solovyev (ZFTurbo)

  Permission is hereby granted, free of charge, to any person obtaining a copy
  of this software and associated documentation files (the "Software"), to deal
  in the Software without restriction, including without limitation the rights
  to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
  copies of the Software, and to permit persons to whom the Software is
  furnished to do so, subject to the following conditions:

  The above copyright notice and this permission notice shall be included in
  all copies or substantial portions of the Software.

  THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
  IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
  FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
  AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
  LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
  OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
  SOFTWARE.
"""

import contextlib
import hashlib
import inspect
import os
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

SAMPLE_RATE = 44100

# KimberleyJensen edition (configs/KimberleyJensen/config_vocals_mel_band_roformer_kj.yaml)
CONFIG = dict(
    dim=384, depth=6, num_bands=60, dim_head=64, heads=8,
    time_transformer_depth=1, freq_transformer_depth=1, mask_estimator_depth=2,
    sample_rate=SAMPLE_RATE, stft_n_fft=2048, stft_hop_length=441, stft_win_length=2048,
)
CHUNK_SIZE = 352800  # 8 s
NUM_OVERLAP = 2
WEIGHTS_URL = ("https://huggingface.co/KimberleyJSN/melbandroformer/resolve/"
               "ac9b0614ab3cd7f77219e18ba494dfd93956c348/MelBandRoformer.ckpt")
WEIGHTS_SHA256 = "87201f4d31afb5bc79993230fc49446918425574db48c01c405e44f365c7559e"
WEIGHTS_NAME = "mel_band_roformer_kj-87201f4d.ckpt"


# --- mel filter bank (librosa.filters.mel: htk=False, norm="slaney") --------

def _hz_to_mel(f):
    f = np.asanyarray(f, dtype=np.float64)
    f_sp = 200.0 / 3
    mels = f / f_sp
    min_log_hz = 1000.0
    min_log_mel = min_log_hz / f_sp
    logstep = np.log(6.4) / 27.0
    return np.where(f >= min_log_hz,
                    min_log_mel + np.log(np.maximum(f, min_log_hz) / min_log_hz) / logstep,
                    mels)


def _mel_to_hz(m):
    m = np.asanyarray(m, dtype=np.float64)
    f_sp = 200.0 / 3
    freqs = f_sp * m
    min_log_hz = 1000.0
    min_log_mel = min_log_hz / f_sp
    logstep = np.log(6.4) / 27.0
    return np.where(m >= min_log_mel, min_log_hz * np.exp(logstep * (m - min_log_mel)), freqs)


def mel_filter_bank(sr, n_fft, n_mels):
    fftfreqs = np.fft.rfftfreq(n=n_fft, d=1.0 / sr)
    mel_f = _mel_to_hz(np.linspace(_hz_to_mel(0.0), _hz_to_mel(sr / 2.0), n_mels + 2))
    fdiff = np.diff(mel_f)
    ramps = np.subtract.outer(mel_f, fftfreqs)
    weights = np.zeros((n_mels, 1 + n_fft // 2), dtype=np.float32)
    for i in range(n_mels):
        lower = -ramps[i] / fdiff[i]
        upper = ramps[i + 2] / fdiff[i + 1]
        weights[i] = np.maximum(0, np.minimum(lower, upper))
    enorm = 2.0 / (mel_f[2:n_mels + 2] - mel_f[:n_mels])
    weights *= enorm[:, np.newaxis]
    return weights


# --- network -----------------------------------------------------------------

def _attention_backends():
    """On CUDA, upstream prefers cuDNN attention, then flash, memory-efficient, math."""
    try:
        from torch.nn.attention import SDPBackend, sdpa_kernel
        if "set_priority" not in inspect.signature(sdpa_kernel).parameters:
            return None
        order = [SDPBackend.CUDNN_ATTENTION, SDPBackend.FLASH_ATTENTION,
                 SDPBackend.EFFICIENT_ATTENTION, SDPBackend.MATH]
        return lambda: sdpa_kernel(order, set_priority=True)
    except (ImportError, AttributeError, TypeError, ValueError):
        return None


_CUDA_BACKENDS = _attention_backends()


def _attention(q, k, v):
    use = _CUDA_BACKENDS() if q.is_cuda and _CUDA_BACKENDS else contextlib.nullcontext()
    with use:
        return F.scaled_dot_product_attention(q, k, v)


class RotaryEmbedding(nn.Module):
    def __init__(self, dim, theta=10000):
        super().__init__()
        freqs = 1.0 / (theta ** (torch.arange(0, dim, 2)[:dim // 2].float() / dim))
        self.freqs = nn.Parameter(freqs, requires_grad=False)

    def rotate_queries_or_keys(self, t):
        # positions in the input's precision, rotation in float32 (as upstream)
        seq = torch.arange(t.shape[-2], device=t.device, dtype=t.dtype)
        with torch.autocast(device_type=t.device.type, enabled=False):
            freqs = torch.einsum("i,f->if", seq.type(self.freqs.dtype), self.freqs)
            freqs = freqs.repeat_interleave(2, dim=-1)
            x1, x2 = t.unflatten(-1, (-1, 2)).unbind(dim=-1)
            rotated = torch.stack((-x2, x1), dim=-1).flatten(-2)
            out = t * freqs.cos() + rotated * freqs.sin()
        return out.type(t.dtype)


class RMSNorm(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.scale = dim ** 0.5
        self.gamma = nn.Parameter(torch.ones(dim))

    def forward(self, x):
        return F.normalize(x, dim=-1) * self.scale * self.gamma


class FeedForward(nn.Module):
    def __init__(self, dim, mult=4):
        super().__init__()
        inner = int(dim * mult)
        self.net = nn.Sequential(RMSNorm(dim), nn.Linear(dim, inner), nn.GELU(), nn.Dropout(0.0),
                                 nn.Linear(inner, dim), nn.Dropout(0.0))

    def forward(self, x):
        return self.net(x)


class Attention(nn.Module):
    def __init__(self, dim, heads, dim_head, rotary_embed):
        super().__init__()
        self.heads = heads
        inner = heads * dim_head
        self.rotary_embed = rotary_embed
        self.norm = RMSNorm(dim)
        self.to_qkv = nn.Linear(dim, inner * 3, bias=False)
        self.to_gates = nn.Linear(dim, heads)
        self.to_out = nn.Sequential(nn.Linear(inner, dim, bias=False), nn.Dropout(0.0))

    def forward(self, x):
        x = self.norm(x)
        b, n, _ = x.shape
        # b n (qkv h d) -> qkv b h n d
        q, k, v = self.to_qkv(x).view(b, n, 3, self.heads, -1).permute(2, 0, 3, 1, 4)
        q = self.rotary_embed.rotate_queries_or_keys(q)
        k = self.rotary_embed.rotate_queries_or_keys(k)
        out = _attention(q, k, v)
        gates = self.to_gates(x)  # b n h
        out = out * gates.transpose(1, 2).unsqueeze(-1).sigmoid()
        out = out.transpose(1, 2).reshape(b, n, -1)  # b h n d -> b n (h d)
        return self.to_out(out)


class Transformer(nn.Module):
    def __init__(self, dim, depth, heads, dim_head, rotary_embed):
        super().__init__()
        self.layers = nn.ModuleList([
            nn.ModuleList([Attention(dim, heads, dim_head, rotary_embed), FeedForward(dim)])
            for _ in range(depth)])
        self.norm = RMSNorm(dim)

    def forward(self, x):
        for attn, ff in self.layers:
            x = attn(x) + x
            x = ff(x) + x
        return self.norm(x)


class BandSplit(nn.Module):
    def __init__(self, dim, dim_inputs):
        super().__init__()
        self.dim_inputs = dim_inputs
        self.to_features = nn.ModuleList(
            [nn.Sequential(RMSNorm(d), nn.Linear(d, dim)) for d in dim_inputs])

    def forward(self, x):
        parts = x.split(self.dim_inputs, dim=-1)
        return torch.stack([f(p) for p, f in zip(parts, self.to_features)], dim=-2)


def mlp(dim_in, dim_out, dim_hidden, depth):
    dims = (dim_in, *((dim_hidden,) * depth), dim_out)
    layers = []
    for i, (a, b) in enumerate(zip(dims[:-1], dims[1:])):
        layers.append(nn.Linear(a, b))
        if i < len(dims) - 2:
            layers.append(nn.Tanh())
    return nn.Sequential(*layers)


class MaskEstimator(nn.Module):
    def __init__(self, dim, dim_inputs, depth, expansion=4):
        super().__init__()
        self.to_freqs = nn.ModuleList([
            nn.Sequential(mlp(dim, d * 2, dim * expansion, depth), nn.GLU(dim=-1))
            for d in dim_inputs])

    def forward(self, x):
        return torch.cat([f(band) for band, f in zip(x.unbind(dim=-2), self.to_freqs)], dim=-1)


class MelBandRoformer(nn.Module):
    """Stereo, one stem (the vocals)."""

    def __init__(self, dim, depth, num_bands, dim_head, heads, time_transformer_depth,
                 freq_transformer_depth, mask_estimator_depth, sample_rate, stft_n_fft,
                 stft_hop_length, stft_win_length):
        super().__init__()
        self.audio_channels = 2
        time_rotary = RotaryEmbedding(dim_head)
        freq_rotary = RotaryEmbedding(dim_head)
        self.layers = nn.ModuleList([
            nn.ModuleList([
                Transformer(dim, time_transformer_depth, heads, dim_head, time_rotary),
                Transformer(dim, freq_transformer_depth, heads, dim_head, freq_rotary),
            ]) for _ in range(depth)])

        self.stft_win_length = stft_win_length
        self.stft_kwargs = dict(n_fft=stft_n_fft, hop_length=stft_hop_length,
                                win_length=stft_win_length, normalized=False)
        freqs = stft_n_fft // 2 + 1

        bank = torch.from_numpy(mel_filter_bank(sample_rate, stft_n_fft, num_bands))
        # as upstream: the first and last frequencies always belong to a band
        bank[0][0] = 1.0
        bank[-1, -1] = 1.0
        freqs_per_band = bank > 0
        assert freqs_per_band.any(dim=0).all()

        freq_indices = torch.arange(freqs).repeat(num_bands, 1)[freqs_per_band]
        # stereo: frequency f of channel s is row f * 2 + s
        freq_indices = (freq_indices[:, None] * 2 + torch.arange(2)).reshape(-1)
        self.register_buffer("freq_indices", freq_indices, persistent=False)
        num_freqs_per_band = freqs_per_band.sum(dim=1)
        self.register_buffer("num_bands_per_freq", freqs_per_band.sum(dim=0), persistent=False)

        dim_inputs = tuple(2 * f * self.audio_channels for f in num_freqs_per_band.tolist())
        self.band_split = BandSplit(dim, dim_inputs)
        self.mask_estimators = nn.ModuleList([MaskEstimator(dim, dim_inputs, mask_estimator_depth)])

    def forward(self, raw_audio):
        """raw_audio: (batch, 2, samples) -> vocals (batch, 2, samples)."""
        batch, channels, length = raw_audio.shape
        window = torch.hann_window(self.stft_win_length, device=raw_audio.device)

        stft = torch.stft(raw_audio.reshape(-1, length), **self.stft_kwargs, window=window,
                          return_complex=True)
        stft = torch.view_as_real(stft)  # (b s) f t c
        frames = stft.shape[-2]
        stft = stft.reshape(batch, channels, -1, frames, 2)
        stft = stft.permute(0, 2, 1, 3, 4).reshape(batch, -1, frames, 2)  # b (f s) t c

        x = stft[:, self.freq_indices]  # b f t c
        x = x.permute(0, 2, 1, 3).reshape(batch, frames, -1)  # b t (f c)
        x = self.band_split(x)  # b t bands d

        for time_transformer, freq_transformer in self.layers:
            b, t, f, d = x.shape
            x = x.transpose(1, 2).reshape(b * f, t, d)
            x = time_transformer(x)
            x = x.reshape(b, f, t, d).transpose(1, 2).reshape(b * t, f, d)
            x = freq_transformer(x)
            x = x.reshape(b, t, f, d)

        mask = self.mask_estimators[0](x)  # b t (f c)
        mask = mask.reshape(batch, frames, -1, 2).permute(0, 2, 1, 3)  # b f t c

        stft = torch.view_as_complex(stft.contiguous())
        mask = torch.view_as_complex(mask.float().contiguous()).type(stft.dtype)

        # average the masks of the frequencies shared by several bands
        index = self.freq_indices[None, :, None].expand(batch, -1, frames)
        summed = torch.zeros_like(stft).scatter_add_(1, index, mask)
        denom = self.num_bands_per_freq.repeat_interleave(channels)[:, None]
        stft = stft * (summed / denom.clamp(min=1e-8))

        stft = stft.reshape(batch, -1, channels, frames).transpose(1, 2).reshape(batch * channels, -1, frames)
        stft[:, 0] = 0.0  # no DC
        audio = torch.istft(stft, **self.stft_kwargs, window=window, return_complex=False)
        return audio.reshape(batch, channels, -1)


# --- weights and separation ---------------------------------------------------

def weights_path():
    return Path(torch.hub.get_dir()) / "checkpoints" / WEIGHTS_NAME


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def ensure_weights():
    """Downloads the weights once (about 900 MB) and checks them."""
    path = weights_path()
    if path.is_file():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    print(f"downloading the Mel-Band RoFormer weights to {path}", flush=True)
    torch.hub.download_url_to_file(WEIGHTS_URL, str(part), progress=False)
    if _sha256(part) != WEIGHTS_SHA256:
        part.unlink()
        raise RuntimeError("the downloaded Mel-Band RoFormer weights are damaged")
    os.replace(part, path)
    return path


def load_model(device):
    if not hasattr(F, "scaled_dot_product_attention"):
        raise RuntimeError("the Mel-Band RoFormer needs PyTorch 2.0 or later")
    model = MelBandRoformer(**CONFIG)
    # weights_only: the checkpoint is read as plain tensors, it cannot run code
    state = torch.load(ensure_weights(), map_location="cpu", weights_only=True)
    model.load_state_dict(state)
    return model.to(device).eval()


def _fade_window(size, fade):
    window = torch.ones(size)
    window[-fade:] = torch.linspace(1, 0, fade)
    window[:fade] = torch.linspace(0, 1, fade)
    return window


def separate_vocals(model, mix, batch_size=1, progress=None):
    """mix: (2, samples) float tensor at 44.1 kHz -> vocals, same shape (float32).
    Overlapping 8 s chunks with linear fades, as upstream demix.
    progress is called with the fraction done (0 to 1) after each batch."""
    device = next(model.parameters()).device
    mix = mix.to(device, torch.float32)
    chunk, step = CHUNK_SIZE, CHUNK_SIZE // NUM_OVERLAP
    fade = chunk // 10
    border = chunk - step
    length = mix.shape[-1]
    padded = length > 2 * border
    if padded:
        mix = F.pad(mix, (border, border), mode="reflect")
    window = _fade_window(chunk, fade).to(device)
    total = mix.shape[-1]
    result = torch.zeros_like(mix)
    counter = torch.zeros(total, device=device)

    with torch.no_grad(), torch.autocast(device_type="cuda", dtype=torch.float16,
                                         enabled=device.type == "cuda"):
        starts = list(range(0, total, step))
        for b in range(0, len(starts), batch_size):
            group = starts[b:b + batch_size]
            parts = []
            for start in group:
                part = mix[:, start:start + chunk]
                mode = "reflect" if part.shape[-1] > chunk // 2 else "constant"
                parts.append(F.pad(part, (0, chunk - part.shape[-1]), mode=mode))
            out = model(torch.stack(parts)).float()
            for j, start in enumerate(group):
                seg = min(chunk, total - start)
                w = window.clone()
                if start == 0:
                    w[:fade] = 1
                if start + step >= total:
                    w[-fade:] = 1
                result[:, start:start + seg] += out[j, :, :seg] * w[:seg]
                counter[start:start + seg] += w[:seg]
            if progress:
                if device.type == "cuda":
                    # the GPU works in the background: wait for this batch
                    torch.cuda.synchronize(device)
                progress(min(1.0, (b + batch_size) / len(starts)))

    vocals = (result / counter).nan_to_num_(0.0)
    if padded:
        vocals = vocals[:, border:-border]
    return vocals
