# OpenCL viability, analytic and Monte Carlo

2026-12-24. Phase 8, continued.

**Since this was written:** the user chose OpenCL only, and the app now uses it for Monte Carlo grain and for the whole analytic render. See `docs/decisions.md`. "App now" means the app before that.

**OpenCL is viable for both kinds of grain, and faster than what the app has now.** A working prototype draws the same pictures as the app. The one thing not shown is that it runs well on a real AMD or Intel graphics card, because this computer has none switched on.

| Portra 400, RTX 3090, Ryzen 9800X3D | App now | OpenCL | Times faster |
|---|---|---|---|
| Analytic, scale 0.5 (10 MP), exposure to scan | 1.20 s | 0.17 s | 7 |
| Analytic, scale 1 (40 MP), exposure to scan | 5.0 s | 0.65 s | 8 |
| Monte Carlo, 2048 × 2048 of a photo, usual setting | 14.4 s | 4.8 s | 3 |
| Monte Carlo, same, "faster" setting | 6.8 s | 4.8 s | 1.4 |
| Monte Carlo, whole 40 MP photo | 2 min 24 s (earlier figure) | 53 s | 2.7 |

"Exposure to scan" leaves out decoding, lens correction and saving, which stay on the CPU. An export still needs about 2.3 s to decode and 0.3 s to save, so a 40 MP analytic export gains less than the table suggests. Timings vary by 10 to 20% between runs, since the card also drives the desktop.

## Is it the same picture?

**Analytic: yes.** On a 40 MP photo the mean difference is 0.0000002 of the range, and the worst value is 0.0002 off, far less than one step of an 8-bit picture. Same seed, same grain. Ektar 100, Gold 200 and Vision3 500T match as closely at scale 0.25.

**Monte Carlo: as close as CUDA is.** For five film and developer pairs, on patches with eight stops of grey, CUDA and OpenCL differ from the CPU by the same amount: about 0.0001 to 0.0004 of the grain's strength on average.

**A better way to draw random numbers.** The app's "faster Monte Carlo grain" uses the first 23 bits of each random number, which moves a few grains. Using the first 32 bits is as fast, and practically nothing moves. On the photo, 0.00015% of values change by more than a hundredth, against 0.0028% with the present faster setting.

This also works in today's CUDA kernels, by changing one line: 6.7 s instead of 14 to 18 s, and no value more than 0.002 off the usual setting. The faster setting could then be the normal one, and the preference could go.

## How the analytic time is spent (40 MP)

| Step | OpenCL |
|---|---|
| Copy to the card | 45 ms |
| Exposure | 34 ms |
| Halation and MTF | 132 ms |
| Inhibitors | 135 ms |
| Development and grain | 158 ms |
| Dyes and scan | 93 ms |
| Copy back | 62 ms |

It uses at most 2.7 GB on the card at 40 MP and 0.7 GB at scale 0.5. Nothing has been tuned. A scan edit would only repeat the last two rows, if the developed film stays on the card.

## Other makers' cards

- **Second compiler:** the same code also runs through Intel's OpenCL for processors, with the same pictures. So it doesn't depend on NVIDIA's compiler. That says little about drivers for AMD and Intel graphics cards.
- **On the processor it was also faster than the app's own loops:** 0.16 s against 0.38 s for the analytic render at scale 0.25. That needs a 316 MB package from Intel, so it is a curiosity, not a plan.
- **Double precision isn't needed.** Some Intel graphics don't have it ([Intel forum](https://community.intel.com/t5/GPU-Compute-Software/Iris-Xe-Graphics-can-t-compute-double-precision-floating-point/m-p/1281976)). The analytic kernels never use it, and Monte Carlo grain without it matched as well. That mode was only tried for grains at random places, not for clumps. The B&W grain formula, the step most in doubt, is right in single precision to 0.000001 of density over 20 stops.
- **Drivers are the real risk.** In June 2026 darktable 5.6 switched OpenCL off for AMD's "AMD-APP" driver "because leading to problems regularly" ([pixls.us](https://discuss.pixls.us/t/opencl-gpu-acceleration-disabled-in-5-6-0/58805)). It had blocked Intel's Windows driver too, and planned to allow it again in 5.6 ([pixls.us](https://discuss.pixls.us/t/opencl-not-working-on-win11-with-intel-graphics/56659)). These are forum posts, one of them about a Radeon RX 560. The app would need a self-test when it starts, and the CPU to fall back on.
- **Slow cards need shorter launches.** Windows resets a card that is busy for 2 s. The sizes used here suit an RTX 3090 and would have to follow the card's measured speed.

## OpenCL or CUDA

| | CUDA now (numba-cuda) | OpenCL (PyOpenCL) |
|---|---|---|
| Cards | NVIDIA | NVIDIA; AMD and Intel in principle |
| Installed size | 467 MB of CUDA packages | 2.3 MB; the driver brings the rest |
| Upkeep | Maintenance mode, runs with NumPy 2.5 only through a workaround | Current release, no workaround needed |
| Code | Python, shares the random number functions with the CPU | A second language, which has to be kept equal to the CPU code by tests |
| Speed here | 1 | 1 to 1.6 times faster for Monte Carlo in the same precision |

The earlier report ranked PyOpenCL third, behind wgpu-py for all makers' cards. The tests change that. OpenCL has the 64-bit whole numbers that the grain needs, and the Fourier transform took about 50 lines. wgpu-py was not tried.

## What the prototype leaves out

The analytic part covers scans of colour negative film with halation, MTF, inhibitors and masks. Still to port:

- slide film and cross-processing
- B&W film: its variance tables, and large clumps placed one by one
- prints on paper, the largest piece
- infrared, automatic balance, scan blur and sharpening
- strips for cards with little memory, cancelling, progress, and falling back to the CPU

Monte Carlo is a full stand-in for `gpu.render_layer`. It needs cancelling, sharing between threads and falling back, which the CUDA version has.

## Recommendation

1. **Now: use 32-bit random numbers in the CUDA kernels.** One line, twice as fast for colour film, no visible change.
2. **Next: test the prototype on an AMD or Intel graphics card.** The Ryzen 9800X3D has small AMD graphics built in, which seem to be switched off in the BIOS. Switching them on would give a first AMD test. It says something about AMD's driver, not about speed.
3. **If that works: move Monte Carlo to OpenCL and drop CUDA.** The kernels exist, the install shrinks by about 465 MB and the NumPy workaround goes.
4. **Then port the analytic render, colour negative first.** Anything not ported stays on the CPU, which also remains the reference in the tests.

If only NVIDIA cards ever matter, step 3 still pays off through size and upkeep. Step 4 is worth it for previews: a film edit at 0.5 would go from about 1.2 s to 0.2 s, fast enough to follow a slider.

## Run it again

The scripts are in the git history: `git checkout 41ac73e -- tools/opencl_prototype` brings them back.

PyOpenCL is not in the app's environment. Install it in a folder of its own with `pip install --target`, and put that folder and `src` on `PYTHONPATH`.

```
python tools/opencl_prototype/compare_analytic.py picture.RAF 0.5 portra-400-style NVIDIA
python tools/opencl_prototype/compare_mc.py 192 NVIDIA
python tools/opencl_prototype/photo_mc.py picture.RAF cuda,cuda-fast,opencl,opencl-32 2048
python tools/opencl_prototype/check_silver.py
```

For another card, use part of its name in place of `NVIDIA` (`check_silver.py` and `photo_mc.py` have it written in).
`compare_mc.py` and `photo_mc.py` compare with CUDA, so they need an NVIDIA card too. On a computer without one, `compare_analytic.py` is the test to run.
