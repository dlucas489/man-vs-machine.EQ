import { useEffect, useRef, useState, type ReactNode } from "react";
import { dimensions, type Dimension, type OnboardingView } from "./types";
import "./calibration.css";

const scores = [1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5];
const dimensionInfo = {
  valence: {
    name: "Valence", low: "Unpleasant", high: "Pleasant",
    explanation: "Valence describes how unpleasant or pleasant the speaker sounds. Someone can sound quietly pleased. That’s high valence, even when their voice has little energy.",
  },
  arousal: {
    name: "Arousal", low: "Calm", high: "Activated",
    explanation: "Arousal describes how calm or energized the speaker sounds. An angry speaker and an excited speaker can both sound highly energized.",
  },
  dominance: {
    name: "Dominance", low: "Submissive", high: "In control",
    explanation: "Dominance describes how submissive or in control the speaker sounds. Someone can speak softly and still sound firmly in control.",
  },
};

export function ManikinScale({
  dimension, selected, reference, passed, onSelect, disabled,
}: {
  dimension: Dimension;
  selected?: number;
  reference?: number;
  passed?: boolean;
  onSelect?: (score: number) => void;
  disabled?: boolean;
}) {
  const { name, low, high } = dimensionInfo[dimension];
  return (
    <fieldset className="rating-scale calibration-scale" disabled={disabled} data-feedback={passed !== undefined || undefined}>
      <legend>{name}</legend>
      <div className="calibration-figures" aria-hidden="true">
        {[1, 2, 3, 4, 5].map((level) => (
          <img
            key={level}
            style={{ gridColumn: level * 2 - 1 }}
            src={`/sam/${name}-${level}.svg`}
            alt=""
          />
        ))}
      </div>
      <div className={onSelect ? "calibration-values rating-choices" : "calibration-values"}>
        {scores.map((score) => {
          if (onSelect) {
            return (
              <label key={score}>
                <input
                  type="radio"
                  name={dimension}
                  value={score}
                  checked={selected === score}
                  onChange={() => onSelect(score)}
                  required
                />
                <span>{score}</span>
              </label>
            );
          }
          const result = selected === score && passed !== undefined;
          return (
            <span
              key={score}
              className="calibration-tick"
              data-reference={score === reference || undefined}
              data-result={result ? (passed ? "pass" : "miss") : undefined}
            >
              {score}
              {score === reference && <span className="sr-only">, reference</span>}
              {result && <>
                <span className="sr-only">, your rating, {passed ? "within range" : "outside the range"}</span>
                <span className="calibration-choice-mark" aria-hidden="true">{passed ? "✓" : "×"}</span>
              </>}
            </span>
          );
        })}
      </div>
      {reference !== undefined && (
        <div className="calibration-marker-row" aria-hidden="true">
          <span style={{ gridColumn: scores.indexOf(reference) + 1 }} data-score={reference}>Reference</span>
        </div>
      )}
      <div className="anchors"><span>{low}</span><span>{high}</span></div>
    </fieldset>
  );
}

export function SamIntroduction() {
  return (
    <>
      <p>These drawings make up the Self-Assessment Manikin (SAM), a standardized picture scale for describing emotion.</p>
      <figure className="sam-introduction">
        {dimensions.map((dimension) => <ManikinScale key={dimension} dimension={dimension} />)}
        <figcaption>Figure 1. The three SAM scales.</figcaption>
      </figure>
      <p>You’ll use these scales to rate the valence, arousal, and dominance you hear in the speaker’s voice. Choose a score from 1 to 5 on each scale. Half-points fall between two drawings.</p>
    </>
  );
}

type Demonstration = NonNullable<OnboardingView["demonstrations"]>[number];

function WorkedExample({
  demo, name, disabled, onPlay, onEnded, onInterrupt,
}: {
  demo: Demonstration;
  name: string;
  disabled: boolean;
  onPlay: (player: HTMLAudioElement) => void;
  onEnded: () => void;
  onInterrupt: (reason: string) => void;
}) {
  const audio = useRef<HTMLAudioElement>(null);
  useEffect(() => {
    const player = audio.current;
    return () => player?.pause();
  }, []);
  const playing = demo.playback === "playing";
  const verb = demo.playback === "ended" ? "Replay" : "Play";
  const audioName = demo.label === "example" ? name.toLowerCase() : `${name.toLowerCase()} example`;
  return (
    <div className="worked-example">
      <div>
        <h2>{name}</h2>
        <span>Reference score <strong>{demo.reference_score}</strong></span>
      </div>
      <audio
        ref={audio}
        src={demo.audio_url}
        preload="auto"
        onEnded={onEnded}
        onPause={(event) => {
          if (playing && event.currentTarget.isConnected && !event.currentTarget.ended) {
            onInterrupt("Audio playback was interrupted.");
          }
        }}
        onError={() => onInterrupt("The worked example could not be played.")}
      />
      <button
        type="button"
        className="secondary"
        disabled={disabled || playing}
        aria-label={`${playing ? "Playing" : verb} ${audioName}`}
        onClick={() => { if (audio.current) onPlay(audio.current); }}
      >
        {playing ? "Listening…" : verb}
      </button>
    </div>
  );
}

export function DimensionCalibration({
  onboarding, dimension, busy, player, onAction, onPlayDemo, onEndDemo, onInterrupt,
}: {
  onboarding: OnboardingView;
  dimension: Dimension;
  busy: boolean;
  player: ReactNode;
  onAction: (action: "answer" | "continue" | "restart", score?: number) => void;
  onPlayDemo: (index: number, player: HTMLAudioElement) => void;
  onEndDemo: (index: number) => void;
  onInterrupt: (reason: string) => void;
}) {
  const [score, setScore] = useState<number>();
  const { stage, trial, feedback, demonstrations } = onboarding;
  const { explanation } = dimensionInfo[dimension];

  if (stage === "1d_exhausted") {
    return (
      <>
        <p>You’ve used the available {dimension} practice clips. Select Restart to review {dimension} and try again.</p>
        <button disabled={busy} onClick={() => onAction("restart")}>Restart</button>
      </>
    );
  }
  if (stage === "1d_feedback" && feedback) {
    return (
      <>
        <ManikinScale dimension={dimension} selected={feedback.selected} reference={feedback.reference} passed={feedback.passed} />
        <button disabled={busy} onClick={() => onAction("continue")}>Continue</button>
      </>
    );
  }
  if (stage === "1d_practice") {
    const ready = trial?.playback === "ended";
    return (
      <>
        <p>Listen to the clip, then rate the speaker’s {dimension}.</p>
        {player}
        <form onSubmit={(event) => {
          event.preventDefault();
          if (ready && score !== undefined) onAction("answer", score);
        }}>
          <ManikinScale dimension={dimension} selected={score} onSelect={setScore} disabled={busy || !ready} />
          <button disabled={busy || !ready || score === undefined}>Submit rating</button>
        </form>
      </>
    );
  }
  const demos = demonstrations ?? [];
  const listening = demos.some((demo) => demo.playback === "playing");
  return (
    <>
      <p>{explanation}</p>
      <ManikinScale dimension={dimension} />
      <p>{demos.length === 1 ? "Listen to the example, then continue." : "Listen to both examples, then continue."}</p>
      <div className="worked-examples">
        {demos.map((demo, index) => {
          const name = demo.label === "example"
            ? `${dimensionInfo[dimension].name} example${demos.length > 1 ? ` ${index + 1}` : ""}`
            : `${demo.label === "high" ? "High" : "Low"} ${dimension}`;
          return (
            <WorkedExample
              key={demo.audio_url}
              demo={demo}
              name={name}
              disabled={busy || listening}
              onPlay={(audio) => onPlayDemo(index, audio)}
              onEnded={() => onEndDemo(index)}
              onInterrupt={onInterrupt}
            />
          );
        })}
      </div>
      <button disabled={busy || !demos.length || demos.some((demo) => demo.playback !== "ended")} onClick={() => onAction("continue")}>Continue</button>
    </>
  );
}
