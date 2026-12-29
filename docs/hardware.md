# Physical bench integration

## Design intent

An enclosed, certified Class 1 educational optical communications system provides the optical transmitter and receiver. Use supervised laboratory procedures and keep the protective enclosure and interlocks intact. Do not substitute an unclassified laser pointer or expose a beam. Any change affecting the optical safety classification requires qualified assessment before operation.

The controller candidates are two ESP32 boards, a photodetector matched to the selected transmitter wavelength, an appropriate transimpedance receiver, and an ADC matched to the actual receiver bandwidth and voltage range. A BPW34 may be suitable in visible/near-infrared links, subject to spectral response and circuit verification. ADS1115 supports up to 860 samples/s and is appropriate only for low-rate symbol capture; choose a faster acquisition device if measurement bandwidth requires it.

**Do not purchase the optical module or finalize wiring until its datasheet, input modulation interface, certified enclosure, receiver range, and electrical compatibility are confirmed.** No laser-control firmware is included until these hardware characteristics are known.

## Connection and commissioning roadmap

1. Confirm selected equipment, laser enclosure certification and laboratory safety approval.
2. Establish a low-rate optical link and verify independently that the data actually traverses the optical channel.
3. Verify receiver voltage range, sampling and symbol synchronization on a known test sequence. Keep a shared reference between expected and measured symbol streams for BER measurement.
4. Capture aligned samples, including leading reference symbols of both bit values.
5. Import the CSV into Hardware bench. The initial calibration window establishes the receiver decision threshold and polarity; subsequent symbols are evaluated without using their reference values to set that threshold.
6. Record the test length, conditions, controller firmware version, alignment, ADC sample rate, calibration and optical system identifier in the lab notebook.
7. Compare repeated stable-channel and controlled-turbulence captures; measure temperature gradients, rather than equating fan speed or humidity alone with turbulence strength. Treat scattering and extinction separately.
8. Add live serial acquisition after the devices and transport protocol are verified. Until then, the software does not activate any emitter.

## Capture format

UTF-8 CSV with header `tx_bit,rx_voltage`; additional columns are ignored. Rows represent one synchronized transmitted bit and corresponding receiver voltage, not arbitrary ADC waveform samples. The first N rows (default 16) must contain both bit values; at least one evaluation row must follow. No absolute optical power or physical SNR is inferred from these voltages without independent calibration.

For pipeline testing only, this small synthetic example uses 8 calibration bits and 8 evaluation bits. It is **not a measurement**:

```csv
tx_bit,rx_voltage
0,0.10
1,0.91
0,0.12
1,0.87
0,0.11
1,0.92
0,0.09
1,0.89
0,0.12
1,0.88
1,0.91
0,0.08
1,0.84
0,0.11
1,0.20
0,0.09
```

Expected result: 1 erroneous data bit of 8 (12.5% BER). Imported-capture provenance is not independently verified.

## Safety and device references

- https://www.osha.gov/laser-hazards/hazards
- https://www.vishay.com/docs/81521/bpw34.pdf
- https://www.ti.com/product/ADS1115

This is a research/educational prototype, not certified optical measurement equipment.
