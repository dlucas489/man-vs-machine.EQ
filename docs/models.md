# Model execution

## Installation and operation

From the project root, run:

```sh
npm run install
npm run app
```

Installation downloads all three checkpoints, the WavLM and Whisper backbones, processor configuration, and the pinned Whisper implementation before the app starts. No environment activation or separate inference dependency command is necessary. The terminal streams package logs and byte-based model download percentages, reports cached files, and stops on errors. Repeating installation resumes interrupted downloads and reuses completed files. `npm install` performs the same model setup through npm's install lifecycle.

Model weights are stored in the standard Hugging Face cache, outside version control. `HF_HOME` or `HF_HUB_CACHE` can relocate that cache. `.runtime/models/manifest.json` records the exact installed snapshots and expected file sizes. Startup validates those files locally. Prediction batches load the installed snapshots, including publisher code and nested backbones, without resolving a newer remote revision or downloading weights. To update checkpoints, delete the manifest and rerun installation while online. Changing the cache or runtime directory requires installation to prepare that location.

In **Setup**, create an Audio Pack from new audio or an existing clip selection. Pack preparation automatically collects audEERING, Odyssey, and Whisper scores on CPU. It reuses saved scores and computes missing clip/model combinations, showing progress or a retry action in Setup. A pack must have all three model scores for every clip before an experiment can open. Only one prediction batch runs at a time; leaving the browser does not stop preparation.

CPU is the default and no GPU is required. Automatic macOS setup requires Apple Silicon because current PyTorch versions do not publish Intel macOS wheels; unsupported platforms receive a setup error. Fresh Linux and Windows installations use CPU PyTorch wheels; macOS wheels support CPU and MPS on compatible machines. An existing PyTorch installation is preserved. CUDA requires an appropriate NVIDIA PyTorch installation; MPS requires a supported Apple machine. These platforms do not have identical memory or performance: Whisper is substantially larger than the other models and can be slow or exceed memory on a laptop. Setup downloads files without loading model weights into RAM. Model errors are recorded per clip/model. Retrying preparation preserves successful predictions and computes missing combinations. The lower-level run API also supports device selection and configuration-specific batches. The app does not silently substitute models or fabricate scores.

The Whisper wrapper is downloaded at a fixed upstream Git revision and verified against its expected SHA-256 in `.runtime/vox-profile/`; it is not installed as the upstream project's much larger dependency bundle. WavLM loads its publisher's custom model code with `trust_remote_code=True` from the installed snapshot. Setup downloads one PyTorch weight format per repository rather than duplicate TensorFlow, ONNX, or alternate PyTorch formats.

## Checkpoints and adapters

| Key      | Public checkpoint                                                                                       | Publisher output order      |
| -------- | ------------------------------------------------------------------------------------------------------- | --------------------------- |
| wav2vec2 | [audEERING](https://huggingface.co/audeering/wav2vec2-large-robust-12-ft-emotion-msp-dim)               | Arousal, dominance, valence |
| wavlm    | [Odyssey WavLM](https://huggingface.co/3loi/SER-Odyssey-Baseline-WavLM-Multi-Attributes)                | Arousal, dominance, valence |
| whisper  | [Whisper dimensional emotion](https://huggingface.co/tiantiaf/whisper-large-v3-msp-podcast-emotion-dim) | Arousal, valence, dominance |

`backend/app/adapters.py` follows the publishers' preprocessing and heads. All inputs are resampled to mono 16 kHz with librosa. Wav2vec2 uses its processor; WavLM applies its config mean/std and attention mask. Whisper uses the [upstream wrapper](https://github.com/tiantiaf0627/vox-profile-release/blob/85100e60844a3f324a139e24fb9225aa6d8e45d1/src/model/emotion/whisper_emotion_dim.py), with encoder/head execution written explicitly to put feature tensors and positional embeddings on the selected device instead of hardcoded CUDA. Check this path on your eventual compute machine before study collection.

Each full clip yields one named VAD triplet. Audio is never truncated or segmented. Whisper rejects clips outside its documented 3–15 second range, recording an error instead of changing the stimulus. Select clips within that range to compare all three models.

A run records the resolved checkpoint commit, upstream wrapper revision where applicable, adapter source hash, preprocessing version, device, and installed inference library versions. The cache identity includes that configuration and the original audio checksum. It does not depend on the pack name, so unchanged clips can be reused across packs. Installation resolves the public repositories' main branches once, then pins new computations to those installed checkpoint and backbone revisions. Pack preparation reuses the latest saved finite triplet for each recording/model, including outputs from earlier installed configurations. Updating the installation changes the identity of newly computed outputs; it does not replace scores reused by a prepared pack. Opening an experiment freezes its selected prediction records, and its comparisons continue to use those records. The stored provenance records the exact revisions used.

## Moving computation to another machine

Run the complete installation on the university machine or Colab, copy the permitted audio and the complete `data/ratings/` CSV folder, and prepare the pack from Setup. For a batch already created through the API, the worker can also run directly:

```sh
.venv/bin/python -m app.worker RUN_ID
```

Do not run the same batch ID concurrently. Run remote inference before participant collection, then return the complete updated `data/ratings/` CSV folder before restarting the collection app. The CSVs also contain session and pack metadata: do not overwrite a workspace that has collected newer participant responses. Audio checksums and configuration fingerprints preserve the identity of the results. No model weights need to be copied into Git.

Review checkpoint license terms before use. Dataset access, model training-split evidence, and clip selection remain research decisions; the software records provenance but does not certify that a clip was excluded from a checkpoint's training data.
