# Demo Audio Pack 1

Ten complete LibriSpeech speech recordings for demonstrating the application while the study corpus is unavailable.

**The VAD reference ratings are arbitrary illustrative values. They are not emotion annotations supplied by LibriSpeech, expert ratings, or evidence of model accuracy. Use this pack only for demonstration, with sandbox sessions.**

## Use

The completed **DEMO-01** session and all ten responses are included, with the stable master-table identity **D01**. To try the flow again, create another sandbox session for **Demo Experiment 1 — sandbox**; it receives **D02** (or the next unused demo identity). The default is one listen, three 1–7 SAM ratings, and submit/next. Sandbox responses are excluded from metrics until explicitly included in Review ratings.

The model runner accepts all ten complete clips. They are mono PCM16 WAV at 16 kHz, 3.37–6.30 seconds each, and 46.355 seconds total. No audio is truncated or split.

## Source and attribution

- Dataset: [LibriSpeech dev-clean](https://www.openslr.org/12/), prepared by Vassil Panayotov, Guoguo Chen, Daniel Povey, and Sanjeev Khudanpur; recordings originate from LibriVox audiobooks.
- License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/).
- Download: https://www.openslr.org/resources/12/dev-clean.tar.gz
- Modification: complete original FLAC recordings were decoded to PCM16 WAV; sample rate and channel count were preserved.
- Original archive paths and checksums of the included WAV files are retained in the individual clip records.

## Included clips

| LibriSpeech ID   | Duration (seconds) |
| ---------------- | -----------------: |
| 2277-149896-0026 |              4.920 |
| 2277-149896-0005 |              5.600 |
| 2277-149896-0006 |              4.970 |
| 2277-149896-0018 |              4.545 |
| 2277-149896-0034 |              4.005 |
| 2277-149896-0021 |              3.370 |
| 2277-149896-0015 |              3.675 |
| 2277-149896-0027 |              3.595 |
| 2277-149896-0007 |              5.375 |
| 2277-149896-0030 |              6.300 |

## Saved records

- Audio Pack: `pack-101c095ce07c`
- Experiment: `experiment-4032a61fc22f`

All scores and metadata are saved directly in `data/ratings/master.csv` and the ten `data/ratings/clips/*.csv` files. Illustrative reference rows are explicitly marked `annotation_kind [str] = illustrative_demo`. Model predictions contain actual model outputs and are independent of these reference values. Neither the included clips nor the illustrative references should enter the eventual MSP-Podcast experiment.

## Verified model outputs

All three models completed this pack locally on a 16 GB Apple computer using the CPU, one model at a time: ten triplets per model, 30 total, without inference errors. The saved model run records the exact checkpoints, library versions, preprocessing, and device. The included outputs are real model predictions; comparisons against the illustrative references demonstrate the calculations rather than establish emotion-recognition accuracy.

The first run downloads model weights into the persistent Hugging Face cache outside this repository. Subsequent matching runs reuse the saved predictions; a new audio pack can reuse unchanged audio/model combinations too. The basic setup intentionally excludes model dependencies and weights; model installation is documented in `docs/models.md`.
