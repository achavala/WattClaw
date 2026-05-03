# WattClaw VS Code extension

Three commands:
- **WattClaw: Scan repo** — runs `wattclaw scan`
- **WattClaw: Benchmark task** — prompts for a task, runs `wattclaw bench`, shows the AI Coding Power Bill in a webview
- **WattClaw: Open Power Bill** — runs `wattclaw report --json`, renders cards

## Develop

```bash
cd extensions/vscode
npm install
npm run compile
# F5 in VS Code to launch the extension dev host
```

The extension shells out to the `wattclaw` CLI (configurable via `wattclaw.binary`). It does not bundle Python.
