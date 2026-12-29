# LumiLink FSO Lab

**Laser Signal Transmission and Processing in Free-Space Optical (FSO) Communication Systems under Atmospheric Turbulence**

LumiLink is an English-language, responsive research workstation for investigating optical wireless communication. Version 0.1.0 provides a numerical experiment engine and a physical-data analysis foundation. It runs locally; no external service or API key is required.

## Quick start (Windows PowerShell)

```powershell
git clone https://github.com/aliahmedsleem/LumiLink-FSO.git
cd LumiLink-FSO
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn lumilink.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. API documentation is at http://127.0.0.1:8000/docs.

## Ubuntu / Linux

```bash
git clone https://github.com/aliahmedsleem/LumiLink-FSO.git
cd LumiLink-FSO
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn lumilink.main:app --host 127.0.0.1 --port 8000
```

Stop the server with Ctrl+C. The local workstation deliberately binds to loopback; authentication and remote deployment are not part of this release.

## Laboratory modules

| Module | Function |
| --- | --- |
| Overview | Research workflow, engine status and recent experiments |
| Transmission lab | OOK link simulation, log-normal or Gamma-Gamma fading, additive Gaussian receiver noise, fixed and pilot-adaptive thresholds, optional Hamming (7,4) decoding |
| Parameter sweep | Compare distance, attenuation, turbulence parameter or noise with the other parameters fixed; export CSV/JSON |
| Experiments | SQLite persistence, inspect, export or explicitly delete runs |
| Hardware bench | Enumerate serial ports and analyze user-imported aligned symbol voltage samples |
| Methodology | Scientific model assumptions, evaluation definitions and limitations |

The simulation exports empirical channel BER, decoded payload BER, SNR, geometric coupling, simulated optical power, Rytov variance, scintillation index, coding/pilot overhead and a waveform preview. An experiment's seed and full configuration are retained. Sweeps are exported directly, not automatically stored in history.

## Research method

The model represents a scalar, centered Gaussian-beam IM/DD link. It uses the plane-wave Rytov variance, a simplified Gaussian aperture capture fraction, attenuation in dB/km and statistically independent coherence blocks. Log-normal fading is intended for weak turbulence. Gamma-Gamma is an alternative point-receiver model; aperture averaging, beam wander, near-field beam waist, synchronization, shot noise, and hardware transfer functions are not modeled.

Eight noisy pilot symbols (four on and four off) per block estimate the adaptive threshold. Hamming (7,4) offers single-error correction per codeword; its nonzero syndromes count attempted corrections, not guaranteed correct recoveries. Channel and payload BER denominators differ. The received bit plot shows coded data, not the decoded payload, and the displayed signal preview excludes pilot symbols. Zero observed errors is not proof of perfect reliability. Parameter sweeps use a shared seed and equal spacing by input row in their plot; for publication-grade statistics, repeat over multiple independent seeds.

References:
- M. A. Al-Habash, L. C. Andrews and R. L. Phillips, “Mathematical model for the irradiance probability density function of a laser beam propagating through turbulent media,” *Optical Engineering*, 40(8), 1554–1562 (2001), DOI: 10.1117/1.1386641.
- L. C. Andrews and R. L. Phillips, *Laser Beam Propagation through Random Media*, 2nd ed., SPIE Press, 2005.
- [OSHA Laser Hazards](https://www.osha.gov/laser-hazards/hazards).

## Physical bench

This release does **not** claim to have a connected, commissioned optical device. Serial discovery is passive. Capture import performs real analysis of supplied samples, which must already be synchronized to transmitted bits. No fake live hardware or automatically generated measurement is substituted. See [hardware commissioning](docs/hardware.md) for the physical-phase plan and CSV format.

## Testing

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Linux: use `.venv/bin/python` instead. The tests cover deterministic runs, error-correction, link budget, domain validation, sweeps, history, exports and imported capture processing.

## Repository layout

```
lumilink/   Numerical model and FastAPI server
web/        Responsive HTML, CSS, JS and scientific plots
docs/       Hardware integration and measurement plan
tests/      Automated unit and API tests
data/       Runtime SQLite store (not tracked)
```

Set `LUMILINK_DB` to override the default `data/experiments.sqlite3` location.
