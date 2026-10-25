import { useState } from "react";
import { api, message } from "./api";
import type { Catalog } from "./types";

export function Sessions({
  catalog,
  reload,
}: {
  catalog: Catalog;
  reload: () => Promise<void>;
}) {
  const [error, setError] = useState("");
  const [clearing, setClearing] = useState(false);
  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Participant sessions</h1>
          <p>Saved orders and progress for real and sandbox sessions.</p>
        </div>
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <section>
        {!catalog.sessions.length ? (
          <p className="empty">No sessions yet. Start one from Study setup.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Participant</th>
                  <th>Experiment</th>
                  <th>Mode</th>
                  <th>Submitted</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {catalog.sessions.map((session) => (
                  <tr key={session.id}>
                    <td>
                      {session.participant}
                      <small>{session.id}</small>
                    </td>
                    <td>
                      {
                        catalog.experiments.find(
                          (experiment) =>
                            experiment.id === session.experiment_id,
                        )?.name
                      }
                    </td>
                    <td>{session.sandbox ? "Sandbox" : "Research"}</td>
                    <td>
                      {session.position} / {session.order.length}
                    </td>
                    <td>{session.completed_at ? "Complete" : "In progress"}</td>
                    <td>
                      <a href={`#session/${session.id}`}>Open session</a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <section>
        <h2>Clear sandbox data</h2>
        <p>
          Remove all disposable sandbox sessions and ratings. Real participant
          records and model predictions are retained.
        </p>
        <button
          className="danger"
          disabled={
            clearing || !catalog.sessions.some((session) => session.sandbox)
          }
          onClick={async () => {
            if (
              !window.confirm(
                "Clear all sandbox sessions and their ratings? Real responses will be retained.",
              )
            )
              return;
            setClearing(true);
            setError("");
            try {
              await api("/sandbox", "DELETE");
              await reload();
            } catch (error) {
              setError(message(error));
            } finally {
              setClearing(false);
            }
          }}
        >
          {clearing ? "Clearing…" : "Clear sandbox sessions and ratings"}
        </button>
      </section>
    </>
  );
}
