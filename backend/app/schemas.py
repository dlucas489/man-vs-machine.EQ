"""Input shapes shared by the API and experiment services."""

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Scale(Input):
    minimum: float = 1
    maximum: float = 7
    step: float = Field(default=1, gt=0)

    @model_validator(mode="after")
    def valid_range(self):
        if self.maximum <= self.minimum:
            raise ValueError("Scale maximum must exceed minimum")
        intervals = (self.maximum - self.minimum) / self.step
        if intervals > 100 or not math.isclose(
            intervals, round(intervals), abs_tol=1e-7
        ):
            raise ValueError(
                "Choose a step that divides the scale into at most 100 intervals"
            )
        return self


class VAD(Input):
    valence: float
    arousal: float
    dominance: float


def normalize(values, scale):
    low, high = scale["minimum"], scale["maximum"]
    if any(not math.isfinite(v) or not low <= v <= high for v in values.values()):
        raise ValueError(f"Ratings must be between {low} and {high}")
    return {key: (value - low) / (high - low) for key, value in values.items()}


class PackImport(Input):
    name: str = Field(min_length=1, max_length=100)
    dataset: str = Field(min_length=1, max_length=200)
    source_root: str = ""
    archive_url: str = ""
    csv: str = Field(min_length=1)
    non_speech: bool = False
    reference_scale: Scale = Field(default_factory=Scale)
    notes: str = ""


class OnboardingPacks(Input):
    sound_check: str
    # Older clients can still copy an experiment that assigned a Speech Check pack.
    speech_check: str | None = Field(default=None, exclude=True)
    valence_1d: str
    arousal_1d: str
    dominance_1d: str
    examples: str
    calibration_3d: str


DEFAULT_INSTRUCTIONS = "Listen to each complete clip. Then rate the emotion expressed by the speaker on all three scales."


class ExperimentInput(Input):
    name: str = Field(min_length=1, max_length=100)
    pack_id: str
    onboarding_packs: OnboardingPacks | None = None
    instructions: str = DEFAULT_INSTRUCTIONS
    scale: Scale = Field(default_factory=Scale)
    order: Literal["random", "fixed"] = "random"
    input_order: Literal["random", "fixed"] = "fixed"
    max_plays: int = Field(default=1, ge=1, le=10)


class SessionInput(Input):
    experiment_id: str
    participant: str = Field(min_length=1, max_length=80)
    age: int | None = Field(default=None, strict=True, ge=0)
    sex: Literal["Male", "Female"] | None = None


class TrialInput(Input):
    position: int = Field(ge=0)


class RatingInput(TrialInput):
    values: VAD


class RunInput(Input):
    pack_id: str
    models: list[Literal["wav2vec2", "wavlm", "whisper"]] = Field(
        default_factory=lambda: ["wav2vec2", "wavlm", "whisper"], min_length=1
    )
    device: Literal["cpu", "cuda", "mps"] = "cpu"


class PackSource(Input):
    pack_id: str
    clip_ids: list[str] = Field(min_length=1)


class PackSelection(Input):
    name: str = Field(min_length=1, max_length=100)
    parent_pack_id: str | None = None
    clip_ids: list[str] = Field(default_factory=list)
    sources: list[PackSource] = Field(default_factory=list)
    non_speech: bool = False
    notes: str = ""

    @model_validator(mode="after")
    def validate_sources(self):
        if self.sources:
            if self.parent_pack_id is not None or self.clip_ids:
                raise ValueError("Provide sources or a single parent pack")
        elif not self.parent_pack_id or not self.clip_ids:
            raise ValueError("Select clips from at least one Audio Pack")
        return self


class NameInput(Input):
    name: str = Field(min_length=1, max_length=200)

    @field_validator("name", mode="before")
    @classmethod
    def trim_name(cls, value):
        return value.strip() if isinstance(value, str) else value
