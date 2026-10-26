import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { delimiter, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

if (Number(process.versions.node.split(".")[0]) < 22) {
  console.error("[setup] Node.js 22 or newer is required. Install a supported Node.js version and retry.");
  process.exit(1);
}

export const root = fileURLToPath(new URL("../", import.meta.url));
export const python = join(
  root,
  ".venv",
  process.platform === "win32" ? "Scripts/python.exe" : "bin/python",
);
const tools = join(root, ".runtime", "bootstrap");
process.env.UV_PYTHON_INSTALL_DIR ??= join(root, ".runtime", "python");

function probe(command, args = [], options = {}) {
  return spawnSync(command, args, { cwd: root, encoding: "utf8", ...options });
}

function run(command, args, options = {}) {
  const result = probe(command, args, { stdio: "inherit", ...options });
  if (result.error || result.status !== 0) {
    throw new Error(
      result.error?.message ||
        `${command} failed (exit ${result.status}). Fix the reported error and run npm run install again.`,
    );
  }
}

function uv() {
  const local = join(tools, "bin", process.platform === "win32" ? "uv.exe" : "uv");
  if (probe(local, ["--version"]).status === 0)
    return { command: local, args: [], options: {} };
  if (probe("uv", ["--version"]).status === 0)
    return { command: "uv", args: [], options: {} };
  const env = {
    ...process.env,
    PYTHONPATH: [tools, process.env.PYTHONPATH].filter(Boolean).join(delimiter),
  };
  const candidates = process.env.STUDY_PYTHON
    ? [[process.env.STUDY_PYTHON, []]]
    : [
        [python, []],
        ["python3", []],
        ["python", []],
        ["py", ["-3"]],
      ];
  for (const [command, args] of candidates) {
    if (
      probe(command, [...args, "-m", "uv", "--version"], { env }).status === 0
    ) {
      return { command, args: [...args, "-m", "uv"], options: { env } };
    }
  }
  run(process.execPath, [fileURLToPath(new URL("./bootstrap-uv.mjs", import.meta.url))]);
  return { command: local, args: [], options: {} };
}

export function ensurePython(force = false) {
  const installed =
    existsSync(python) &&
    probe(python, [
      "-c",
      [
        "import importlib.util, pathlib, sys",
        "assert sys.version_info >= (3, 11)",
        "assert all(importlib.util.find_spec(name) is not None for name in ('fastapi', 'uvicorn', 'numpy', 'pandas', 'matplotlib', 'soundfile', 'httpx', 'torch', 'transformers', 'huggingface_hub', 'librosa', 'loralib'))",
        "import app",
        `assert pathlib.Path(app.__file__).resolve() == pathlib.Path(${JSON.stringify(join(root, "backend", "app", "__init__.py"))})`,
      ].join("; "),
    ]).status === 0;
  if (installed && !force) return;
  const existingTorch = existsSync(python) && probe(python, ["-c", "import torch"]).status === 0;
  if (process.platform === "darwin" && process.arch === "x64" && !existingTorch) {
    throw new Error("Current PyTorch 2.6+ packages do not provide Intel macOS wheels. Automatic model setup requires Apple Silicon on macOS, or a supported Windows/Linux machine.");
  }
  const cpuBackend = !existingTorch && ["linux", "win32"].includes(process.platform);
  const tool = uv();
  if (!existsSync(python)) {
    console.log("Creating .venv with Python 3.12 (downloaded if necessary)…");
    run(
      tool.command,
      [...tool.args, "venv", "--python", "3.12", "--seed", join(root, ".venv")],
      tool.options,
    );
  }
  console.log("[setup] Installing Python application and model packages (live package progress follows)…");
  run(
    tool.command,
    [
      ...tool.args,
      "pip",
      "install",
      "--python",
      python,
      ...(cpuBackend ? ["--torch-backend", "cpu"] : []),
      "-r",
      join(root, "requirements.lock"),
      "-e",
      `${root}[models]`,
    ],
    tool.options,
  );
  console.log("[setup] Python and model packages ready.");
}

export function ensureFrontend(force = false) {
  if (!force && existsSync(join(root, "node_modules", "vite", "bin", "vite.js"))) return;
  console.log("Installing frontend dependencies…");
  const npm = process.env.npm_execpath;
  if (npm) run(process.execPath, [npm, "install", "--ignore-scripts", "--progress", "--no-audit", "--no-fund"]);
  else
    run(process.platform === "win32" ? "npm.cmd" : "npm", ["install", "--ignore-scripts", "--progress", "--no-audit", "--no-fund"], {
      shell: process.platform === "win32",
    });
}

export function ensureModels() {
  console.log("[setup] Checking model files on disk…");
  run(python, ["-u", "-m", "app.model_assets"], {
    env: {
      ...process.env,
      PYTHONUNBUFFERED: "1",
      HF_HUB_DISABLE_XET: "1",
      HF_HUB_ENABLE_HF_TRANSFER: "0",
      HF_HUB_DISABLE_PROGRESS_BARS: "1",
    },
  });
}

if (
  process.argv[1] &&
  pathToFileURL(resolve(process.argv[1])).href === import.meta.url
) {
  try {
    if (process.argv.includes("--install") && process.env.npm_command !== "install" && process.env.npm_command !== "ci") ensureFrontend(true);
    ensurePython(true);
    ensureModels();
    console.log("[setup] Installation complete. Start the app with npm run app.");
  } catch (error) {
    console.error(`Setup failed: ${error.message}`);
    process.exitCode = 1;
  }
}
