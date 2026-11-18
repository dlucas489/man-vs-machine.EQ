import { useState, type ReactNode } from "react";
import { dimensions, type Dimension, type OnboardingView } from "./types";
import "./calibration.css";

const scores = [1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5];
const dimensionInfo = {
  valence: {
    name: "Valence", low: "Unpleasant", high: "Pleasant",
    explanation: "How unpleasant or pleasant does the speaker sound? A speaker can sound quietly pleased. That would be high valence even if their voice has little energy.",
  },
  arousal: {
    name: "Arousal", low: "Calm", high: "Excited",
    explanation: "How calm or activated does the speaker sound? A person can sound highly energized when excited or when angry.",
  },
  dominance: {
    name: "Dominance", low: "Submissive", high: "In control",
    explanation: "How submissive or in control does the speaker sound? A person can speak softly and still sound firmly in control.",
  },
};

function ManikinScale({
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
    <fieldset className="rating-scale calibration-scale" disabled={disabled}>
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
              {score}{result && <span aria-hidden="true">{passed ? " ✓" : " ×"}</span>}
            </span>
          );
        })}
      </div>
      <div className="anchors"><span>{low}</span><span>{high}</span></div>
    </fieldset>
  );
}

export function DimensionCalibration({
  onboarding, dimension, busy, player, onAction,
}: {
  onboarding: OnboardingView;
  dimension: Dimension;
  busy: boolean;
  player: ReactNode;
  onAction: (action: "begin" | "answer" | "continue" | "restart", score?: number) => void;
}) {
  const [score, setScore] = useState<number>();
  const { stage, trial, feedback, reference_score: reference } = onboarding;
  const { name, explanation } = dimensionInfo[dimension];

  if (stage === "1d_exhausted") {
    return (
      <>
        <p>You’ve used the available {dimension} practice clips. Select Restart to review {dimension} and try again.</p>
        <button disabled={busy} onClick={() => onAction("restart")}>Restart</button>
      </>
    );
  }
  if (stage === "1d_feedback" && feedback) {
    const { selected, passed, lower, upper } = feedback;
    const margin = Math.abs(feedback.margin);
    return (
      <>
        <div className="calibration-result" data-result={passed ? "pass" : "miss"} role="status">
          <strong>{passed ? "Within range" : "Outside the range"}</strong>
          <p>You selected {selected}. The reference is {feedback.reference}, and the accepted range is {lower}–{upper}.</p>
          {!passed && <p>Your rating was {margin} {margin === 1 ? "point" : "points"} {selected < lower ? "below" : "above"} the accepted range.</p>}
        </div>
        <ManikinScale dimension={dimension} selected={selected} reference={feedback.reference} passed={passed} />
        <button disabled={busy} onClick={() => onAction("continue")}>Continue</button>
      </>
    );
  }
  if (stage === "1d_demo") {
    return (
      <>
        <p>Listen to this example and consider how the speaker sounds. After playback you’ll see the human reference for {dimension}, rounded to the nearest half-point.</p>
        {player}
        <ManikinScale dimension={dimension} reference={reference} />
        {reference !== undefined && (
          <p role="status">The reference score for {dimension} is <strong>{reference}</strong>.</p>
        )}
        <button disabled={busy || reference === undefined} onClick={() => onAction("continue")}>Continue to practice</button>
      </>
    );
  }
  if (stage === "1d_practice") {
    const ready = trial?.playback === "ended";
    return (
      <>
        <p>Listen to this clip and choose a {dimension} score from 1 to 5. One rating within a point of the reference completes this practice.</p>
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
  if (stage === "valence_1d") {
    return (
      <>
        <p>You’ve completed the listening checks. Next, rate the emotion you hear <strong>in the speaker’s voice</strong> along three dimensions.</p>
        <p>These Self-Assessment Manikin (SAM) pictures are visual guides. Each picture marks a whole number from 1 to 5. The half-points let you choose a position between two pictures.</p>
        {dimensions.map((item) => (
          <div className="calibration-lesson" key={item}>
            <p>{dimensionInfo[item].explanation}</p>
            <ManikinScale dimension={item} />
          </div>
        ))}
        <button disabled={busy} onClick={() => onAction("begin")}>Start valence example</button>
      </>
    );
  }
  return (
    <>
      <p>{explanation}</p>
      <ManikinScale dimension={dimension} />
      <button disabled={busy} onClick={() => onAction("begin")}>Start {name.toLowerCase()} example</button>
    </>
  );
}
