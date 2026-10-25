import { useEffect, useRef, useState } from "react";
import { api, message } from "./api";
import {
  dimensions,
  type Dimension,
  type SessionView,
  type VAD,
} from "./types";

const anchors: Record<Dimension, [string, string]> = {
  valence: ["Unpleasant / negative", "Pleasant / positive"],
  arousal: ["Calm / inactive", "Excited / active"],
  dominance: ["Submissive / weak", "Dominant / strong"],
};

export function Participant({ sessionId }: { sessionId: string }) {
  const [session, setSession] = useState<SessionView | null>(null);
  const [values, setValues] = useState<Partial<VAD>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [playing, setPlaying] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const audio = useRef<HTMLAudioElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    api<SessionView>(`/sessions/${sessionId}`)
      .then(setSession)
      .catch((error) => setError(message(error)));
  }, [sessionId]);
  useEffect(() => {
    setValues({});
    setElapsed(0);
    setPlaying(false);
    heading.current?.focus();
  }, [session?.position]);

  async function play() {
    if (!session || !audio.current) return;
    setBusy(true);
    setError("");
    try {
      const updated = await api<SessionView>(
        `/sessions/${sessionId}/play`,
        "POST",
        { position: session.position },
      );
      setSession(updated);
      audio.current.currentTime = 0;
      await audio.current.play();
      setPlaying(true);
    } catch (error) {
      setError(
        `${message(error)} Ask the researcher for assistance if playback was interrupted.`,
      );
    } finally {
      setBusy(false);
    }
  }

  async function ended() {
    if (!session) return;
    setPlaying(false);
    setBusy(true);
    try {
      setSession(
        await api<SessionView>(`/sessions/${sessionId}/ended`, "POST", {
          position: session.position,
        }),
      );
    } catch (error) {
      setError(message(error));
    } finally {
      setBusy(false);
    }
  }

  async function submit() {
    if (!session) return;
    setBusy(true);
    setError("");
    try {
      setSession(
        await api<SessionView>(`/sessions/${sessionId}/ratings`, "POST", {
          position: session.position,
          values,
        }),
      );
    } catch (error) {
      setError(message(error));
    } finally {
      setBusy(false);
    }
  }

  if (!session)
    return (
      <main className="participant">
        <p role="status">{error || "Loading session…"}</p>
        <a href="#">Return to researchers</a>
      </main>
    );
  if (!session.clip)
    return (
      <main className="participant completion">
        {session.sandbox && (
          <p className="sandbox">Sandbox · disposable responses</p>
        )}
        <h1>Session complete</h1>
        <p>
          Your ratings have been saved. Please return the device to the
          researcher.
        </p>
        <a href="#">Return to researchers</a>
      </main>
    );
  const { clip, experiment } = session;
  const ready = clip.playback.ended;
  const canPlay = clip.playback.plays < experiment.max_plays;
  const ticks = Math.round(
    (experiment.scale.maximum - experiment.scale.minimum) /
      experiment.scale.step,
  );
  const choices = Array.from({ length: ticks + 1 }, (_, index) =>
    Number(
      (experiment.scale.minimum + index * experiment.scale.step).toFixed(8),
    ),
  );
  return (
    <main className="participant">
      {session.sandbox && (
        <p className="sandbox">Sandbox · disposable responses</p>
      )}
      <div className="trial-heading">
        <h1 ref={heading} tabIndex={-1}>
          Clip {session.position + 1}
        </h1>
        <span>
          {session.position + 1} of {session.total}
        </span>
      </div>
      <progress
        className="session-progress"
        value={session.position}
        max={session.total}
        aria-label="Session progress"
      />
      <p className="instructions">{experiment.instructions}</p>
      <section className="playback" aria-label="Listen to the audio">
        <audio
          key={clip.id}
          ref={audio}
          src={`/api/audio/${clip.id}`}
          preload="auto"
          onEnded={ended}
          onTimeUpdate={() => setElapsed(audio.current?.currentTime || 0)}
          onError={() =>
            setError(
              "Audio could not be loaded. Ask the researcher to check the audio file.",
            )
          }
        />
        <button
          type="button"
          onClick={play}
          disabled={busy || playing || !canPlay}
        >
          {playing
            ? "Playing…"
            : ready
              ? canPlay
                ? "Play again"
                : "Clip played"
              : "Listen to clip"}
        </button>
        <span role="status">
          {playing
            ? `${Math.floor(elapsed)} / ${Math.ceil(clip.duration)} seconds`
            : ready
              ? "Listening complete. Enter your ratings below."
              : canPlay
                ? `${Math.ceil(clip.duration)} seconds · ${experiment.max_plays === 1 ? "One listen" : `Up to ${experiment.max_plays} listens`}`
                : "Playback interrupted. Please ask the researcher for assistance."}
        </span>
      </section>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        {dimensions.map((dimension) => (
          <fieldset
            key={dimension}
            className="rating-scale"
            disabled={!ready || busy || playing}
          >
            <legend>{dimension[0].toUpperCase() + dimension.slice(1)}</legend>
            <div className="manikins" aria-hidden="true">
              {[1, 2, 3, 4, 5].map((level) => (
                <img
                  key={level}
                  src={`/sam/${dimension[0].toUpperCase() + dimension.slice(1)}-${level}.svg`}
                  alt=""
                />
              ))}
            </div>
            <div className="anchors">
              <span>{anchors[dimension][0]}</span>
              <span>{anchors[dimension][1]}</span>
            </div>
            {choices.length <= 11 ? (
              <div className="rating-choices">
                {choices.map((choice) => (
                  <label key={choice}>
                    <input
                      type="radio"
                      name={dimension}
                      value={choice}
                      required
                      checked={values[dimension] === choice}
                      onChange={() =>
                        setValues((previous) => ({
                          ...previous,
                          [dimension]: choice,
                        }))
                      }
                    />
                    <span>{choice}</span>
                  </label>
                ))}
              </div>
            ) : (
              <label className="field">
                <span>
                  Rating ({experiment.scale.minimum}–{experiment.scale.maximum})
                </span>
                <input
                  type="number"
                  required
                  min={experiment.scale.minimum}
                  max={experiment.scale.maximum}
                  step={experiment.scale.step}
                  value={values[dimension] ?? ""}
                  onChange={(event) =>
                    setValues((previous) => ({
                      ...previous,
                      [dimension]: Number(event.target.value),
                    }))
                  }
                />
              </label>
            )}
          </fieldset>
        ))}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="submit-row">
          <small>Submitted ratings cannot be changed.</small>
          <button
            disabled={
              !ready ||
              busy ||
              playing ||
              dimensions.some((dimension) => values[dimension] === undefined)
            }
          >
            {busy
              ? "Saving…"
              : session.position + 1 === session.total
                ? "Submit and finish"
                : "Submit and continue"}
          </button>
        </div>
      </form>
    </main>
  );
}
