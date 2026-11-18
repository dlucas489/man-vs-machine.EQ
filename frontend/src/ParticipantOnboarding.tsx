import { useEffect, useRef, useState } from "react";
import { api, message } from "./api";
import type { OnboardingView, SessionView } from "./types";

type Action = "begin" | "play" | "ended" | "answer" | "restart";

export function ParticipantOnboarding({
  sessionId,
  onboarding,
  onUpdate,
  onInterrupt,
  onReturn,
}: {
  sessionId: string;
  onboarding: OnboardingView;
  onUpdate: (session: SessionView) => void;
  onInterrupt: (reason: string) => Promise<void>;
  onReturn: () => Promise<void>;
}) {
  const { stage, trial } = onboarding;
  const [busy, setBusy] = useState(false);
  const [previewPlaying, setPreviewPlaying] = useState(false);
  const [answer, setAnswer] = useState<boolean | null>(null);
  const [ending, setEnding] = useState(false);
  const audio = useRef<HTMLAudioElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const pending = useRef(false);
  const playingTrial = useRef(false);

  useEffect(() => {
    const player = audio.current;
    return () => {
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

  async function act(action: Action, containsBeep?: boolean) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    try {
      if (action === "begin") audio.current?.pause();
      const next = await api<SessionView>(`/sessions/${sessionId}/onboarding`, "POST", {
        version: onboarding.version,
        action,
        contains_beep: containsBeep,
      });
      onUpdate(next);
      if (action === "play" && audio.current) {
        playingTrial.current = true;
        await audio.current.play();
      }
    } catch (problem) {
      await onInterrupt(`The sound check was interrupted. ${message(problem)}`);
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

  const checkpoint = stage === "speech_check";
  const listening = trial?.playback === "playing";
  return (
    <main className={checkpoint ? "participant completion" : "participant"}>
      <div className="trial-heading">
        <h1 ref={heading} tabIndex={-1}>
          {stage === "welcome" ? "Welcome" : checkpoint ? "Sound Check complete" : "Sound Check"}
        </h1>
        {stage === "sound_check" && <span>{onboarding.correct} of 5 correct</span>}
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

      {stage === "sound_check" && trial && (
        <>
          <progress
            className="session-progress"
            value={onboarding.correct}
            max={5}
            aria-label="Correct Sound Check answers"
          />
          <p>
            Listen to the entire clip, then choose whether you heard the tone or
            silence. Five correct answers complete the Sound Check.
          </p>
          {onboarding.last_correct !== undefined && (
            <p role="status" className="notice">
              {onboarding.last_correct
                ? "Correct. Listen to the next clip."
                : "That answer was incorrect. Try this new clip."}
            </p>
          )}
          <section className="playback" aria-label="Sound Check clip">
            <audio
              key={trial.audio_url}
              ref={audio}
              src={trial.audio_url}
              preload="auto"
              onEnded={() => {
                playingTrial.current = false;
                void act("ended");
              }}
              onPause={(event) => {
                if (playingTrial.current && !event.currentTarget.ended) {
                  playingTrial.current = false;
                  void onInterrupt("Audio playback was interrupted.");
                }
              }}
              onError={() => void onInterrupt("The Sound Check clip could not be played.")}
            />
            <button
              type="button"
              className="listen-button"
              disabled={busy || trial.playback !== "ready"}
              onClick={() => void act("play")}
            >
              {listening
                ? "Listening…"
                : trial.playback === "ended" ? "Listening complete" : "Listen to clip"}
            </button>
          </section>
          <form onSubmit={(event) => {
            event.preventDefault();
            if (answer !== null && trial.playback === "ended") void act("answer", answer);
          }}>
            <fieldset className="rating-scale" disabled={busy || trial.playback !== "ended"}>
              <legend>What did you hear?</legend>
              <div className="rating-choices">
                {[true, false].map((tone) => (
                  <label key={String(tone)}>
                    <input
                      type="radio"
                      name="sound-answer"
                      checked={answer === tone}
                      onChange={() => setAnswer(tone)}
                      required
                    />
                    <span>{tone ? "Tone" : "Silence"}</span>
                  </label>
                ))}
              </div>
            </fieldset>
            <button disabled={busy || trial.playback !== "ended" || answer === null}>Continue</button>
          </form>
        </>
      )}

      {stage === "sound_exhausted" && (
        <>
          <p>You’ve used all available clips for this check. Select Restart to return to the headphone setup and try the Sound Check again.</p>
          <button disabled={busy} onClick={() => void act("restart")}>Restart</button>
        </>
      )}
      {checkpoint && (
        <>
          <p>You correctly identified five clips. This preview ends here, before the Speech Check.</p>
          <button disabled={busy} onClick={() => void finish()}>Finish preview and return to Setup</button>
        </>
      )}
      {!checkpoint && (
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
      )}
    </main>
  );
}
