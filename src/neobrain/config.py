"""neoBrain — configuration and source discovery (pydantic settings).

All environment variables are prefixed ``NEOBRAIN_`` (the old ``TIMELINE_*``
names). Host-specific paths that the old config hardcoded (the owner's home
directory) are
now env-driven with empty/sensible defaults — see the PORT-NOTEs below.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict

try:  # optional: load .env if python-dotenv is installed
    from dotenv import load_dotenv

    # PORT-NOTE: the old config loaded .env from the package's repo root
    # (app/..). As an installed package that path is site-packages, so the
    # only stable location is the current working directory.
    load_dotenv(Path.cwd() / ".env")
except Exception:  # pragma: no cover - dotenv is optional for ingest
    pass


# The CLI must resolve the same mind as the daemon: read the repo .env from
# any CWD (before this, a bare `neobrain remember` outside the daemon env
# silently wrote to a stray <cwd>/data/neobrain.db). Real environment
# variables still take precedence over the file.
_REPO_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """neoBrain configuration, read from ``NEOBRAIN_*`` environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="NEOBRAIN_",
        extra="ignore",
        env_file=str(_REPO_ENV) if _REPO_ENV.exists() else None,
    )

    # --- data ---
    # PORT-NOTE: old default was <repo>/data; now cwd-relative per SPEC S1.
    data_dir: Path = Path("./data")

    # PORT-NOTE: old default was the old hardcoded workspace path. Empty
    # means "no workspace": doc groups are empty and repo discovery is off.
    workspace: str = ""

    # --- API / dashboard ---
    api: str = "http://127.0.0.1:9192"

    # --- embeddings (local-first default) ---
    embed_provider: str = "ollama"
    embed_url: str | None = None      # None -> per-provider default below
    embed_model: str | None = None    # None -> per-provider default below
    embed_timeout: float | None = None
    embed_enabled: str = "1"
    # PORT-NOTE: old default was a machine-local JSON path. Now unset by
    # default; only read when configured.
    embed_key_file: str | None = None
    embed_api_key: str = ""

    # --- recall ---
    recall_alpha: float = 2.0

    # --- memory writes (agent-facing quality gate) ---
    # Generic conversation filler ("ok", "thanks", "done") is not a memory.
    # "1" rejects it with a portable error before anything is written; "0"
    # stores whatever the caller sent. Short durable facts still pass.
    remember_quality: str = "1"
    # Minimum significant characters (letters or digits) after stripping.
    # Default is low on purpose: short facts like "use tabs" stay.
    remember_min_chars: int = 3

    # --- rank (deterministic; SPEC §4.2/4.3 — the model has no discretion) ---
    # quality = feedback * decay(recency) * conn(connectivity); see rank.py.
    # Each factor is bounded in [floor, 1] so every one of them can push a
    # memory under the forgetting threshold — including model feedback alone.
    rank_decay_floor: float = 0.35   # recency decay never drops below this
    rank_conn_floor: float = 0.5     # graph connectivity never drops below this
    rank_half_life_days: float = 21.0
    rank_prior_n: float = 10.0       # smoothing prior strength for feedback avg
    rank_ignore_below: float = 0.15  # quality under this = forgetting candidate
    rank_archive_exposure: int = 5   # exposure score over this + low quality -> archived
    # How often the life loop refreshes quality and demotes forgotten atoms.
    # Cadence lives in code + the events table, same as the other phases — not
    # in an OS timer. Default is one day; ``unused`` is deliberately not a rank
    # input (see rank.py), so this pass is what applies age and graph change.
    rank_interval_minutes: int = 1440

    # --- LLM runtime (OpenAI-compatible) ---
    llm_base_url: str = "http://127.0.0.1:4000/v1"
    llm_api_key: str = ""
    # PORT-NOTE (S5 review): the house LiteLLM gateway has no
    # "deepseek/deepseek-flash" — the cheap tier is v4.1-flash (verified against
    # /v1/models). Reasoning models spend a small max_tokens budget on hidden
    # reasoning and return empty content, so give them a real budget.
    llm_model_cheap: str = "deepseek/deepseek-v4.1-flash"
    llm_model_strong: str = "deepseek/deepseek-v4-pro"
    llm_model_decision: str = "cloudflare/clef-flash"

    # --- life loop (SPEC §6: cadence in code+DB, not OS timers) ---
    life_tick_seconds: int = 60
    life_quiet_start: int = 23       # local hour: only perceive during quiet hours
    life_quiet_end: int = 8
    life_perceive_interval_minutes: int = 15
    life_reflect_interval_minutes: int = 30
    life_act_interval_minutes: int = 240
    life_dream_hour: int = 2         # local hour rest() may invoke the dream phases
    life_enabled: str = "1"          # "0" disables the in-daemon life loop

    # --- feature toggles (rituals; editable from the Observatory Settings tab) ---
    # Each gates one ritual in the life loop, independently of the life master
    # switch, so a ritual can be paused without stopping perceive/ingest.
    dreams_enabled: str = "1"         # nightly dream pass (rest phase)
    sandbox_enabled: str = "1"        # nightly counterfactual sandbox (rest phase)
    soul_reflect_enabled: str = "1"   # weekly identity/soul reflection (rest phase)
    consolidate_enabled: str = "1"    # reflect phase: mind.consolidate
    act_enabled: str = "1"            # act phase: one internal thought
    sandbox_timeout_seconds: int = 10 # per-experiment execution timeout in seconds

    # --- dreams / reflect (SPEC §4.4/4.5) ---
    # Empty -> WORKSPACE/DREAMS.md when a workspace is set, else DATA_DIR/DREAMS.md.
    dreams_file: str = ""
    reflect_weekdays: str = "0,2,5"  # 0=Mon … 6=Sun; soul-reflect days (Mon/Wed/Sat, user set 2026-09-30)
    # Char budget for the evidence the reflect pass inlines (DREAMS.md + the
    # recent memory/dreaming/rem notes). Newest entries stay whole; older ones
    # keep their id line and have only their body compacted, so the prompt
    # cannot blow the context window without dropping a referenceable id.
    reflect_context_chars: int = 12000
    # Enforcement for the prompt's "keep SOUL.md about the same length" rule:
    # a reflected SOUL.md edit may grow by at most this many words. Bigger
    # piles (or near-duplicate Core Truths) are rejected by the runner.
    reflect_soul_growth_words: int = 100

    # --- rating watch (bounded observation of memory-rating volume) ---
    # Rides the existing in-process life loop — no OS timer. Once a day at
    # ``rating_watch_hour`` the loop records a rating-volume snapshot and, if
    # agent ratings have stalled at zero, pings the local notifier. Temporary
    # by design: set ``rating_watch_until`` to an end date and it stops after it.
    rating_watch_enabled: str = "0"   # "1" enables the daily snapshot
    rating_watch_days: int = 7        # look-back window for the snapshot
    rating_watch_hour: int = 9        # local hour to run (a waking hour, so a stall alert is not a 2am ping)
    rating_watch_until: str = ""      # ISO date (local); empty = no end; the watch stops after this day
    notify_url: str = "http://127.0.0.1:8788/notify"  # local notifyd; empty disables the ping
    notify_secret: str = ""           # Bearer secret; empty -> read HTTP_SECRET from ~/.config/notify/config

    # --- daemon bind (API + dashboard) ---
    bind: str = "0.0.0.0:9192"

    # --- sources (workspace docs, repos, opencode session DB) ---
    # PORT-NOTE: the old KNOWN_REPOS was a hardcoded host-specific list; now a
    # comma-separated env var, empty by default (os.walk discovery still runs).
    known_repos: str = ""
    # PORT-NOTE: old default was $WORKSPACE/.local/share/opencode/opencode.db
    # (under the old hardcoded workspace path). Now derived from
    # NEOBRAIN_WORKSPACE when set, else None.
    opencode_db: str | None = None


settings = Settings()


def reflect_days() -> set[int]:
    """Weekdays (0=Mon … 6=Sun) the soul-reflect may run on (SPEC §4.5)."""
    days = {
        int(p.strip()) for p in settings.reflect_weekdays.split(",")
        if p.strip().isdigit() and int(p.strip()) <= 6
    }
    return days or {6}

# --- resolved paths -----------------------------------------------------
# DATA_DIR/DB_PATH are resolved once at import from the env: ``data_dir`` is
# env-only (changing it mid-process would move the store out from under an open
# connection), so it is never recomputed by ``apply_overrides``.
DATA_DIR: Path = settings.data_dir.expanduser().resolve()
# PORT-NOTE: DB renamed timeline.db -> neobrain.db (S1 contract).
DB_PATH: Path = DATA_DIR / "neobrain.db"
WORKSPACE: Path | None = None
OPENCODE_DB: Path | None = None


def _derive_workspace() -> None:
    """Recompute the workspace-derived globals (recomputed by ``apply_overrides``)."""
    global WORKSPACE, OPENCODE_DB
    # PORT-NOTE: empty NEOBRAIN_WORKSPACE must NOT resolve to the cwd
    # (Path("").resolve() would), so an unset workspace stays None and doc
    # groups are empty.
    WORKSPACE = Path(settings.workspace).expanduser().resolve() if settings.workspace.strip() else None
    OPENCODE_DB = (
        Path(settings.opencode_db).expanduser()
        if settings.opencode_db
        else (WORKSPACE / ".local/share/opencode/opencode.db") if WORKSPACE else None
    )


# --- embeddings (provider-configurable) --------------------------------
# `ollama` (default): `embeddinggemma` served on the host — memory text never
#   leaves the machine. 768-dim, 2048-token context; CPU inference is slower
#   than a cloud embedder, hence the generous timeout.
# `litellm`: Google `gemini-embedding-2` (3072-dim) reached through the local
#   LiteLLM gateway. NOTE: this sends memory text off-host to Google — approved
#   by the user 2026-09-27 (see INFRA_TIMELINE.md §4a). Kept as an option.
# Switching provider re-embeds everything (the provider is part of the vector's
# model key), so both paths can coexist as an option.
_EMBED_DEFAULTS = {
    "ollama": ("http://127.0.0.1:11434", "embeddinggemma", 180.0),
    # Any OpenAI-compatible server: set the URL + model yourself.
    "openai": ("", "", 30.0),
    # Legacy name for the OpenAI shape — keeps the local gateway default.
    "litellm": ("http://127.0.0.1:4000/v1", "gemini-embedding-2", 30.0),
}
EMBED_PROVIDER = "ollama"
EMBED_URL = ""
EMBED_MODEL = ""
EMBED_TIMEOUT = 180.0
EMBED_ENABLED = True
EMBED_KEY_FILE: Path | None = None


def _derive_embeddings() -> None:
    global EMBED_PROVIDER, EMBED_URL, EMBED_MODEL, EMBED_TIMEOUT, EMBED_ENABLED, EMBED_KEY_FILE
    EMBED_PROVIDER = settings.embed_provider.strip().lower()
    _default_url, _default_model, _default_timeout = _EMBED_DEFAULTS.get(
        EMBED_PROVIDER, _EMBED_DEFAULTS["ollama"]
    )
    EMBED_URL = (settings.embed_url or _default_url).rstrip("/")
    EMBED_MODEL = settings.embed_model or _default_model
    EMBED_TIMEOUT = settings.embed_timeout if settings.embed_timeout is not None else _default_timeout
    EMBED_ENABLED = settings.embed_enabled.strip().lower() not in ("0", "false", "no", "off")
    EMBED_KEY_FILE = Path(settings.embed_key_file).expanduser() if settings.embed_key_file else None


# Hybrid recall weight: score = lexical_norm + alpha * cosine_norm (both 0..1).
# Provider-agnostic because of the min-max norm.
RECALL_ALPHA = 2.0


def _derive_recall() -> None:
    global RECALL_ALPHA
    RECALL_ALPHA = settings.recall_alpha


_derive_workspace()
_derive_embeddings()
_derive_recall()

_embed_key: str | None = None


def reset_embed_key_cache() -> None:
    """Forget the cached embeddings key (after a settings change)."""
    global _embed_key
    _embed_key = None


def embed_api_key() -> str:
    """The embeddings gateway key (never logged). Env overrides the settings UI."""
    global _embed_key
    if _embed_key is not None:
        return _embed_key
    for name in ("NEOBRAIN_EMBED_API_KEY", "LITELLM_API_KEY"):
        value = os.environ.get(name)
        if value:
            _embed_key = value
            return value
    # Key set from the Observatory Settings tab (stored in app_settings).
    if (settings.embed_api_key or "").strip():
        _embed_key = settings.embed_api_key.strip()
        return _embed_key
    # Mirror into a local so the returned/cache value is provably a str
    # (pyright does not narrow the module-level `str | None` global here).
    resolved: str
    if EMBED_KEY_FILE is None:
        resolved = ""  # PORT-NOTE: no key file configured -> no key to read
    else:
        try:
            data = json.loads(EMBED_KEY_FILE.read_text(encoding="utf-8"))
            resolved = data["models"]["providers"]["litellm"]["apiKey"] or ""
        except Exception:  # missing/invalid file, or no key configured
            resolved = ""
    _embed_key = resolved
    return resolved

# --- docs ---------------------------------------------------------------
# Explicit, ordered doc groups. `category` becomes the event category.
#
# Groups are globbed *on demand* (not at import): a process that starts at 00:09
# must still see the daily note written at 00:20 — a startup-time snapshot left
# new `memory/*.md` and `INFRA_*.md` files invisible to both the reader tabs and
# the ingest loop until a restart. `DOC_GROUPS` is kept as an import-time
# snapshot for direct importers; prefer `doc_groups()` for a live view.
def doc_groups() -> dict[str, list[Path]]:
    """Doc groups, re-globbed on each call so new files are picked up."""
    # PORT-NOTE: empty NEOBRAIN_WORKSPACE -> no docs (the old code defaulted
    # the workspace to the old hardcoded path and globbed it unconditionally).
    if WORKSPACE is None:
        return {}
    dreaming = sorted((WORKSPACE / "memory" / "dreaming").glob("**/*.md"))
    dreams_md = WORKSPACE / "DREAMS.md"
    return {
        "infra": sorted(WORKSPACE.glob("INFRA_*.md")),
        "identity": [
            p
            for p in (
                WORKSPACE / "AGENTS.md",
                WORKSPACE / "USER.md",
                WORKSPACE / "SOUL.md",
                WORKSPACE / "IDENTITY.md",
            )
            if p.exists()
        ],
        "memory": sorted((WORKSPACE / "memory").glob("*.md")),
        "dream": ([dreams_md] if dreams_md.exists() else []) + dreaming,
    }


DOC_GROUPS: dict[str, list[Path]] = doc_groups()


def all_docs() -> list[tuple[str, Path]]:
    """Return (category, path) for every tracked doc (live view)."""
    out: list[tuple[str, Path]] = []
    for category, paths in doc_groups().items():
        for p in paths:
            out.append((category, p))
    return out


# --- repos --------------------------------------------------------------
KNOWN_REPOS = [r.strip() for r in settings.known_repos.split(",") if r.strip()]

_SKIP_DIRS = {
    ".cache", ".local", ".config", ".var", ".npm", ".nvm", "node_modules",
    ".git", "Trash", "snap", ".vscode-server", ".cursor-server", ".ollama",
}


def discover_repos(max_depth: int = 3) -> list[Path]:
    """Find git repos under the workspace (known list first, then discovery)."""
    # PORT-NOTE: empty NEOBRAIN_WORKSPACE -> no repos (Path("") would walk the cwd).
    if WORKSPACE is None:
        return []
    found: dict[Path, None] = {}

    for rel in KNOWN_REPOS:
        p = WORKSPACE / rel
        if (p / ".git").is_dir():
            found[p.resolve()] = None

    base_depth = len(WORKSPACE.parts)
    for root, dirs, files in os.walk(WORKSPACE):
        root_path = Path(root)
        depth = len(root_path.parts) - base_depth
        if depth >= max_depth:
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".")]
        if (root_path / ".git").is_dir():
            found[root_path.resolve()] = None

    return sorted(found)


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


# --- runtime settings overrides (Observatory Settings tab) ----------------
# The Settings tab writes the keys it changes to ``app_settings`` (schema v5);
# these helpers read that table back, coerce to the field's type, and apply the
# result to the live ``settings`` singleton + the derived globals above. A new
# process applies the same overrides at boot (``apply_db_overrides``), so every
# key — including the ones whose derived globals are frozen at import — takes
# effect after a daemon restart. Nothing here reads or logs a secret value.
_SETTINGS_TABLE = "app_settings"


def coerce_field(name: str, value: Any) -> Any:
    """Coerce ``value`` to the declared type of setting ``name``.

    Raises ``KeyError`` for an unknown field and ``ValueError`` for a value
    that cannot be coerced — the API turns both into a 400.
    """
    import typing

    field = Settings.model_fields.get(name)
    if field is None:
        raise KeyError(name)
    if value is None:
        return None
    annotation = field.annotation
    origin = typing.get_origin(annotation)
    if origin is typing.Union:  # Optional[X] -> X
        args = [a for a in typing.get_args(annotation) if a is not type(None)]
        annotation = args[0] if args else str
    if annotation is bool:
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in ("1", "true", "yes", "on"):
            return True
        if text in ("0", "false", "no", "off", ""):
            return False
        raise ValueError(f"{name}: expected a boolean, got {value!r}")
    if annotation is int:
        return int(value)
    if annotation is float:
        return float(value)
    return str(value)


def db_overrides(db_path: Path | None = None) -> dict[str, Any]:
    """Typed overrides stored in ``app_settings`` ({} when the table is absent)."""
    import sqlite3

    path = Path(db_path) if db_path is not None else DB_PATH
    if not path.exists():
        return {}
    out: dict[str, Any] = {}
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            rows = con.execute(f"SELECT key, value FROM {_SETTINGS_TABLE}").fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return {}
    for key, raw in rows:
        if key not in Settings.model_fields:
            continue
        try:
            parsed = json.loads(raw)
            out[key] = coerce_field(key, parsed)
        except (ValueError, TypeError, json.JSONDecodeError):
            continue
    return out


def _recompute_derived() -> None:
    """Recompute every module global derived from ``settings``."""
    global KNOWN_REPOS, DOC_GROUPS
    _derive_workspace()
    _derive_embeddings()
    _derive_recall()
    KNOWN_REPOS = [r.strip() for r in settings.known_repos.split(",") if r.strip()]
    DOC_GROUPS = doc_groups()
    reset_embed_key_cache()


def apply_overrides(values: dict[str, Any], *, recompute: bool = True) -> dict[str, Any]:
    """Apply typed overrides to the live ``settings`` singleton.

    Unknown keys and values that fail coercion are skipped (never fatal — a
    stale row must not stop the daemon from booting). Returns the applied keys.
    """
    applied: dict[str, Any] = {}
    for key, value in values.items():
        try:
            coerced = coerce_field(key, value)
        except (KeyError, ValueError, TypeError):
            continue
        if coerced is None:
            continue
        setattr(settings, key, coerced)
        applied[key] = coerced
    if recompute:
        _recompute_derived()
    return applied


def apply_db_overrides(db_path: Path | None = None) -> dict[str, Any]:
    """Load and apply the stored overrides (call once at process startup)."""
    global EMBED_ENABLED
    prev_embed_enabled = EMBED_ENABLED
    overrides = db_overrides(db_path)
    applied = apply_overrides(overrides)
    if "embed_enabled" not in applied and not prev_embed_enabled:
        EMBED_ENABLED = False
    return applied
