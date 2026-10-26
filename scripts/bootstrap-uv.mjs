import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { chmodSync, createWriteStream, mkdirSync, readFileSync, rmSync } from "node:fs";
import { join } from "node:path";
import { Readable, Transform } from "node:stream";
import { pipeline } from "node:stream/promises";
import { fileURLToPath } from "node:url";

const version = "0.13.5";
const destination = fileURLToPath(new URL("../.runtime/bootstrap/bin/", import.meta.url));
const architecture = { x64: "x86_64", arm64: "aarch64" }[process.arch];
const platform = {
  darwin: "apple-darwin",
  win32: "pc-windows-msvc",
  linux: process.report.getReport().header.glibcVersionRuntime
    ? "unknown-linux-gnu"
    : "unknown-linux-musl",
}[process.platform];

try {
  if (!architecture || !platform) {
    throw new Error(`No bundled Python bootstrap is available for ${process.platform}/${process.arch}. Install uv for this platform and retry npm run install.`);
  }
  const target = `uv-${architecture}-${platform}`;
  const archiveName = `${target}.${process.platform === "win32" ? "zip" : "tar.gz"}`;
  const archive = join(destination, archiveName);
  const base = `https://github.com/astral-sh/uv/releases/download/${version}/${archiveName}`;
  mkdirSync(destination, { recursive: true });
  console.log(`[setup] Downloading local uv ${version} for ${process.platform}/${process.arch}…`);
  const response = await fetch(base, { signal: AbortSignal.timeout(600000) });
  if (!response.ok) throw new Error(`uv download returned HTTP ${response.status}: ${base}`);
  const total = Number(response.headers.get("content-length"));
  let received = 0;
  let lastPercentage = -5;
  let lastUpdate = 0;
  const progress = new Transform({
    transform(chunk, encoding, done) {
      received += chunk.length;
      const percent = total ? Math.floor(100 * received / total) : null;
      if ((percent !== null && percent >= lastPercentage + 5) || Date.now() - lastUpdate >= 5000) {
        console.log(`[setup] uv download: ${percent === null ? "" : `${percent}% — `}${(received / 1048576).toFixed(1)} MiB${total ? ` / ${(total / 1048576).toFixed(1)} MiB` : ""}`);
        lastPercentage = percent ?? lastPercentage;
        lastUpdate = Date.now();
      }
      done(null, chunk);
    },
  });
  await pipeline(Readable.fromWeb(response.body), progress, createWriteStream(archive));
  const checksum = await fetch(`${base}.sha256`, { signal: AbortSignal.timeout(30000) });
  if (!checksum.ok) throw new Error(`uv checksum download returned HTTP ${checksum.status}`);
  const expected = (await checksum.text()).trim().split(/\s+/)[0];
  const actual = createHash("sha256").update(readFileSync(archive)).digest("hex");
  if (!/^[a-f0-9]{64}$/i.test(expected) || expected !== actual) {
    throw new Error("uv archive checksum did not match. Retry npm run install to download it again.");
  }
  console.log("[setup] uv download: 100% — checksum verified. Extracting…");
  const extraction = process.platform === "win32"
    ? spawnSync("powershell.exe", [
      "-NoProfile", "-NonInteractive", "-Command",
      "Expand-Archive -LiteralPath $env:STUDY_UV_ARCHIVE -DestinationPath $env:STUDY_UV_DESTINATION -Force",
    ], { stdio: "inherit", env: { ...process.env, STUDY_UV_ARCHIVE: archive, STUDY_UV_DESTINATION: destination } })
    : spawnSync("tar", ["-xzf", archive, "-C", destination, "--strip-components=1"], { stdio: "inherit" });
  if (extraction.error || extraction.status !== 0) {
    throw new Error(extraction.error?.message ?? `uv archive extraction failed (exit ${extraction.status}). ${process.platform === "win32" ? "PowerShell" : "tar"} must be available.`);
  }
  const executable = join(destination, process.platform === "win32" ? "uv.exe" : "uv");
  if (process.platform !== "win32") chmodSync(executable, 0o755);
  const check = spawnSync(executable, ["--version"], { stdio: "inherit" });
  if (check.error || check.status !== 0) throw new Error("The downloaded uv executable could not run on this machine.");
  rmSync(archive);
  console.log("[setup] Local Python bootstrap ready.");
} catch (error) {
  console.error(`Python bootstrap failed: ${error.message}`);
  process.exitCode = 1;
}
