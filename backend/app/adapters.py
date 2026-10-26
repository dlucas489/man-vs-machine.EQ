"""Thin adapters around the publishers' model implementations.

Sources and output orders are documented in docs/models.md. No adapter truncates
speech. Whisper uses the upstream encoder and regression heads directly so that
feature tensors follow the selected device instead of upstream's hardcoded CUDA.
"""

import importlib.util

import numpy as np

from .model_assets import VOX_REVISION, WRAPPER, installed_assets
PREPROCESSING = "mono-librosa16000-fullclip-v1"


def load_audio(path):
    import librosa

    audio, rate = librosa.load(path, sr=16000, mono=True)
    if not audio.size or not np.isfinite(audio).all():
        raise ValueError("Audio must contain finite samples")
    return audio


def load_adapter(name, repository, revision, device):
    import torch
    from transformers import AutoConfig, AutoModelForAudioClassification, Wav2Vec2Processor

    assets = installed_assets()["repositories"]

    if device == "cuda" and not torch.cuda.is_available():
        raise ValueError("CUDA is not available on this machine")
    if device == "mps" and not torch.backends.mps.is_available():
        raise ValueError("Apple MPS is not available on this machine")
    if name == "wav2vec2":
        from torch import nn
        from transformers.models.wav2vec2.modeling_wav2vec2 import (
            Wav2Vec2Model,
            Wav2Vec2PreTrainedModel,
        )

        class RegressionHead(nn.Module):
            def __init__(self, config):
                super().__init__()
                self.dense = nn.Linear(config.hidden_size, config.hidden_size)
                self.dropout = nn.Dropout(config.final_dropout)
                self.out_proj = nn.Linear(config.hidden_size, config.num_labels)

            def forward(self, features):
                return self.out_proj(
                    self.dropout(torch.tanh(self.dense(self.dropout(features))))
                )

        class EmotionModel(Wav2Vec2PreTrainedModel):
            def __init__(self, config):
                super().__init__(config)
                self.wav2vec2 = Wav2Vec2Model(config)
                self.classifier = RegressionHead(config)
                self.init_weights()

            def forward(self, input_values):
                return self.classifier(self.wav2vec2(input_values)[0].mean(dim=1))

        processor = Wav2Vec2Processor.from_pretrained(repository, local_files_only=True)
        model = (
            EmotionModel.from_pretrained(repository, local_files_only=True)
            .eval()
            .to(device)
        )

        def predict(audio):
            batch = processor(audio, sampling_rate=16000, return_tensors="pt")
            with torch.inference_mode():
                result = model(batch.input_values.to(device))[0].cpu().tolist()
            return result

    elif name == "wavlm":
        configuration = AutoConfig.from_pretrained(
            repository, trust_remote_code=True, local_files_only=True
        )
        configuration.ssl_type = assets["wavlm-backbone"]["path"]
        model = (
            AutoModelForAudioClassification.from_pretrained(
                repository,
                config=configuration,
                trust_remote_code=True,
                local_files_only=True,
            )
            .eval()
            .to(device)
        )
        if model.config.sampling_rate != 16000:
            raise ValueError("WavLM checkpoint expects an unsupported sample rate")
        labels = [model.config.id2label[index].lower() for index in range(3)]
        if labels != ["arousal", "dominance", "valence"]:
            raise ValueError(f"Unexpected WavLM output order: {labels}")

        def predict(audio):
            normalized = (audio - model.config.mean) / (model.config.std + 0.000001)
            waveform = torch.tensor(
                normalized, dtype=torch.float32, device=device
            ).unsqueeze(0)
            mask = torch.ones_like(waveform)
            with torch.inference_mode():
                result = model(waveform, mask)[0].cpu().tolist()
            return result

    else:
        source = WRAPPER
        spec = importlib.util.spec_from_file_location("vox_emotion_dim", source)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        # The pinned publisher constructor calls these classes with repository IDs.
        # Resolve those nested loads to the exact installed snapshots as well.
        class LocalFeatureExtractor:
            @staticmethod
            def from_pretrained(repository_id, **kwargs):
                name = "whisper-processor" if repository_id == "openai/whisper-tiny" else "whisper-backbone"
                return feature_extractor.from_pretrained(
                    assets[name]["path"], local_files_only=True, **kwargs
                )

        class LocalWhisperModel:
            @staticmethod
            def from_pretrained(repository_id, **kwargs):
                if repository_id != "openai/whisper-large-v3":
                    raise ValueError(f"Unexpected Whisper backbone: {repository_id}")
                return whisper_model.from_pretrained(
                    assets["whisper-backbone"]["path"], local_files_only=True, **kwargs
                )

        feature_extractor = module.AutoFeatureExtractor
        whisper_model = module.WhisperModel
        module.AutoFeatureExtractor = LocalFeatureExtractor
        module.WhisperModel = LocalWhisperModel
        model = (
            module.WhisperWrapper.from_pretrained(repository, local_files_only=True)
            .eval()
            .to(device)
        )

        def predict(audio):
            if not 3 <= len(audio) / 16000 <= 15:
                raise ValueError(
                    "Whisper requires a complete 3–15 second clip; audio was not truncated"
                )
            with torch.inference_mode():
                features = model.feature_extractor(
                    audio,
                    return_tensors="pt",
                    sampling_rate=16000,
                    max_length=15 * 16000,
                ).input_features.to(device)
                encoder = model.backbone_model.encoder
                # Match upstream forward, including its 15-second positional embeddings.
                encoder.embed_positions = torch.nn.Embedding.from_pretrained(
                    model.embed_positions[:750].to(device)
                )
                hidden = encoder(features, output_hidden_states=True).hidden_states[-1]
                projected = model.model_seq(hidden.transpose(1, 2)).transpose(1, 2)
                length = model._get_feat_extract_output_lengths(
                    torch.tensor([len(audio)])
                ).item()
                pooled = projected[:, :length].mean(dim=1)
                result = [
                    head(pooled).item()
                    for head in (
                        model.arousal_layer,
                        model.valence_layer,
                        model.dominance_layer,
                    )
                ]
            return result

    # Retain one model at a time; the closure owns its lifetime.
    return predict
