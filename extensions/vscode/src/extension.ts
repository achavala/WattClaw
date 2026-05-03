import { exec } from "child_process";
import * as path from "path";
import * as vscode from "vscode";

function repoRoot(): string | undefined {
  return vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
}

function bin(): string {
  return vscode.workspace.getConfiguration("wattclaw").get<string>("binary") ?? "wattclaw";
}

function run(args: string[], cwd: string): Promise<{ stdout: string; stderr: string; code: number }> {
  return new Promise((resolve) => {
    const cmd = `${bin()} ${args.map((a) => JSON.stringify(a)).join(" ")}`;
    exec(cmd, { cwd, maxBuffer: 32 * 1024 * 1024 }, (err, stdout, stderr) => {
      resolve({ stdout, stderr, code: err ? (err as any).code ?? 1 : 0 });
    });
  });
}

async function withProgress<T>(title: string, task: () => Promise<T>): Promise<T> {
  return vscode.window.withProgress(
    { location: vscode.ProgressLocation.Notification, title, cancellable: false },
    async () => task(),
  );
}

async function scanCmd() {
  const root = repoRoot();
  if (!root) { vscode.window.showErrorMessage("Open a folder first."); return; }
  const r = await withProgress("WattClaw: scanning…", () => run(["scan", root], root));
  if (r.code !== 0) { vscode.window.showErrorMessage(r.stderr || "scan failed"); return; }
  vscode.window.showInformationMessage("WattClaw scan complete.");
}

async function benchCmd() {
  const root = repoRoot();
  if (!root) { vscode.window.showErrorMessage("Open a folder first."); return; }
  const task = await vscode.window.showInputBox({
    prompt: "Describe the coding task to benchmark",
  });
  if (!task) { return; }
  const r = await withProgress(`WattClaw: bench '${task}'`,
    () => run(["bench", task, "--repo", root], root));
  if (r.code !== 0) { vscode.window.showErrorMessage(r.stderr || "bench failed"); return; }
  showHtml("WattClaw — bench", `<pre>${escapeHtml(r.stdout)}</pre>`);
}

async function reportCmd() {
  const root = repoRoot();
  if (!root) { vscode.window.showErrorMessage("Open a folder first."); return; }
  const r = await run(["report", "--repo", root, "--json"], root);
  if (r.code !== 0) { vscode.window.showErrorMessage(r.stderr || "report failed"); return; }
  let data: any = {};
  try { data = JSON.parse(r.stdout); } catch { /* fall through */ }
  const html = renderReport(data, r.stdout);
  showHtml("WattClaw — Power Bill", html);
}

function renderReport(data: any, raw: string): string {
  const card = (label: string, value: string) =>
    `<div class="card"><div class="label">${escapeHtml(label)}</div>` +
    `<div class="value">${escapeHtml(value)}</div></div>`;
  if (!data || typeof data !== "object") {
    return `<pre>${escapeHtml(raw)}</pre>`;
  }
  return `
    <h1>WattClaw Power Bill</h1>
    <div class="grid">
      ${card("Events", String(data.events ?? "—"))}
      ${card("AI spend", `$${(data.cost_usd ?? 0).toFixed(4)}`)}
      ${card("Failed-attempt spend", `$${(data.failed_cost_usd ?? 0).toFixed(4)}`)}
      ${card("Frontier avoidance",
        `${(((data.frontier_avoidance_rate ?? 0) * 100).toFixed(1))}%`)}
      ${card("Local resolution",
        `${(((data.local_resolution_rate ?? 0) * 100).toFixed(1))}%`)}
      ${card("Cloud exposure (avg)",
        `${(data.avg_cloud_exposure_pct ?? 0).toFixed(2)}%`)}
      ${card("Energy kWh (mid)",
        `${(data.energy_kwh_mid_total ?? 0).toFixed(4)}`)}
    </div>
  `;
}

function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" } as any
  )[c]);
}

function showHtml(title: string, body: string) {
  const panel = vscode.window.createWebviewPanel(
    "wattclaw", title, vscode.ViewColumn.One, { enableScripts: false },
  );
  panel.webview.html = `<!doctype html><html><head><style>
    body{font-family:-apple-system,sans-serif;color:#1a1f2c;background:#f7f8fb;padding:1.5rem}
    .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:.6rem}
    .card{background:#fff;border:1px solid #e3e7ee;border-radius:10px;padding:.8rem 1rem}
    .label{color:#5b6478;font-size:.78rem;text-transform:uppercase;letter-spacing:.04em}
    .value{font-size:1.2rem;font-weight:600;margin-top:.2rem}
    pre{background:#fff;border:1px solid #e3e7ee;border-radius:8px;padding:.7rem;overflow:auto}
  </style></head><body>${body}</body></html>`;
}

export function activate(context: vscode.ExtensionContext) {
  context.subscriptions.push(
    vscode.commands.registerCommand("wattclaw.scan", scanCmd),
    vscode.commands.registerCommand("wattclaw.bench", benchCmd),
    vscode.commands.registerCommand("wattclaw.report", reportCmd),
  );
}

export function deactivate() {}
