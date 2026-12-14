const { app, BrowserWindow } = require("electron");
const { spawn } = require("child_process");
const path = require("path");

let apiProcess;

function startApi() {
  const backend = path.join(__dirname, "..", "backend", "server.py");
  apiProcess = spawn("python3", [backend], {
    cwd: path.join(__dirname, ".."),
    env: { ...process.env, QIGUA_DATA_DIR: path.join(app.getPath("userData"), "data") },
    stdio: "inherit",
  });
}

function createWindow() {
  const window = new BrowserWindow({
    width: 1440,
    height: 960,
    minWidth: 1120,
    minHeight: 760,
    backgroundColor: "#f4efe7",
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  const url = process.env.QIGUA_DEV_URL || "http://127.0.0.1:5173";
  window.loadURL(url);
}

app.whenReady().then(() => {
  startApi();
  createWindow();
  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on("window-all-closed", () => {
  if (apiProcess) apiProcess.kill();
  if (process.platform !== "darwin") app.quit();
});

app.on("before-quit", () => {
  if (apiProcess) apiProcess.kill();
});
