# Changelog

All notable changes to MCP PathLens are documented here. This project follows
[Semantic Versioning](https://semver.org/).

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
