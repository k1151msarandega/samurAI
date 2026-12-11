/** Stop the uvicorn process started in global-setup. */
export default async function globalTeardown() {
  const pid = Number(process.env._UVICORN_PID);
  if (!pid) return;
  try {
    if (process.platform === "win32") {
      const { execSync } = await import("child_process");
      execSync(`taskkill /T /F /PID ${pid}`, { stdio: "ignore" });
    } else {
      process.kill(-pid, "SIGTERM");
    }
    console.log(`\n[e2e] uvicorn (pid ${pid}) stopped`);
  } catch (e) {
    console.warn(`\n[e2e] could not stop uvicorn (pid ${pid}): ${(e as Error).message}`);
  }
}
