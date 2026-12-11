/** Start uvicorn atlas.api:app (serving web/dist) on PORT and wait for /api/health. */
import { spawn } from "child_process";
import path from "path";
import http from "http";
import { fileURLToPath } from "url";

const PORT = 8788;
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "../../../");

function waitForServer(timeout = 20_000): Promise<void> {
  return new Promise((resolve, reject) => {
    const deadline = Date.now() + timeout;
    const retry = () => (Date.now() > deadline ? reject(new Error(`Server not ready on port ${PORT}`)) : setTimeout(check, 400));
    const check = () => {
      const req = http.get(`http://localhost:${PORT}/api/health`, (res) => (res.statusCode === 200 ? resolve() : retry()));
      req.on("error", retry);
    };
    check();
  });
}

export default async function globalSetup() {
  const python = process.platform === "win32" ? "python" : "python3";
  // detached => its own process group, so teardown can stop it with process.kill(-pid).
  const server = spawn(python, ["-m", "uvicorn", "atlas.api:app", `--port=${PORT}`, "--log-level=warning"], {
    cwd: ROOT, stdio: "ignore", detached: process.platform !== "win32",
  });
  server.unref();
  process.env._UVICORN_PID = String(server.pid);
  await waitForServer();
  console.log(`\n[e2e] uvicorn started on port ${PORT} (pid ${server.pid})`);
}
