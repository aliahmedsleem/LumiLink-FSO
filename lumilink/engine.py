"""Reproducible educational intensity-modulation/direct-detection link model."""
from math import exp, pi, log10, expm1
from typing import Literal
import numpy as np
from pydantic import BaseModel, Field, model_validator


class LinkConfig(BaseModel):
    payload: str = Field("LumiLink optical communication", min_length=1, max_length=512)
    repetitions: int = Field(16, ge=1, le=64)
    wavelength_nm: float = Field(650, ge=400, le=1600)
    distance_m: float = Field(500, ge=1, le=5000)
    tx_power_mw: float = Field(0.5, gt=0, le=10)
    divergence_mrad: float = Field(1.0, ge=0.1, le=10)
    aperture_mm: float = Field(25, ge=1, le=200)
    attenuation_db_km: float = Field(2, ge=0, le=100)
    cn2: float = Field(1e-14, ge=0, le=1e-12)
    fading: Literal['lognormal', 'gamma-gamma', 'none'] = 'lognormal'
    noise_nw: float = Field(100, gt=0, le=100000)
    block_bits: int = Field(64, ge=7, le=512)
    coding: Literal['hamming', 'none'] = 'hamming'
    seed: int = Field(42, ge=0, le=4294967295)

    @model_validator(mode='after')
    def limit_size(self):
        if len(self.payload.encode('utf-8')) * self.repetitions > 32768:
            raise ValueError('Encoded payload exceeds 32 KiB. Reduce repetitions.')
        return self


def hamming_encode(bits):
    x = np.asarray(bits, dtype=np.uint8).reshape(-1, 4)
    a, b, c, d = x.T
    return np.stack((a ^ b ^ d, a ^ c ^ d, a, b ^ c ^ d, b, c, d), axis=1).ravel()


def hamming_decode(bits):
    x = np.asarray(bits, dtype=np.uint8).reshape(-1, 7).copy()
    a, b, c, d, e, f, g = x.T
    syndrome = (a ^ c ^ e ^ g) + 2 * (b ^ c ^ f ^ g) + 4 * (d ^ e ^ f ^ g)
    rows = np.flatnonzero(syndrome)
    x[rows, syndrome[rows] - 1] ^= 1
    return x[:, [2, 4, 5, 6]].ravel(), int(len(rows))


def link_budget(c):
    k = 2 * pi / (c.wavelength_nm * 1e-9)
    rytov = 1.23 * c.cn2 * k ** (7 / 6) * c.distance_m ** (11 / 6)
    radius = max(c.distance_m * c.divergence_mrad * 1e-3, 1e-6)
    aperture = c.aperture_mm * 0.0005
    capture = -expm1(-2 * (aperture / radius) ** 2)
    loss = c.attenuation_db_km * c.distance_m / 1000
    nominal_nw = c.tx_power_mw * 1e6 * capture * 10 ** (-loss / 10)
    return rytov, capture, loss, nominal_nw


def fading_samples(c, rytov, count, rng):
    if c.fading == 'none' or rytov < 1e-10:
        return np.ones(count)
    if c.fading == 'lognormal':
        # Weak-turbulence approximation: log-irradiance variance = Rytov variance.
        variance = min(rytov, 100.0)
        return rng.lognormal(-variance / 2, variance ** .5, count)
    # Plane-wave Gamma-Gamma parameters, expressed through Rytov variance.
    alpha = 1 / expm1(.49 * rytov / (1 + 1.11 * rytov ** (6 / 5)) ** (7 / 6))
    beta = 1 / expm1(.51 * rytov / (1 + .69 * rytov ** (6 / 5)) ** (5 / 6))
    return rng.gamma(alpha, 1 / alpha, count) * rng.gamma(beta, 1 / beta, count)


def ber(est, ref):
    errors = int(np.count_nonzero(est != ref))
    return errors / len(ref), errors


def simulate(c: LinkConfig):
    rng = np.random.default_rng(c.seed)
    original = np.unpackbits(np.frombuffer(c.payload.encode('utf-8') * c.repetitions, dtype=np.uint8))
    transmitted = hamming_encode(original) if c.coding == 'hamming' else original.copy()
    rytov, capture, loss, nominal = link_budget(c)
    blocks = (len(transmitted) + c.block_bits - 1) // c.block_bits
    gains = fading_samples(c, rytov, blocks, rng)
    gain = np.repeat(gains, c.block_bits)[:len(transmitted)]
    clean = transmitted * nominal * gain
    received = clean + rng.normal(0, c.noise_nw, len(clean))
    # Eight known pilot symbols (four off/four on) per coherence block.
    pilot_off = rng.normal(0, c.noise_nw, (blocks, 4)).mean(axis=1)
    pilot_on = nominal * gains + rng.normal(0, c.noise_nw, (blocks, 4)).mean(axis=1)
    threshold = np.repeat((pilot_on + pilot_off) / 2, c.block_bits)[:len(clean)]
    fixed = (received >= nominal / 2).astype(np.uint8)
    adaptive = (received >= threshold).astype(np.uint8)
    base_ber, base_errors = ber(fixed, transmitted)
    adapt_ber, adapt_errors = ber(adaptive, transmitted)
    if c.coding == 'hamming':
        decoded, corrected = hamming_decode(adaptive)
        fixed_decoded, _ = hamming_decode(fixed)
    else:
        decoded, fixed_decoded, corrected = adaptive, fixed, 0
    final_ber, final_errors = ber(decoded, original)
    fixed_payload_ber, _ = ber(fixed_decoded, original)
    preview = np.packbits(decoded).tobytes()[:len(c.payload.encode('utf-8'))].decode('utf-8', errors='replace')
    snr_db = 10 * log10(max(float(np.mean(clean ** 2)) / c.noise_nw ** 2, 1e-300))
    scintillation = float(np.var(gains) / max(float(np.mean(gains)) ** 2, 1e-300))
    warnings = []
    if c.fading == 'lognormal' and rytov > 0.3:
        warnings.append('Log-normal is a weak-turbulence approximation; use Gamma-Gamma for stronger turbulence.')
    if c.fading == 'lognormal' and rytov > 100:
        warnings.append('Log-variance is capped at 100 for numerical stability; this regime is outside model validity.')
    if blocks < 10:
        warnings.append('Few fading blocks; increase repetitions for more representative fading statistics.')
    if final_errors == 0:
        warnings.append('Zero observed payload errors does not prove a zero underlying BER.')
    n = min(128, len(transmitted))
    return {'source': 'simulation', 'config': c.model_dump(), 'metrics': {
        'fixed_ber': base_ber, 'adaptive_ber': adapt_ber, 'payload_ber': final_ber, 'fixed_payload_ber': fixed_payload_ber,
        'fixed_errors': base_errors, 'adaptive_errors': adapt_errors, 'payload_errors': final_errors,
        'payload_bits': len(original), 'channel_bits': len(transmitted), 'pilot_bits': blocks * 8,
        'snr_db': snr_db, 'nominal_on_power_nw': nominal, 'average_received_on_nw': float(np.mean(gains) * nominal),
        'rytov_variance': rytov, 'scintillation_index': scintillation, 'geometric_capture': capture,
        'atmospheric_loss_db': loss, 'nonzero_syndromes': corrected,
        'payload_match': bool(np.array_equal(original, decoded)), 'effective_code_rate': len(original) / (len(transmitted) + blocks * 8),
    }, 'received_preview': preview, 'warnings': warnings, 'waveform': {
        'tx': transmitted[:n].tolist(), 'rx_nw': received[:n].tolist(), 'threshold_nw': threshold[:n].tolist(),
        'detected': adaptive[:n].tolist(), 'gain': gain[:n].tolist(), 'fixed_threshold_nw': nominal / 2,
    }}
