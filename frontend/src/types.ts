export const dimensions = ["valence", "arousal", "dominance"] as const;
export type Dimension = (typeof dimensions)[number];
export type VAD = Record<Dimension, number>;
type CalibrationFeedback = {
  selected: number;
  reference: number;
  lower: number;
  upper: number;
  passed: boolean;
  margin: number;
};
export type Scale = { minimum: number; maximum: number; step: number };
export type PackItem = {
  sha256?: string | null;
  clip_id: string;
  reference_id?: string;
  contains_beep?: boolean;
  source_id: string;
};
export type Preparation = {
  status: "ready" | "processing" | "failed" | "unprepared" | "skipped";
  completed: number;
  total: number;
  run_id?: string;
  error?: string;
};
export type Pack = {
  id: string;
  name: string;
  dataset: string;
  notes: string;
  created_at: string;
  non_speech?: boolean;
  items: PackItem[];
  preparation: Preparation;
};
type ReferenceScore = { raw: VAD; normalized: VAD };
export type Clip = {
  id: string;
  name?: string;
  source_id: string;
  duration: number;
  contains_beep?: boolean;
  reference: (ReferenceScore & { annotators?: Record<string, ReferenceScore> }) | null;
};
export type PackDetail = Pack & { clips: Clip[] };
type StudyClip = Clip & { reference: NonNullable<Clip["reference"]> };
export type OnboardingRole =
  | "sound_check"
  | "speech_check"
  | "valence_1d"
  | "arousal_1d"
  | "dominance_1d"
  | "examples"
  | "calibration_3d";

export type Experiment = {
  onboarding_packs?: Record<OnboardingRole, string>;
  id: string;
  name: string;
  pack_id: string;
  instructions: string;
  scale: Scale;
  order: "random" | "fixed";
  input_order?: "random" | "fixed";
  max_plays: number;
  status: "open" | "closed";
  created_at: string;
  closed_at: string | null;
};
export type SessionRecord = {
  id: string;
  participant: string;
  age?: number | null;
  sex?: "Male" | "Female" | null;
  csv_rater_id?: string;
  experiment_id: string;
  position: number;
  order: string[];
  dimension_order?: Dimension[];
  dimension_orders?: Dimension[][];
  completed_at: string | null;
};
export type OnboardingView = {
  stage:
    | "welcome"
    | "sound_check"
    | "sound_exhausted"
    | "speech_check"
    | "speech_trials"
    | "speech_exhausted"
    | "equipment_confirmed"
    | "sam_intro"
    | "valence_1d"
    | "arousal_1d"
    | "dominance_1d"
    | "1d_practice"
    | "1d_feedback"
    | "1d_exhausted"
    | "examples_intro"
    | "examples"
    | "calibration_3d"
    | "3d_practice"
    | "3d_feedback"
    | "3d_exhausted"
    | "collection_intro";
  version: number;
  correct: number;
  preview_url?: string;
  dimension?: Dimension;
  example?: {
    number: number;
    total: number;
    reference_scores: VAD;
  };
  demonstrations?: {
    label: "high" | "low" | "example";
    reference_score: number;
    audio_url: string;
    playback: "ready" | "playing" | "ended";
  }[];
  reference_score?: number;
  feedback?: CalibrationFeedback;
  combined_feedback?: {
    passed: boolean;
    dimensions: Record<Dimension, CalibrationFeedback>;
  };
  trial?: {
    audio_url: string;
    playback: "ready" | "playing" | "ended";
    window_seconds?: number;
  };
  last_correct?: boolean;
};
export type SessionView = {
  onboarding?: OnboardingView;
  id: string;
  participant: string;
  position: number;
  total: number;
  completed_at: string | null;
  dimension_order: Dimension[];
  experiment: Pick<
    Experiment,
    "id" | "name" | "instructions" | "scale" | "order" | "max_plays"
  > & { has_onboarding: boolean };
  clip: null | {
    id: string;
    duration: number;
    playback: { plays: number; ended: boolean };
  };
};
export type Run = {
  id: string;
  pack_id: string;
  models: string[];
  status: string;
  created_at: string;
  results: { model: string; clip_id: string; cached: boolean }[];
  errors: { model?: string; clip_id?: string; error: string }[];
  checkpoints: Record<string, unknown>;
};
export type Catalog = {
  packs: Pack[];
  experiments: Experiment[];
  sessions: SessionRecord[];
  runs: Run[];
  inference: {
    installed: boolean;
    models: Record<string, { repository: string; order: string[] }>;
  };
};
export type Row = VAD & {
  kind: string;
  rater: string;
  label: string;
  record_id: string;
  clip_id: string;
  source_id: string;
  outside_unit_interval?: boolean;
  reference_valence: number;
  reference_arousal: number;
  reference_dominance: number;
  raw_valence: number;
  raw_arousal: number;
  raw_dominance: number;
};
export type Metric = {
  kind: string;
  rater: string;
  label: string;
  dimension: string;
  n: number;
  expected: number;
  mae: number;
  ccc: number | null;
};
export type Analysis = {
  available_raters: { kind: string; rater: string; label: string }[];
  sessions: Record<string, SessionRecord>;
  experiment: Experiment;
  pack: Pack & { clips: StudyClip[] };
  rows: Row[];
  metrics: Metric[];
};
