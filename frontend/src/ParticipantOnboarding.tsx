import { useEffect, useRef, useState } from "react";
import { api, message } from "./api";
import { CombinedCalibration } from "./CombinedCalibration";
import { DimensionCalibration, ManikinScale, SamIntroduction } from "./DimensionCalibration";
import { dimensions, type OnboardingView, type SessionView, type VAD } from "./types";

type Action = "begin" | "play" | "ended" | "answer" | "continue" | "restart";
const checkTitles: Record<OnboardingView["stage"], string> = {
  welcome: "Welcome",
  sound_check: "Sound Check",
  sound_exhausted: "Sound Check",
  speech_check: "Sound Check complete",
  speech_trials: "Speech Check",
  speech_exhausted: "Speech Check",
  equipment_confirmed: "Listening checks complete",
  sam_intro: "The Self-Assessment Manikin",
  valence_1d: "Understanding valence",
  arousal_1d: "Understanding arousal",
  dominance_1d: "Understanding dominance",
  "1d_practice": "practice",
  "1d_feedback": "Practice feedback",
  "1d_exhausted": "practice",
  examples_intro: "Full Examples",
  examples: "Full Examples",
  calibration_3d: "Combined calibration",
  "3d_practice": "Rate the speaker’s voice",
  "3d_feedback": "Practice feedback",
  "3d_exhausted": "Combined calibration",
  collection_intro: "Data collection",
};
const audioLabels = { tone: "Tone", silence: "Silence", speech: "Speech" };
type AudioType = keyof typeof audioLabels;

export function ParticipantOnboarding({
  session,
  onboarding,
  onUpdate,
  onInterrupt,
  onReturn,
}: {
  session: SessionView;
  onboarding: OnboardingView;
  onUpdate: (session: SessionView) => void;
  onInterrupt: (reason: string) => Promise<void>;
  onReturn: () => Promise<void>;
}) {
  const { stage, trial, example, combined_feedback: combinedFeedback } = onboarding;
  const { id: sessionId, experiment, total } = session;
  const [busy, setBusy] = useState(false);
  const [previewPlaying, setPreviewPlaying] = useState(false);
  const [answer, setAnswer] = useState<AudioType | null>(null);
  const [ending, setEnding] = useState(false);
  const audio = useRef<HTMLAudioElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const pending = useRef(false);
  const playingTrial = useRef(false);
  const playbackStarted = useRef<number | null>(null);
  const responseTimer = useRef<number | undefined>(undefined);

  useEffect(() => {
    const player = audio.current;
    return () => {
      window.clearTimeout(responseTimer.current);
      playbackStarted.current = null;
      playingTrial.current = false;
      player?.pause();
    };
  }, [stage, trial?.audio_url]);

  useEffect(() => {
    setAnswer(null);
    setPreviewPlaying(false);
    setEnding(false);
    heading.current?.focus();
  }, [stage, trial?.audio_url]);

  async function act(
    action: Action,
    response: { contains_beep?: boolean; audio_type?: AudioType; score?: number; scores?: VAD; demo_index?: number } = {},
    player = audio.current,
  ) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    try {
      if (action === "begin") audio.current?.pause();
      const next = await api<SessionView>(`/sessions/${sessionId}/onboarding`, "POST", {
        version: onboarding.version,
        action,
        ...response,
      });
      onUpdate(next);
      if (action === "play" && player) {
        playingTrial.current = response.demo_index === undefined;
        await player.play();
      }
    } catch (problem) {
      await onInterrupt(`The session was interrupted. ${message(problem)}`);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  async function togglePreview() {
    if (!audio.current) return;
    if (!audio.current.paused) {
      audio.current.pause();
      return;
    }
    try {
      await audio.current.play();
    } catch (problem) {
      // Pausing, including moving on to the check, can cancel a pending play.
      if (problem instanceof DOMException && problem.name === "AbortError") return;
      await onInterrupt(`The sample could not be played. ${message(problem)}`);
    }
  }

  function trialEnded() {
    playingTrial.current = false;
    // Each speech trial opens its response at the same point in the listening window.
    if (trial?.window_seconds && playbackStarted.current !== null) {
      const remaining = playbackStarted.current + trial.window_seconds * 1000 - performance.now();
      if (remaining > 0) {
        responseTimer.current = window.setTimeout(() => void act("ended"), Math.ceil(remaining));
        return;
      }
    }
    void act("ended");
  }

  async function finish() {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    try {
      audio.current?.pause();
      await api(`/sessions/${sessionId}/discard`, "POST");
      await onReturn();
    } catch (problem) {
      await onInterrupt(message(problem));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  const combined = stage === "calibration_3d" || stage.startsWith("3d_");
  const combinedProgress = combined && (stage !== "calibration_3d" || onboarding.correct > 0);
  const checkingSpeech = stage === "speech_trials";
  const checking = stage === "sound_check" || checkingSpeech;
  const checkGoal = checkingSpeech ? 3 : 5;
  const choices: AudioType[] = checkingSpeech ? ["tone", "silence", "speech"] : ["tone", "silence"];
  const dimension = onboarding.dimension;
  let title = dimension && stage.startsWith("1d_")
    ? `${dimension[0].toUpperCase()}${dimension.slice(1)} ${checkTitles[stage]}`
    : checkTitles[stage];
  const feedback = onboarding.feedback ?? combinedFeedback;
  if (feedback) title = feedback.passed ? "Correct." : "Try Again";
  const listening = trial?.playback === "playing" || onboarding.demonstrations?.some((demo) => demo.playback === "playing");
  const canReplay = stage === "examples" && trial?.playback === "ended";
  const playLabels = {
    ready: "Listen to clip",
    playing: "Listening…",
    ended: canReplay ? "Replay clip" : "Listening complete",
  };
  const player = trial && (
    <section className="playback" aria-label={`${title} clip`}>
      <audio
        key={trial.audio_url}
        ref={audio}
        src={trial.audio_url}
        preload="auto"
        onPlaying={() => {
          playbackStarted.current ??= performance.now();
        }}
        onEnded={trialEnded}
        onPause={(event) => {
          if (playingTrial.current && !event.currentTarget.ended) {
            playingTrial.current = false;
            void onInterrupt("Audio playback was interrupted.");
          }
        }}
        onError={() => void onInterrupt(`The ${title} clip could not be played.`)}
      />
      <button
        type="button"
        className="listen-button"
        disabled={busy || (trial.playback !== "ready" && !canReplay)}
        onClick={() => void act("play")}
      >
        {playLabels[trial.playback]}
      </button>
    </section>
  );
  return (
    <main className="participant">
      <div className="trial-heading">
        <h1
          ref={heading}
          tabIndex={-1}
          aria-describedby={example || combinedProgress ? "stage-progress" : undefined}
          data-result={feedback && (feedback.passed ? "pass" : "miss")}
        >
          {title}
        </h1>
        {checking && <span>{onboarding.correct} of {checkGoal} correct</span>}
        {example && <span id="stage-progress">Example {example.number} of {example.total}</span>}
        {combinedProgress && <span id="stage-progress">{onboarding.correct} of 3 clips passed</span>}
      </div>

      {stage === "welcome" && (
        <>
          <p>
            Thank you for taking part in our experiment. Please sit alone in a
            quiet place where you can listen without interruption or distraction.
          </p>
          <p>
            Check that your device has enough battery for the session. Put on
            your headphones and make sure they are connected. If your headphones
            support noise cancellation, please enable it.
          </p>
          <section className="playback" aria-label="Headphone volume">
            <audio
              key="preview"
              ref={audio}
              src={onboarding.preview_url}
              preload="none"
              loop
              onPlay={() => setPreviewPlaying(true)}
              onPause={() => setPreviewPlaying(false)}
              onError={() => void onInterrupt("The tone sample could not be played.")}
            />
            <button
              type="button"
              className="secondary listen-button"
              disabled={busy}
              onClick={() => void togglePreview()}
            >
              {previewPlaying ? "Pause sample" : "Play sample"}
            </button>
            <span>
              Start at low volume. Adjust until the repeating 1 kHz tone is
              clear and comfortable.
            </span>
          </section>
          <p>Once the Sound Check is complete, please keep your listening settings consistent.</p>
          <button disabled={busy} onClick={() => void act("begin")}>Start Sound Check</button>
        </>
      )}

      {stage === "speech_check" && (
        <>
          <p>You correctly identified five clips. Next, you’ll hear clips containing a tone, silence, or spoken English.</p>
          <p>Identify each type of audio once to complete the Speech Check.</p>
          <button disabled={busy} onClick={() => void act("begin")}>Start Speech Check</button>
        </>
      )}
      {stage === "equipment_confirmed" && (
        <>
          <p>You’ve passed the Sound Check and Speech Check. Your equipment is ready for this experiment.</p>
          <p>Your task is to listen to each recording and rate the emotion the speaker conveys. The next screens introduce the three terms you’ll use.</p>
          <button disabled={busy} onClick={() => void act("continue")}>Continue</button>
        </>
      )}
      {stage === "sam_intro" && (
        <>
          <SamIntroduction />
          <button disabled={busy} onClick={() => void act("continue")}>Continue</button>
        </>
      )}
      {checking && trial && (
        <>
          <progress
            className="session-progress"
            value={onboarding.correct}
            max={checkGoal}
            aria-label={`Correct ${title} answers`}
          />
          <p>
            {checkingSpeech
              ? "Listen to the entire clip, then choose whether you heard a tone, silence, or spoken English."
              : "Listen to the entire clip, then choose whether you heard the tone or silence. Five correct answers complete the Sound Check."}
          </p>
          {onboarding.last_correct !== undefined && (
            <p role="status" className="notice">
              {onboarding.last_correct
                ? "Correct. Listen to the next clip."
                : "Incorrect"}
            </p>
          )}
          {player}
          <form onSubmit={(event) => {
            event.preventDefault();
            if (answer !== null && trial.playback === "ended") {
              void act("answer", checkingSpeech ? { audio_type: answer } : { contains_beep: answer === "tone" });
            }
          }}>
            <fieldset className="rating-scale" disabled={busy || trial.playback !== "ended"}>
              <legend>What did you hear?</legend>
              <div className="rating-choices">
                {choices.map((choice) => (
                  <label key={choice}>
                    <input
                      type="radio"
                      name="audio-answer"
                      checked={answer === choice}
                      onChange={() => setAnswer(choice)}
                      required
                    />
                    <span>{audioLabels[choice]}</span>
                  </label>
                ))}
              </div>
            </fieldset>
            <button disabled={busy || trial.playback !== "ended" || answer === null}>Continue</button>
          </form>
        </>
      )}

      {(stage === "sound_exhausted" || stage === "speech_exhausted") && (
        <>
          {onboarding.last_correct === false && <p role="status">Incorrect</p>}
          <p>
            {stage === "speech_exhausted"
              ? "There are no more clips available for this attempt. Select Restart to try the Speech Check again. Your Sound Check is complete."
              : "You’ve used all available clips for this check. Select Restart to return to the headphone setup and try the Sound Check again."}
          </p>
          <button disabled={busy} onClick={() => void act("restart")}>Restart</button>
        </>
      )}
      {dimension && stage !== "collection_intro" && (
        <DimensionCalibration
          key={`${stage}-${trial?.audio_url ?? dimension}`}
          dimension={dimension}
          onboarding={onboarding}
          busy={busy}
          player={player}
          onAction={(action, score) => void act(action, { score })}
          onPlayDemo={(index, player) => void act("play", { demo_index: index }, player)}
          onEndDemo={(index) => void act("ended", { demo_index: index })}
          onInterrupt={onInterrupt}
        />
      )}
      {stage === "examples_intro" && (
        <>
          <p>So far you’ve rated one dimension at a time. Now you’ll listen to the same voice across all three scales. Imagine a speaker who sounds quietly pleased and sure of themselves. That voice could have high valence, low arousal, and high dominance.</p>
          <p>Other listeners rated each recording on all three scales. The green number labeled <strong>Reference</strong> shows their average rating for that dimension, rounded to the nearest half-point.</p>
          <p>For these examples, just listen and follow the three scores. You can replay a clip to focus on another dimension. After the examples, you’ll try rating all three yourself.</p>
          <button disabled={busy} onClick={() => void act("continue")}>Continue</button>
        </>
      )}
      {stage === "examples" && example && trial && (
        <>
          <p>Listen to the clip and review the human reference scores for the speaker’s voice.</p>
          {player}
          {dimensions.map((item) => (
            <ManikinScale key={item} dimension={item} reference={example.reference_scores[item]} />
          ))}
          <button disabled={busy || trial.playback !== "ended"} onClick={() => void act("continue")}>Continue</button>
        </>
      )}
      {combined && (
        <CombinedCalibration
          key={trial?.audio_url ?? stage}
          onboarding={onboarding}
          player={player}
          busy={busy}
          onAction={(action) => void act(action)}
          onAnswer={(scores) => void act("answer", { scores })}
        />
      )}
      {stage === "collection_intro" && (
        <>
          <p>You’ve completed calibration. You’ll now hear {total} audio {total === 1 ? "clip" : "clips"}. For each clip, rate the emotion you hear in the speaker’s voice.</p>
          <p className="instructions">{experiment.instructions}</p>
          <p>The valence, arousal, and dominance scales can appear in a different order for each clip. Check each label, then choose a score from 1 to 5. You can use half-points.</p>
          <p>
            {experiment.max_plays === 1
              ? "You can listen to each clip once."
              : `You can listen to each clip up to ${experiment.max_plays} times.`}
            {" "}Please stay seated and focused until you finish.
          </p>
          <button disabled={busy} onClick={() => void act("begin")}>Begin</button>
        </>
      )}
      <div className="researcher-controls">
        {ending ? (
          <div className="confirmation">
            <p>End this attempt and return to Setup? Your progress will be discarded.</p>
            <div className="actions">
              <button className="danger" disabled={busy || listening} onClick={() => void finish()}>End and discard</button>
              <button className="secondary" onClick={() => setEnding(false)}>Continue session</button>
            </div>
          </div>
        ) : (
          <button className="link-button" disabled={busy || listening} onClick={() => setEnding(true)}>End session</button>
        )}
      </div>
    </main>
  );
}
