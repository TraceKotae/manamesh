"""DM/player analysis post-processing stage.

After session notes are committed, this stage sends the full merged transcript
to the claude pod (fable/max — the old worker used its heaviest model here
too) to produce:
  - DM Analysis (mode "dm") or Player-Side Analysis (mode "player")
  - Table Dynamics (always)

Both documents land in the avernus-dm-vault repo under
``vault/session-analysis/{analysis-dir}/`` — the analysis dir keeps the
PRE-pipeline campaign names (config.ANALYSIS_DIRS) so the delta-tracking
context reads the analyses already in the vault.

Ported from the old pipeline (processing-service/dm_analysis.py @ 921df47);
the mode now arrives explicitly (the per-repo ANALYSIS_MODE CI variable
replaces the old CAMPAIGN_ANALYSIS_MODE map) and this module only WRITES into
a checkout — the clone/branch/MR mechanics live in app.cli (main is protected
everywhere, so analysis merges through the same MR door as sessions).
"""

import logging
from pathlib import Path

from app import claudeclient, config

logger = logging.getLogger(__name__)

SEPARATOR = "===TABLE_DYNAMICS==="

_PROMPT_PATH = config.PROMPTS_DIR / "dm-analysis-prompt.txt"

# Mode-specific instruction blocks injected into the prompt template
_DM_MODE_INSTRUCTIONS = """\
You are analyzing this session from the perspective of the DM (player1). Produce:

**Document 1: DM Analysis**

### Transcript Format
State whether this is a Craig recording (speaker markers) or OBS recording (no markers).

### Session Arc & Pacing
How did the session flow? Map the arc: opening, rising action, climax, denouement. \
Were there dead spots, rushed sections, or well-timed beats? Did the session feel \
like it had a satisfying shape?

### NPC Voicing & Characterization
How distinct were NPC voices? Were NPCs memorable? Did any fall flat? \
Which NPCs got the strongest player reactions?

### Prepared vs. Improvised
What appeared to be prepared content vs. improvised? How seamlessly did you \
transition between the two? Did improv moments land?

### Player Engagement Response
How did players respond to your scenes? Which moments generated the most \
engagement? Which fell flat or got talked over?

### Rules & Mechanics
Any rules calls that were particularly smooth or awkward? Did mechanics enhance \
or interrupt the flow?

### What Worked Well
Specific moments that landed — cite transcript evidence. What made them work?

### Areas for Growth
Honest, constructive observations specific to THIS session. Not generic DM advice — \
what could you specifically have done differently, and why?

### Deltas from Previous Sessions
If previous analyses are provided, note what improved, what regressed, and what \
patterns are consistent. If no previous analyses exist, skip this section.

Write in second person ("you") addressing the DM directly. Be specific and cite \
transcript moments. Be honest — this is private self-reflection, not a performance review."""

_PLAYER_MODE_INSTRUCTIONS = """\
You are analyzing this session from the perspective of player1, who plays **Snap** \
in this campaign. Produce:

**Document 1: Player-Side Analysis**

### Transcript Format
State whether this is a Craig recording (speaker markers) or OBS recording (no markers).

### Roleplay Engagement
How actively did Snap engage? Were there moments of strong characterization? \
Did Snap stay in character or break character frequently?

### Party Contribution
What did Snap contribute to group decisions, combat tactics, puzzle solving, \
social encounters? Was the contribution meaningful or passive?

### Spotlight Sharing
Did Snap take appropriate space — neither dominating nor fading into the background? \
Were there moments where Snap stepped back to let others shine, or moments where \
Snap could have spoken up?

### Character Voice & Consistency
How consistent was Snap's personality and voice? Were there moments that felt \
particularly in-character or out-of-character?

### Character Growth Moments
Any moments that advanced Snap's arc, relationships, or personal story? \
Opportunities taken or missed?

### What Worked Well
Specific highlights of Snap's play this session — cite transcript evidence.

### Missed Opportunities
Moments where Snap could have engaged more, differently, or more memorably. \
Not criticism — constructive observation for future sessions.

### Deltas from Previous Sessions
If previous analyses are provided, note changes in engagement patterns, \
character development, and play style. If no previous analyses exist, skip this section.

Write in second person ("you") addressing the player directly. Be specific and cite \
transcript moments. Be honest — this is private self-reflection."""


def analysis_dir_name(campaign: str) -> str:
    """The vault subdirectory for a campaign's analyses (pre-pipeline names)."""
    return config.ANALYSIS_DIRS.get(campaign, campaign)


def analysis_filenames(date_str: str, mode: str) -> tuple[str, str]:
    """(primary, table-dynamics) filenames for one session's analysis."""
    if mode == "dm":
        return f"{date_str}_dm-analysis.md", f"{date_str}_table-dynamics.md"
    return f"{date_str}_player-analysis.md", f"{date_str}_table-dynamics.md"


def run_analysis_stage(
    transcript: str,
    campaign: str,
    date_str: str,
    mode: str,
    vault_path: Path,
) -> list[str]:
    """Generate both analysis documents and write them into a dm-vault checkout.

    Returns the list of repo-relative paths written; empty when ``mode`` does
    not request analysis. The caller owns commit/push/MR.
    """
    if mode not in ("dm", "player"):
        logger.info(f"Analysis: mode '{mode}' requests no analysis, skipping")
        return []

    adir = analysis_dir_name(campaign)

    # Load previous analyses for delta tracking
    previous = _load_previous_analyses(vault_path, adir)

    prompt = _build_analysis_prompt(transcript, campaign, date_str, mode, previous)
    logger.info(
        f"Analysis: calling claude pod for {campaign} ({mode} mode), "
        f"prompt={len(prompt)} chars"
    )
    response = _call_claude_for_analysis(prompt)

    primary_md, dynamics_md = _parse_analysis_response(response, mode)

    primary_filename, dynamics_filename = analysis_filenames(date_str, mode)
    primary_path = f"{config.VAULT_DIR}/session-analysis/{adir}/{primary_filename}"
    dynamics_path = f"{config.VAULT_DIR}/session-analysis/{adir}/{dynamics_filename}"

    for rel, content in ((primary_path, primary_md), (dynamics_path, dynamics_md)):
        target = vault_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    logger.info(f"Analysis: wrote {primary_path} and {dynamics_path}")
    return [primary_path, dynamics_path]


def _load_previous_analyses(
    vault_path: Path,
    analysis_dir: str,
    limit: int = 3,
) -> str:
    """Load the last N analysis files for delta tracking.

    Scans vault/session-analysis/{analysis_dir}/ for *_dm-analysis.md or
    *_player-analysis.md files, sorted by date descending.
    Returns their content concatenated (truncated per file to ~3000 chars).
    Returns empty string if no previous analyses exist.
    """
    scan_dir = vault_path / config.VAULT_DIR / "session-analysis" / analysis_dir
    if not scan_dir.exists():
        return ""

    # Find primary analysis files (dm or player, not table-dynamics)
    files = sorted(
        [
            f for f in scan_dir.glob("*_*-analysis.md")
            if "table-dynamics" not in f.name
        ],
        reverse=True,
    )

    if not files:
        return ""

    parts = []
    for f in files[:limit]:
        try:
            content = f.read_text(encoding="utf-8")
            if len(content) > 3000:
                content = content[:3000] + "\n...[truncated]..."
            parts.append(f"### {f.stem}\n{content}")
        except Exception as e:
            logger.warning(f"Failed to read previous analysis {f}: {e}")

    return "\n\n---\n\n".join(parts)


def _build_analysis_prompt(
    transcript: str,
    campaign: str,
    date_str: str,
    mode: str,
    previous_analyses: str,
) -> str:
    """Load the prompt template and substitute placeholders."""
    template = _PROMPT_PATH.read_text(encoding="utf-8")

    if mode == "dm":
        mode_instructions = _DM_MODE_INSTRUCTIONS
    else:
        mode_instructions = _PLAYER_MODE_INSTRUCTIONS

    if not previous_analyses:
        previous_analyses = "No previous analyses available — this is the first session being analyzed."

    prompt = template.replace("{mode}", mode)
    prompt = prompt.replace("{mode_instructions}", mode_instructions)
    prompt = prompt.replace("{campaign}", campaign)
    prompt = prompt.replace("{date}", date_str)
    prompt = prompt.replace("{transcript}", transcript)
    prompt = prompt.replace("{previous_analyses}", previous_analyses)

    return prompt


def _call_claude_for_analysis(prompt: str) -> str:
    """One analysis generation against the claude pod (fable/max)."""
    logger.info(f"Calling claude pod for analysis (prompt length={len(prompt)})")
    result = claudeclient.generate(
        prompt,
        url=config.CLAUDE_URL,
        model=config.CLAUDE_ANALYSIS_MODEL,
        effort=config.CLAUDE_ANALYSIS_EFFORT,
        gen_timeout=config.CLAUDE_GEN_TIMEOUT,
        read_timeout=config.CLAUDE_READ_TIMEOUT,
        retries=config.CLAUDE_RETRIES,
        backoff=config.CLAUDE_RETRY_BACKOFF,
    )
    return result.text


def _parse_analysis_response(response: str, mode: str) -> tuple[str, str]:
    """Split a single LLM response into two separate markdown documents.

    The prompt instructs the LLM to use ===TABLE_DYNAMICS=== as separator.

    Returns (primary_analysis, table_dynamics).
    Raises ValueError if the separator is not found or either part is empty.
    """
    if SEPARATOR not in response:
        raise ValueError(
            f"Analysis response missing separator '{SEPARATOR}'. "
            f"Response length: {len(response)} chars"
        )

    parts = response.split(SEPARATOR, 1)
    primary = parts[0].strip()
    dynamics = parts[1].strip()

    if not primary:
        raise ValueError("Primary analysis section is empty")
    if not dynamics:
        raise ValueError("Table dynamics section is empty")

    return primary, dynamics
