# Changelog

All notable changes to MCP PathLens are documented here. This project follows
[Semantic Versioning](https://semver.org/).

## [1.2.0] - 2026-12-29

[English and Chinese release notes · 中英文更新说明](RELEASES/v1.2.0.md)

- Add Cline and Roo Code usage analytics, reading per-request token counters from editor task message files.
- Discover Cline and Roo Code storage across Documents/Cline, ~/.cline and VS Code / Code - Insiders globalStorage folders.
- Count cache read and write tokens for Cline-family requests and deduplicate repeated request counters.

## [1.1.0] - 2026-12-26

[English and Chinese release notes · 中英文更新说明](RELEASES/v1.1.0.md)

- Expand the offline rate library from 20 to 37 models and recognize provider prefixes, selected aliases and date suffixes.
- Review missing prices from the dashboard and preview channel multipliers before saving custom rates.
- Add local CNY conversion, monthly subscription comparisons and a shared settings window.

## [1.0.0] - 2026-12-26

[English and Chinese release notes · 中英文更新说明](RELEASES/v1.0.0.md)

- Ship a per-user Windows MSI alongside the portable ZIP with SHA-256 checksums.
- Add manual and optional daily GitHub update checks, a new app icon, rounded controls and improved trend charts.

- Show model share labels, daily comparisons and the remaining budget on the dashboard.
- Recalculate date ranges at midnight and skip rendering hidden usage views.
- Pause pricing when saved rates cannot be read. Refresh to retry after recovery.
- Distinguish Claude responses without IDs that share timestamps and totals across models.

- Start on an all-client dashboard with seven-day token and cost trends, monthly model shares and an optional USD budget.
- Add opt-in five-minute refresh and a Windows tray icon with today's token total.

- Match 20 exact model IDs to offline reference rates, with per-client overrides and CSV estimates.
- Compare adjacent 1, 7 and 30 day periods and project current-month usage and cost.

- Show the percentage of tokens included in the estimated subtotal and the exact number excluded when editing rates.
- Keep date and project filters when switching clients. Restore the local dashboard after leaving the offline demo.

## [0.9.0] - 2026-12-24

### Added

- Multi-client token usage for Codex, Claude Code, Gemini CLI and OpenCode, with
  per-client and combined views.
- Locally configurable model price cards and token cost estimates, including
  cache read, cache write and net savings.
- AI annual report and a shareable activity-rhythm PNG poster.
- Editable cost model and clearer coverage reporting in CSV exports.

### Changed

- Unified the usage dashboard around client selection, period filters and model
  ranking.

### Known limitations

- Configuration diagnostics target Codex TOML only.
- Gemini CLI parsing is covered by fixtures and still needs more real-world
  samples.
- Cost figures are estimates from user-entered unit prices and exclude
  subscription tiers and other charges.

## [0.8.0] - 2026-12-24

### Added

- Hourly token charts, consecutive-day activity streaks and a shareable rhythm
  poster.

## [0.7.0] - 2026-12-24

### Added

- Local annual usage reports with preview and PNG export.

## [0.6.0] - 2026-12-24

### Added

- Interactive annual heatmap and project/session usage rankings.

## [0.5.0] - 2026-12-24

### Added

- Local Codex token usage trends, model filtering and CSV summaries.

## [0.4.0] - 2026-12-24

### Added

- Unified diagnostics, baseline history and background API benchmarks.

## [0.3.0] - 2026-12-24

### Added

- Streaming API comparisons, local benchmark history and fresh baseline checks.

## [0.2.0] - 2026-12-24

### Added

- Selectable MCP baseline history, service filters and bilingual light/dark
  views.

## [0.1.0] - 2026-12-24

### Added

- Initial read-only Codex MCP path checks and baseline comparisons.
