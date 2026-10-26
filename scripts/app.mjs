import { spawn } from "node:child_process";
import { createServer } from "node:net";
import { setTimeout as delay } from "node:timers/promises";
import { fileURLToPath } from "node:url";
import { ensureFrontend, ensureModels, ensurePython, python, root } from "./setup.mjs";

process.chdir(root);
const children = [];
let stopping = false;
let forceStop;

function stop(code = 0) {
  if (stopping) return;
  stopping = true;
  process.exitCode = code;
  for (const { child } of children) {
    if (child.exitCode === null && child.signalCode === null) child.kill("SIGTERM");
  }
  forceStop = setTimeout(() => {
    for (const { child } of children) {
      if (child.exitCode === null && child.signalCode === null) child.kill("SIGKILL");
    }
  }, 5000);
  forceStop.unref();
}

process.on("SIGINT", () => stop());
process.on("SIGTERM", () => stop());

function start(name, command, args, cwd = root) {
  const child = spawn(command, args, {
    cwd,
    stdio: "inherit",
    env: { ...process.env, PYTHONUNBUFFERED: "1" },
  });
  children.push({ name, child });
  child.on("error", (error) => {
    console.error(`${name} failed to start: ${error.message}`);
    stop(1);
  });
  child.on("exit", (code, signal) => {
    if (!stopping) {
      console.error(`${name} stopped unexpectedly (${signal ?? `exit ${code}`}).`);
      stop(code || 1);
    }
  });
  child.on("close", () => {
    if (children.every(({ child: other }) => other.exitCode !== null || other.signalCode !== null)) {
      clearTimeout(forceStop);
    }
  });
}

async function checkPort(port) {
  await new Promise((resolve, reject) => {
    const server = createServer();
    server.once("error", (error) => reject(new Error(
      `Cannot use localhost port ${port}: ${error.message}. Stop the other application using this port and run npm run app again.`,
    )));
    server.listen(port, "127.0.0.1", () => server.close(resolve));
  });
}

async function waitForService(name, url) {
  const deadline = Date.now() + 60000;
  let nextStatus = Date.now() + 5000;
  while (!stopping && Date.now() < deadline) {
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(1500) });
      if (response.ok && (await response.json()).status === "ok") {
        if (!stopping) console.log(`${name} ready.`);
        return;
      }
    } catch {
      // Children stream their diagnostic output while their listeners start.
    }
    if (Date.now() >= nextStatus) {
      console.log(`Waiting for ${name.toLowerCase()} to start…`);
      nextStatus = Date.now() + 5000;
    }
    await delay(250);
  }
  if (!stopping) throw new Error(`${name} did not become ready within 60 seconds. Check the service output above.`);
}

try {
  ensureFrontend();
  ensurePython();
  ensureModels();
  if (!stopping) {
    await Promise.all([checkPort(8000), checkPort(5173)]);
    console.log("Starting the API and browser app…");
    start("API", python, [
      "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000",
      "--reload", "--reload-dir", fileURLToPath(new URL("../backend/app/", import.meta.url)),
    ]);
    start("Browser app", process.execPath, [
      fileURLToPath(new URL("../node_modules/vite/bin/vite.js", import.meta.url)),
      "--host", "127.0.0.1", "--port", "5173", "--strictPort",
    ], fileURLToPath(new URL("../frontend/", import.meta.url)));
    await waitForService("API", "http://127.0.0.1:8000/api/health");
    await waitForService("Browser app and API connection", "http://127.0.0.1:5173/api/health");
    if (!stopping) console.log("\nApp ready: http://127.0.0.1:5173\nPress Ctrl+C to stop both services.");
  }
} catch (error) {
  console.error(`Startup failed: ${error.message}`);
  stop(1);
}
