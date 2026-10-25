import { useEffect, useState } from "react";
import { api, message } from "./api";
import { Models } from "./Models";
import { Participant } from "./Participant";
import { Review } from "./Review";
import { Sessions } from "./Sessions";
import { Setup } from "./Setup";
import type { Catalog } from "./types";

const navigation = [
  ["setup", "Study setup"],
  ["review", "Review ratings"],
  ["models", "Model predictions"],
  ["sessions", "Sessions & sandbox"],
] as const;

export default function App() {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [error, setError] = useState("");
  const [route, setRoute] = useState(window.location.hash.slice(1) || "setup");
  async function reload() {
    setCatalog(await api<Catalog>("/catalog"));
  }
  useEffect(() => {
    const change = () => setRoute(window.location.hash.slice(1) || "setup");
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  useEffect(() => {
    if (!route.startsWith("session/"))
      void reload().catch((error) => setError(message(error)));
  }, [route]);
  if (route.startsWith("session/"))
    return (
      <Participant key={route} sessionId={route.slice("session/".length)} />
    );
  return (
    <>
      <header className="app-header">
        <a className="app-name" href="#setup">
          Speech emotion study
        </a>
        <span>CS464 · researcher workspace</span>
      </header>
      <nav aria-label="Research workspace">
        {navigation.map(([id, label]) => (
          <a
            key={id}
            href={`#${id}`}
            aria-current={route === id ? "page" : undefined}
          >
            {label}
          </a>
        ))}
      </nav>
      <main className="workspace">
        {error && (
          <p role="alert" className="error">
            {error} Check that the backend is running, then reload.
          </p>
        )}
        {!catalog ? (
          <p role="status">Loading study records…</p>
        ) : route === "review" ? (
          <Review catalog={catalog} />
        ) : route === "models" ? (
          <Models catalog={catalog} reload={reload} />
        ) : route === "sessions" ? (
          <Sessions catalog={catalog} reload={reload} />
        ) : (
          <Setup catalog={catalog} reload={reload} />
        )}
      </main>
      <footer>
        Local research workspace · Data is saved on this computer. Repository
        updates are performed separately.
      </footer>
    </>
  );
}
