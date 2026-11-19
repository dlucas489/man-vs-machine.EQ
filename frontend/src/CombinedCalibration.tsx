import { useState, type ReactNode } from "react";
import { ManikinScale } from "./DimensionCalibration";
import { dimensions, type OnboardingView, type VAD } from "./types";

export function CombinedCalibration({
  onboarding, player, busy, onAction, onAnswer,
}: {
  onboarding: OnboardingView;
  player: ReactNode;
  busy: boolean;
  onAction: (action: "begin" | "continue" | "restart") => void;
  onAnswer: (scores: VAD) => void;
}) {
  const { stage, trial, combined_feedback: feedback } = onboarding;
  const [ratings, setRatings] = useState<Partial<VAD>>({});
  if (stage === "calibration_3d") {
    return (
      <>
        <p>Listen to each practice clip, then rate the valence, arousal, and dominance you hear in the speaker’s voice. Use the same 1–5 scales, including half-points.</p>
        <p>A clip passes when at least two of your three ratings are within one point of their reference scores. Exactly one point above or below counts. After you submit, you’ll see your ratings alongside the references.</p>
        <p>Pass three different clips to finish calibration. Each clip you pass stays counted, even if you miss a later one.</p>
        <button disabled={busy} onClick={() => onAction("begin")}>Begin calibration</button>
      </>
    );
  }
  if (stage === "3d_exhausted") {
    return (
      <>
        <p>You’ve heard all the clips available for this attempt. Select Restart to retry the clips you still need to pass.</p>
        <button disabled={busy} onClick={() => onAction("restart")}>Restart</button>
      </>
    );
  }
  if (stage === "3d_feedback" && feedback) {
    return (
      <>
        {dimensions.map((dimension) => {
          const { selected, reference, passed } = feedback.dimensions[dimension];
          return <ManikinScale key={dimension} dimension={dimension} selected={selected} reference={reference} passed={passed} />;
        })}
        <button disabled={busy} onClick={() => onAction("continue")}>Continue</button>
      </>
    );
  }
  const { valence, arousal, dominance } = ratings;
  const complete = valence !== undefined && arousal !== undefined && dominance !== undefined;
  const ready = trial?.playback === "ended";
  return (
    <>
      <p>Listen to the recording, then choose one rating on each scale.</p>
      {player}
      <form onSubmit={(event) => {
        event.preventDefault();
        if (ready && !busy && complete) onAnswer({ valence, arousal, dominance });
      }}>
        {dimensions.map((dimension) => (
          <ManikinScale
            key={dimension}
            dimension={dimension}
            disabled={!ready || busy}
            selected={ratings[dimension]}
            onSelect={(score) => setRatings((previous) => ({ ...previous, [dimension]: score }))}
          />
        ))}
        <button disabled={busy || !ready || !complete}>Submit ratings</button>
      </form>
    </>
  );
}
