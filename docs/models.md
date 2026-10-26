# Model execution

## Installation and operation

The normal application install excludes heavyweight inference dependencies. From the project root, install them into the project environment when needed:

```sh
.venv/bin/python -m pip install -e ".[models]"
```

On Windows, use `.venv\Scripts\python.exe` instead of `.venv/bin/python`. No environment activation is necessary.

Refresh the workspace, open **Model predictions**, choose an Audio Pack and device, and collect the selected outputs. The first run downloads weights from Hugging Face. No model weights are bundled in this repository. Run one batch at a time. Closing the participant browser does not stop inference.

CPU is the default. CUDA requires an appropriate NVIDIA PyTorch installation; MPS requires a supported Apple machine. Whisper is substantially larger than the other models and can be slow or exceed memory on a laptop. Model errors are recorded per clip/model. Retrying a batch preserves successful predictions and computes missing combinations; configuration changes create separate results. The app does not silently substitute models or fabricate scores.

The source for the Whisper wrapper is downloaded at a fixed upstream Git revision into `.runtime/vox-profile/`; it is not installed as the upstream project's much larger dependency bundle. The optional dependency group supplies the libraries needed by that wrapper. WavLM loads its publisher's custom model code with `trust_remote_code=True`, pinned to the resolved checkpoint revision.

## Checkpoints and adapters

| Key      | Public checkpoint                                                                                       | Publisher output order      |
| -------- | ------------------------------------------------------------------------------------------------------- | --------------------------- |
| wav2vec2 | [audEERING](https://huggingface.co/audeering/wav2vec2-large-robust-12-ft-emotion-msp-dim)               | Arousal, dominance, valence |
| wavlm    | [Odyssey WavLM](https://huggingface.co/3loi/SER-Odyssey-Baseline-WavLM-Multi-Attributes)                | Arousal, dominance, valence |
| whisper  | [Whisper dimensional emotion](https://huggingface.co/tiantiaf/whisper-large-v3-msp-podcast-emotion-dim) | Arousal, valence, dominance |

`backend/app/adapters.py` follows the publishers' preprocessing and heads. All inputs are resampled to mono 16 kHz with librosa. Wav2vec2 uses its processor; WavLM applies its config mean/std and attention mask. Whisper uses the [upstream wrapper](https://github.com/tiantiaf0627/vox-profile-release/blob/85100e60844a3f324a139e24fb9225aa6d8e45d1/src/model/emotion/whisper_emotion_dim.py), with encoder/head execution written explicitly to put feature tensors and positional embeddings on the selected device instead of hardcoded CUDA. Check this path on your eventual compute machine before study collection.

Each full clip yields one named VAD triplet. Audio is never truncated or segmented. Whisper rejects clips outside its documented 3–15 second range, recording an error instead of changing the stimulus. Select clips within that range to compare all three models.

A run records the resolved checkpoint commit, upstream wrapper revision where applicable, adapter source hash, preprocessing version, device, and installed inference library versions. The cache identity includes that configuration and the original audio checksum. It does not depend on the pack name, so unchanged clips can be reused across packs. Model versions are resolved from the public repository's current main when each batch starts; a changed revision creates a new cache identity and is displayed separately in analysis. The report records the exact revisions actually used.

## Moving computation to another machine

Install this project and its optional dependencies on the university machine or Colab, copy the permitted audio and the complete `data/ratings/` CSV folder, and start a batch from the same interface, or run the already-created batch directly:

```sh
.venv/bin/python -m app.worker RUN_ID
```

Do not run the same batch ID concurrently. Run remote inference before participant collection, then return the complete updated `data/ratings/` CSV folder before restarting the collection app. The CSVs also contain session and pack metadata: do not overwrite a workspace that has collected newer participant responses. Audio checksums and configuration fingerprints preserve the identity of the results. No model weights need to be copied into Git.

Review checkpoint license terms before use. Dataset access, model training-split evidence, and clip selection remain research decisions; the software records provenance but does not certify that a clip was excluded from a checkpoint's training data.
