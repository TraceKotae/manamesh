# modules/claude-code-settings.nix — what the system itself tells every Claude Code CLI in a container on
# msa2 ([[claude-code-telemetry]], ADR-0030's amendment of 2026-12-04): Claude Code's managed settings, the
# file the CLI reads above every other settings file and that nothing in a user's own settings overrides —
# whatever environment its caller builds, and whoever runs it: a unit, the worker's curated environment
# (app/obsidianai/src/worker/claude/runner.py), or a hand run in `machinectl shell`.
#
# ⭐ NO NONESSENTIAL TRAFFIC. Left alone, the CLI reports how it is used, and its errors, to Datadog's
# intakes (`http-intake.logs.us5.datadoghq.com`, `browser-intake-us5-datadoghq.com`) whenever it talks to the
# Anthropic API directly, as every CLI on msa2 does — a third party reading what no ADR admitted, where the
# estate lets one carry ciphertext at most. `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` turns off both, with feature flags,
# release notes and availability checks: the agent box's switch (ADR-0095 §3). code.claude.com's
# managed-settings page sets such a switch in this file's `env` block, and msa2's own CLI, 2.1.332, starts
# with `analytics_disabled: true` in its init event from this file alone, where it starts with `false`
# without it (measured 2026-12-04, no network, a throwaway home).
#
# BOTH LAYERS (Daniel, 2026-12-04): each unit that runs the CLI carries the same switch in its own environment
# too, so either alone holds. `checks.claude-code-settings` refuses a container on msa2 that carries the CLI
# without this file, or a unit there that runs it without the switch; obsidianai's worker fails a run whose
# init event says otherwise (`_check_telemetry`). The agent box writes managed settings of its own
# (app/obsidianai-box/default.nix) and carries the switch in its job's environment; its hourly self-test
# reads the init event.
#
# Imported inside each container that carries the CLI: app/claude, app/claude-usage, app/obsidianai.
{ ... }:
{
  environment.etc."claude-code/managed-settings.json".text = builtins.toJSON {
    env.CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC = "1";
  };
}
