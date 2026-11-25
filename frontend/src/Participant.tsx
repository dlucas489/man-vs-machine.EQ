import { useEffect, useRef, useState, type RefObject } from "react";
import { api, message } from "./api";
import { ManikinScale } from "./DimensionCalibration";
import { ParticipantOnboarding } from "./ParticipantOnboarding";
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
const title = (value: string) => value[0].toUpperCase() + value.slice(1);

function PlaybackTimer({ audio, playing }: {
  audio: RefObject<HTMLAudioElement | null>;
  playing: boolean;
}) {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    const player = audio.current;
    if (!player) return;
    setElapsed(player.currentTime);
    if (!playing) return;

    let frame: number;
    const tick = () => {
      setElapsed(player.currentTime);
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [audio, playing]);

  return <span role="timer" aria-label="Elapsed time in seconds">{elapsed.toFixed(2)}</span>;
}

export function Participant({
  session,
  onUpdate,
  onReturn,
}: {
  session: SessionView;
  onUpdate: (session: SessionView) => void;
  onReturn: () => Promise<void>;
}) {
  const [values, setValues] = useState<Partial<VAD>>({});
  const [pending, setPending] = useState<"playback" | "submission" | "discard" | null>(null);
  const busy = pending !== null;
  const [playing, setPlaying] = useState(false);
  const [failure, setFailure] = useState("");
  const [discarded, setDiscarded] = useState(false);
  const [discardError, setDiscardError] = useState("");
  const [confirmEnd, setConfirmEnd] = useState(false);
  const audio = useRef<HTMLAudioElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const stopping = useRef(false);
  const playingRef = useRef(false);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    heading.current?.focus();
    return () => {
      mounted.current = false;
    };
  }, []);

  async function discard(reason: string) {
    if (stopping.current) return;
    stopping.current = true;
    playingRef.current = false;
    audio.current?.pause();
    setPlaying(false);
    setFailure(reason);
    setPending("discard");
    setDiscardError("");
    try {
      await api(`/sessions/${session.id}/discard`, "POST");
      if (mounted.current) setDiscarded(true);
    } catch (problem) {
      // The last response can be saved even if its confirmation was lost.
      const saved = await api<SessionView>(`/sessions/${session.id}`).catch(
        () => null,
      );
      if (mounted.current && saved?.completed_at) {
        setFailure("");
        onUpdate(saved);
      } else if (mounted.current) {
        setDiscardError(message(problem));
      }
    } finally {
      if (mounted.current) setPending(null);
      stopping.current = false;
    }
  }

  async function play() {
    if (!session.clip || !audio.current || busy || playing || failure) return;
    setPending("playback");
    try {
      onUpdate(
        await api<SessionView>(`/sessions/${session.id}/play`, "POST", {
          position: session.position,
        }),
      );
      if (stopping.current || !mounted.current) return;
      audio.current.currentTime = 0;
      playingRef.current = true;
      setPlaying(true);
      await audio.current.play();
    } catch (problem) {
      await discard(`Playback was interrupted. ${message(problem)}`);
    } finally {
      if (mounted.current) setPending(null);
    }
  }

  async function ended() {
    playingRef.current = false;
    setPlaying(false);
    if (failure || stopping.current) return;
    setPending("playback");
    try {
      onUpdate(
        await api<SessionView>(`/sessions/${session.id}/ended`, "POST", {
          position: session.position,
        }),
      );
    } catch (problem) {
      await discard(message(problem));
    } finally {
      if (mounted.current) setPending(null);
    }
  }

  async function submit() {
    if (!session.clip?.playback.ended || playing || busy || failure) return;
    setPending("submission");
    try {
      onUpdate(
        await api<SessionView>(`/sessions/${session.id}/ratings`, "POST", {
          position: session.position,
          values,
        }),
      );
    } catch (problem) {
      await discard(`The response could not be saved. ${message(problem)}`);
    } finally {
      if (mounted.current) setPending(null);
    }
  }

  if (failure)
    return (
      <main className="participant completion">
        <h1>Session ended</h1>
        <p role="alert">{failure}</p>
        <p>
          {discarded
            ? session.onboarding
              ? "This attempt has ended. Return to Setup to start a fresh run."
              : "This attempt and its responses have been discarded. Please return the device to the researcher."
            : "This attempt cannot continue. Its responses must be discarded before starting again."}
        </p>
        {discardError && (
          <p className="error" role="alert">
            {discardError} Check the connection, then try discarding again.
          </p>
        )}
        {discarded ? (
          <button onClick={() => void onReturn()}>
            {session.onboarding ? "Return to Setup" : "Researcher: return to Setup"}
          </button>
        ) : (
          <button disabled={busy} onClick={() => void discard(failure)}>
            {busy ? "Discarding…" : "Discard session"}
          </button>
        )}
      </main>
    );
  if (session.onboarding)
    return (
      <ParticipantOnboarding
        key={session.id}
        session={session}
        onboarding={session.onboarding}
        onUpdate={onUpdate}
        onInterrupt={discard}
        onReturn={onReturn}
      />
    );

  if (session.completed_at || !session.clip)
    return (
      <main className="participant completion">
        <div className="completion-mark" aria-hidden="true">
          <svg viewBox="0 0 32 32">
            <path d="m8 16 5 5 11-12" />
          </svg>
        </div>
        <h1 ref={heading} tabIndex={-1}>Thank you for your participation!</h1>
        <p>Your part of the experiment is complete and your responses have been saved. Please notify the researcher that you’re done and stay on this screen.</p>
        <button className="secondary" onClick={() => void onReturn()}>
          Researcher: return to Setup
        </button>
      </main>
    );

  const { clip, experiment } = session;
  const ready = clip.playback.ended && !playing && !busy;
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
  const order = session.dimension_order || [...dimensions];
  function select(dimension: Dimension, score: number) {
    setValues((previous) => ({ ...previous, [dimension]: score }));
  }

  return (
    <main className="participant">
      <div className="trial-heading">
        <h1 ref={heading} tabIndex={-1} aria-describedby="collection-progress">
          Listen, then rate
        </h1>
        <span id="collection-progress">
          Clip {session.position + 1} of {session.total}
        </span>
      </div>
      <progress
        className="session-progress"
        value={session.position}
        max={session.total}
        aria-label="Completed clips"
      />
      <p className="instructions">{experiment.instructions}</p>
      <section className="playback" aria-label="Listen to the audio">
        <audio
          key={clip.id}
          ref={audio}
          src={`/api/audio/${clip.id}`}
          preload="auto"
          onEnded={() => void ended()}
          onPause={() => {
            if (
              playingRef.current &&
              audio.current &&
              !audio.current.ended &&
              !stopping.current
            ) {
              void discard("Audio playback was interrupted.");
            }
          }}
          onError={() =>
            void discard(
              "The audio could not be played. Ask the researcher to check the file before starting a new session.",
            )
          }
        />
        <button
          className="listen-button"
          type="button"
          onClick={() => void play()}
          disabled={busy || playing || !canPlay}
        >
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="m8 5 11 7-11 7Z" />
          </svg>
          {playing
            ? "Listening…"
            : clip.playback.ended
              ? canPlay
                ? "Listen again"
                : "Listening complete"
              : "Listen to clip"}
        </button>
        <PlaybackTimer audio={audio} playing={playing} />
      </section>
      <p className="rating-status" role="status">
        {clip.playback.ended && !playing
          ? "Now rate the emotion expressed by the speaker."
          : "Ratings unlock after the clip finishes."}
      </p>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        {order.map((dimension) => experiment.has_onboarding ? (
          <ManikinScale
            key={dimension}
            dimension={dimension}
            disabled={!ready}
            selected={values[dimension]}
            onSelect={(score) => select(dimension, score)}
          />
        ) : (
          <fieldset
            key={dimension}
            className="rating-scale"
            disabled={!ready}
          >
            <legend>{title(dimension)}</legend>
            <div className="manikins" aria-hidden="true">
              {[1, 2, 3, 4, 5].map((level) => (
                <img
                  key={level}
                  src={`/sam/${title(dimension)}-${level}.svg`}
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
                      onChange={() => select(dimension, choice)}
                    />
                    <span>
                      {Number.isInteger(choice) ? choice : choice.toFixed(3)}
                    </span>
                  </label>
                ))}
              </div>
            ) : (
              <label className="field">
                <span>
                  Rating ({experiment.scale.minimum}–
                  {experiment.scale.maximum})
                </span>
                <input
                  type="number"
                  required
                  min={experiment.scale.minimum}
                  max={experiment.scale.maximum}
                  step={experiment.scale.step}
                  value={values[dimension] ?? ""}
                  onChange={(event) => select(dimension, Number(event.target.value))}
                />
              </label>
            )}
          </fieldset>
        ))}
        <div className="submit-row">
          <small>Submitted responses cannot be changed.</small>
          <button
            disabled={
              !ready ||
              dimensions.some((dimension) => values[dimension] === undefined)
            }
          >
            {pending === "submission"
              ? "Saving…"
              : session.position + 1 === session.total
                ? (experiment.has_onboarding ? "Finish" : "Submit and finish")
                : "Submit and continue"}
          </button>
        </div>
      </form>
      <div className="researcher-controls">
        {confirmEnd ? (
          <div className="confirmation">
            <p>
              End this attempt? All responses from this session will be
              discarded.
            </p>
            <div className="actions">
              <button
                className="danger"
                disabled={busy || playing}
                onClick={() =>
                  void discard("The researcher ended this session.")
                }
              >
                End and discard
              </button>
              <button
                className="secondary"
                onClick={() => setConfirmEnd(false)}
              >
                Keep collecting
              </button>
            </div>
          </div>
        ) : (
          <button
            className="secondary"
            disabled={busy || playing}
            onClick={() => setConfirmEnd(true)}
          >
            End Session
          </button>
        )}
      </div>
    </main>
  );
}
