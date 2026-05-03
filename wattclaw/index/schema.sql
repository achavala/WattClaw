CREATE TABLE IF NOT EXISTS repo (
  id INTEGER PRIMARY KEY,
  root TEXT NOT NULL UNIQUE,
  scanned_at TEXT NOT NULL,
  summary_json TEXT
);

CREATE TABLE IF NOT EXISTS files (
  id INTEGER PRIMARY KEY,
  repo_id INTEGER NOT NULL REFERENCES repo(id) ON DELETE CASCADE,
  path TEXT NOT NULL,
  language TEXT,
  size_bytes INTEGER,
  loc INTEGER,
  is_test INTEGER DEFAULT 0,
  is_entrypoint INTEGER DEFAULT 0,
  is_sensitive INTEGER DEFAULT 0,
  sha1 TEXT,
  UNIQUE(repo_id, path)
);

CREATE INDEX IF NOT EXISTS idx_files_repo ON files(repo_id);
CREATE INDEX IF NOT EXISTS idx_files_lang ON files(language);

CREATE TABLE IF NOT EXISTS dependencies (
  id INTEGER PRIMARY KEY,
  repo_id INTEGER NOT NULL REFERENCES repo(id) ON DELETE CASCADE,
  src_file TEXT NOT NULL,
  dst_file TEXT NOT NULL,
  kind TEXT
);

CREATE INDEX IF NOT EXISTS idx_deps_src ON dependencies(repo_id, src_file);
CREATE INDEX IF NOT EXISTS idx_deps_dst ON dependencies(repo_id, dst_file);

CREATE TABLE IF NOT EXISTS test_commands (
  id INTEGER PRIMARY KEY,
  repo_id INTEGER NOT NULL REFERENCES repo(id) ON DELETE CASCADE,
  framework TEXT,
  command TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ledger (
  id INTEGER PRIMARY KEY,
  repo_id INTEGER REFERENCES repo(id) ON DELETE CASCADE,
  ts TEXT NOT NULL,
  task TEXT,
  provider TEXT,
  model TEXT,
  prompt_tokens INTEGER DEFAULT 0,
  completion_tokens INTEGER DEFAULT 0,
  cost_usd REAL DEFAULT 0,
  baseline_tokens INTEGER DEFAULT 0,
  baseline_cost_usd REAL DEFAULT 0,
  files_used INTEGER DEFAULT 0,
  files_total INTEGER DEFAULT 0,
  tests_passed INTEGER,
  tests_total INTEGER,
  success INTEGER DEFAULT 0,
  notes TEXT
);

CREATE INDEX IF NOT EXISTS idx_ledger_repo ON ledger(repo_id, ts);

-- ---- Evidence-grade KPI tables (separate from the simple ledger above) ----

CREATE TABLE IF NOT EXISTS events (
  event_id TEXT PRIMARY KEY,
  repo_id INTEGER REFERENCES repo(id) ON DELETE CASCADE,
  commit_sha TEXT,
  task TEXT,
  task_hash TEXT,
  arm TEXT,                       -- 'baseline' | 'wattclaw'
  started_at TEXT NOT NULL,
  completed_at TEXT,
  status TEXT,                    -- 'running' | 'success' | 'failed' | 'aborted'
  pr_number INTEGER,              -- linked GitHub/GitLab PR for cost-per-PR
  issue_key TEXT,                 -- linked Jira/GitHub issue for cost-per-issue
  intent TEXT,                    -- Layer-3 intent classification result
  intent_confidence REAL          -- 0..1 from the classifier
);

CREATE INDEX IF NOT EXISTS idx_events_repo ON events(repo_id, started_at);
CREATE INDEX IF NOT EXISTS idx_events_arm ON events(arm);

CREATE TABLE IF NOT EXISTS model_calls (
  call_id INTEGER PRIMARY KEY,
  event_id TEXT NOT NULL REFERENCES events(event_id) ON DELETE CASCADE,
  ts TEXT NOT NULL,
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  is_local INTEGER DEFAULT 0,
  tier TEXT,                      -- 'local' | 'cheap' | 'mid' | 'frontier'
  input_tokens INTEGER DEFAULT 0,
  cached_input_tokens INTEGER DEFAULT 0,
  output_tokens INTEGER DEFAULT 0,
  tool_calls INTEGER DEFAULT 0,
  latency_ms INTEGER DEFAULT 0,
  cost_usd REAL DEFAULT 0,
  retry_index INTEGER DEFAULT 0,
  success INTEGER DEFAULT 0,
  prompt_hash TEXT,
  response_hash TEXT
);

CREATE INDEX IF NOT EXISTS idx_calls_event ON model_calls(event_id);

CREATE TABLE IF NOT EXISTS context_packets (
  event_id TEXT PRIMARY KEY REFERENCES events(event_id) ON DELETE CASCADE,
  repo_total_files INTEGER DEFAULT 0,
  repo_estimated_tokens INTEGER DEFAULT 0,
  files_selected INTEGER DEFAULT 0,
  files_sent_to_cloud INTEGER DEFAULT 0,
  selected_context_tokens INTEGER DEFAULT 0,
  sensitive_files_blocked INTEGER DEFAULT 0,
  secrets_redacted INTEGER DEFAULT 0,
  cloud_exposure_pct REAL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS test_runs (
  id INTEGER PRIMARY KEY,
  event_id TEXT NOT NULL REFERENCES events(event_id) ON DELETE CASCADE,
  command TEXT NOT NULL,
  passed INTEGER DEFAULT 0,
  failed INTEGER DEFAULT 0,
  duration_ms INTEGER DEFAULT 0,
  log_hash TEXT
);

CREATE INDEX IF NOT EXISTS idx_test_event ON test_runs(event_id);

CREATE TABLE IF NOT EXISTS energy_estimates (
  event_id TEXT PRIMARY KEY REFERENCES events(event_id) ON DELETE CASCADE,
  baseline_kwh_low REAL DEFAULT 0,
  baseline_kwh_mid REAL DEFAULT 0,
  baseline_kwh_high REAL DEFAULT 0,
  actual_kwh_low REAL DEFAULT 0,
  actual_kwh_mid REAL DEFAULT 0,
  actual_kwh_high REAL DEFAULT 0,
  pue_assumption REAL,
  joules_per_input_token REAL,
  joules_per_output_token REAL,
  confidence TEXT,
  assumptions_json TEXT
);

CREATE TABLE IF NOT EXISTS quality_records (
  event_id TEXT PRIMARY KEY REFERENCES events(event_id) ON DELETE CASCADE,
  first_pass_tests_passed INTEGER,
  final_tests_passed INTEGER,
  human_accepted INTEGER,
  rework_required INTEGER,
  rollback_required INTEGER,
  defect_escaped INTEGER,
  files_changed INTEGER,
  blast_radius REAL
);

CREATE TABLE IF NOT EXISTS evidence_packets (
  event_id TEXT PRIMARY KEY REFERENCES events(event_id) ON DELETE CASCADE,
  packet_hash TEXT NOT NULL,
  packet_json TEXT NOT NULL,
  pricing_version TEXT,
  energy_version TEXT,
  generated_at TEXT NOT NULL
);

-- ---- Post-merge quality history (durable across sessions) ----
CREATE TABLE IF NOT EXISTS quality_history (
  id INTEGER PRIMARY KEY,
  repo_id INTEGER REFERENCES repo(id) ON DELETE CASCADE,
  ts TEXT NOT NULL,
  kind TEXT NOT NULL,                       -- 'merge'|'revert'|'defect'|'coverage'
  commit_sha TEXT,
  reverts_sha TEXT,                          -- when kind='revert', the SHA being reverted
  pr_number INTEGER,
  ai_assisted INTEGER DEFAULT 0,             -- 1 if a wattclaw event_id is associated
  event_id TEXT,                             -- link to events.event_id
  coverage_pct REAL,
  defect_severity TEXT,                      -- 'low'|'medium'|'high' for kind='defect'
  notes TEXT
);
CREATE INDEX IF NOT EXISTS idx_qh_repo ON quality_history(repo_id, ts);
CREATE INDEX IF NOT EXISTS idx_qh_kind ON quality_history(repo_id, kind);
CREATE INDEX IF NOT EXISTS idx_qh_sha  ON quality_history(commit_sha);

-- ---- Architecture baseline + audit log ----
CREATE TABLE IF NOT EXISTS arch_baselines (
  id INTEGER PRIMARY KEY,
  repo_id INTEGER REFERENCES repo(id) ON DELETE CASCADE,
  taken_at TEXT NOT NULL,
  edges_json TEXT NOT NULL,                  -- canonical JSON of edges
  layers_json TEXT,                          -- {layer_name: [path_glob, ...]}
  notes TEXT
);

CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  actor TEXT,                                -- subject claim from JWT
  action TEXT NOT NULL,                      -- 'login'|'audit.run'|'policy.update'|...
  target TEXT,                               -- e.g. repo path, event_id
  result TEXT,                               -- 'ok'|'denied'|'error'
  detail TEXT
);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts);
CREATE INDEX IF NOT EXISTS idx_audit_actor ON audit_log(actor);

-- ---- Pilot phase markers (Week 1 baseline → Week 2-3 optimize → Week 4 report) ----
CREATE TABLE IF NOT EXISTS pilots (
  id INTEGER PRIMARY KEY,
  repo_id INTEGER REFERENCES repo(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  started_at TEXT NOT NULL,
  baseline_ended_at TEXT,
  ended_at TEXT,
  status TEXT NOT NULL,                      -- 'baseline' | 'optimizing' | 'completed'
  notes TEXT
);
CREATE INDEX IF NOT EXISTS idx_pilots_repo ON pilots(repo_id);

-- ---- Budget enforcement decisions ----
CREATE TABLE IF NOT EXISTS budget_decisions (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  repo_id INTEGER REFERENCES repo(id) ON DELETE CASCADE,
  task TEXT,
  estimated_cost_usd REAL,
  cap_usd REAL,
  decision TEXT,                              -- 'allow' | 'warn' | 'require_approval' | 'block'
  approved_by TEXT,
  notes TEXT
);
CREATE INDEX IF NOT EXISTS idx_budget_repo ON budget_decisions(repo_id, ts);
