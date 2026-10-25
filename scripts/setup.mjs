import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { delimiter, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

export const root = fileURLToPath(new URL("../", import.meta.url));
export const python = join(
  root,
  ".venv",
  process.platform === "win32" ? "Scripts/python.exe" : "bin/python",
);
const tools = join(root, ".runtime", "bootstrap");

function probe(command, args = [], options = {}) {
  return spawnSync(command, args, { cwd: root, encoding: "utf8", ...options });
}

function run(command, args, options = {}) {
  const result = probe(command, args, { stdio: "inherit", ...options });
  if (result.error || result.status !== 0) {
    throw new Error(
      result.error?.message ||
        `${command} failed (exit ${result.status}). Fix the reported error and run npm install again.`,
    );
  }
}

function uv() {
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
    if (probe(command, [...args, "-m", "pip", "--version"]).status !== 0)
      continue;
    console.log("Installing the local Python bootstrap tool…");
    run(command, [
      ...args,
      "-m",
      "pip",
      "install",
      "--upgrade",
      "--disable-pip-version-check",
      "--target",
      tools,
      "uv==0.13.5",
    ]);
    return { command, args: [...args, "-m", "uv"], options: { env } };
  }
  throw new Error(
    "Setup needs uv or a Python installation with pip. Install Python from python.org, then run npm install again. STUDY_PYTHON can select its executable.",
  );
}

export function ensurePython(force = false) {
  const installed =
    existsSync(python) &&
    probe(python, [
      "-c",
      [
        "import importlib.util, pathlib, sys",
        "assert sys.version_info >= (3, 11)",
        "assert all(importlib.util.find_spec(name) is not None for name in ('fastapi', 'uvicorn', 'numpy', 'pandas', 'matplotlib', 'soundfile', 'httpx'))",
        "import app",
        `assert pathlib.Path(app.__file__).resolve() == pathlib.Path(${JSON.stringify(join(root, "backend", "app", "__init__.py"))})`,
      ].join("; "),
    ]).status === 0;
  if (installed && !force) return;
  const tool = uv();
  if (!existsSync(python)) {
    console.log("Creating .venv with Python 3.12 (downloaded if necessary)…");
    run(
      tool.command,
      [...tool.args, "venv", "--python", "3.12", "--seed", join(root, ".venv")],
      tool.options,
    );
  }
  console.log("Installing Python application dependencies…");
  run(
    tool.command,
    [
      ...tool.args,
      "pip",
      "install",
      "--python",
      python,
      "-r",
      join(root, "requirements.lock"),
      "-e",
      root,
    ],
    tool.options,
  );
  console.log("Python environment ready.");
}

export function ensureFrontend() {
  if (existsSync(join(root, "node_modules", "vite", "bin", "vite.js"))) return;
  console.log("Installing frontend dependencies…");
  const npm = process.env.npm_execpath;
  if (npm) run(process.execPath, [npm, "install"]);
  else
    run(process.platform === "win32" ? "npm.cmd" : "npm", ["install"], {
      shell: process.platform === "win32",
    });
}

if (
  process.argv[1] &&
  pathToFileURL(resolve(process.argv[1])).href === import.meta.url
) {
  try {
    ensurePython(true);
  } catch (error) {
    console.error(`Setup failed: ${error.message}`);
    process.exitCode = 1;
  }
}
