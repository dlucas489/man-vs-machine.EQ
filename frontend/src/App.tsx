import { useCallback, useEffect, useRef, useState } from "react";
import { api, message } from "./api";
import { Data } from "./Data";
import { Participant } from "./Participant";
import { Setup } from "./Setup";
import type { Catalog, SessionView } from "./types";

const activeKey = "study.active-session";
type Route = "data" | "setup" | "collect";
function currentRoute(): Route {
  const hash = window.location.hash.slice(1);
  return hash === "setup" || hash === "collect" ? hash : "data";
}

export default function App() {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [route, setRoute] = useState<Route>(currentRoute);
  const [session, setSession] = useState<SessionView | null>(null);
  const sessionRef = useRef<SessionView | null>(null);
  const [error, setError] = useState("");
  const [interrupted, setInterrupted] = useState(false);
  const [booting, setBooting] = useState(true);
  const catalogRequest = useRef(0);
  const reload = useCallback(async () => {
    const request = ++catalogRequest.current;
    const next = await api<Catalog>("/catalog");
    if (request === catalogRequest.current) setCatalog(next);
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function initialize() {
      try {
        const previous = sessionStorage.getItem(activeKey);
        if (previous) {
          const saved = await api<SessionView>(`/sessions/${previous}`).catch(
            () => null,
          );
          if (saved?.completed_at) {
            sessionRef.current = saved;
            if (!cancelled) setSession(saved);
            window.history.replaceState(null, "", "#collect");
            if (!cancelled) setRoute("collect");
          } else {
            if (saved) await api(`/sessions/${previous}/discard`, "POST");
            sessionStorage.removeItem(activeKey);
            if (!cancelled) setInterrupted(true);
            window.history.replaceState(null, "", "#setup");
            if (!cancelled) setRoute("setup");
          }
        }
        if (!cancelled) {
          // A lost launch response or closed tab can leave no browser marker.
          const current = await api<Catalog>("/catalog");
          const unfinished = current.sessions.filter(
            (item) => !item.completed_at,
          );
          for (const item of unfinished)
            await api(`/sessions/${item.id}/discard`, "POST");
          if (unfinished.length) {
            sessionStorage.removeItem(activeKey);
            setInterrupted(true);
            window.history.replaceState(null, "", "#setup");
            setRoute("setup");
          }
          await reload();
        }
      } catch (problem) {
        if (!cancelled) setError(message(problem));
      } finally {
        if (!cancelled) setBooting(false);
      }
    }
    void initialize();
    return () => {
      cancelled = true;
    };
  }, [reload]);

  useEffect(() => {
    const navigate = () => {
      if (sessionRef.current) {
        window.history.replaceState(null, "", "#collect");
        setRoute("collect");
      } else {
        setRoute(currentRoute());
      }
    };
    const leaving = () => {
      const active = sessionRef.current;
      if (active && !active.completed_at) {
        navigator.sendBeacon(`/api/sessions/${active.id}/discard`);
      }
    };
    window.addEventListener("hashchange", navigate);
    window.addEventListener("popstate", navigate);
    window.addEventListener("pagehide", leaving);
    return () => {
      window.removeEventListener("hashchange", navigate);
      window.removeEventListener("popstate", navigate);
      window.removeEventListener("pagehide", leaving);
    };
  }, []);

  function start(next: SessionView) {
    sessionStorage.setItem(activeKey, next.id);
    sessionRef.current = next;
    setSession(next);
    setInterrupted(false);
    window.history.replaceState(null, "", "#collect");
    setRoute("collect");
  }
  function update(next: SessionView) {
    sessionRef.current = next;
    setSession(next);
  }
  async function returnToSetup() {
    sessionStorage.removeItem(activeKey);
    sessionRef.current = null;
    setSession(null);
    window.history.replaceState(null, "", "#setup");
    setRoute("setup");
    try {
      await reload();
    } catch (problem) {
      setError(message(problem));
    }
  }

  if (session) {
    return (
      <Participant
        key={`${session.id}-${session.onboarding ? "onboarding" : session.position}`}
        session={session}
        onUpdate={update}
        onReturn={returnToSetup}
      />
    );
  }

  return (
    <>
      <header className="app-header">
        <div className="app-name">SPEECH EMOTION STUDY</div>
        <nav aria-label="Study navigation">
          {(["setup", "collect", "data"] as const).map((item) => (
            <a
              key={item}
              href={`#${item}`}
              aria-current={route === item ? "page" : undefined}
            >
              {item[0].toUpperCase() + item.slice(1)}
            </a>
          ))}
        </nav>
      </header>
      <main className="workspace">
        {error && (
          <div className="error" role="alert">
            <p>{error}</p>
            <button
              className="secondary"
              onClick={() => window.location.reload()}
            >
              Reload app
            </button>
          </div>
        )}
        {interrupted && (
          <p className="notice" role="status">
            The interrupted session was discarded. Start a fresh session when
            you’re ready.
          </p>
        )}
        {booting || !catalog ? (
          <div className="loading-state" role="status">
            Loading study records…
          </div>
        ) : route === "setup" ? (
          <Setup catalog={catalog} reload={reload} onStart={start} />
        ) : route === "collect" ? (
          <div className="empty-state collect-empty">
            <h1>Ready to collect</h1>
            <p>
              Start a participant from Setup. During collection, this device
              will show only the listening and rating form.
            </p>
            <a className="button-link" href="#setup">
              Go to Setup
            </a>
          </div>
        ) : (
          <Data catalog={catalog} reload={reload} />
        )}
      </main>
      <footer>Speech emotion study · Saved on this computer</footer>
    </>
  );
}
