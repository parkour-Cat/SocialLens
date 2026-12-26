"""Runtime configuration. All values can be overridden with SOCIALLENS_* env vars."""

from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from .security import LOOPBACK_HOSTS

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent


def default_data_dir() -> Path:
    """<repo>/data when running from a source checkout; ~/.sociallens when installed as a package
    (uvx / pip), where the package dir is a disposable environment that upgrades wipe."""
    if (BACKEND_DIR / "pyproject.toml").is_file() and (REPO_DIR / "extension").is_dir():
        return REPO_DIR / "data"
    return Path.home() / ".sociallens"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SOCIALLENS_", env_file=".env", extra="ignore")

    host: str = "127.0.0.1"
    port: int = 17800
    data_dir: Path = Field(default_factory=default_data_dir)
    # Proxy for backend downloads and yt-dlp. "system" (default) mirrors what the browser uses:
    # HTTPS_PROXY/HTTP_PROXY env, else the Windows/macOS system proxy. "off" disables, or give a URL.
    download_proxy: str = "system"
    log_level: str = "INFO"

    # Task defaults
    task_timeout_s: float = 30.0
    default_rate_interval_s: float = 2.0
    pause_on_rate_limit_s: float = 300.0
    # Scheduled platform health check (one cheap probe per platform); 0 disables the schedule,
    # POST /health/check still works.
    health_interval_min: float = 360.0

    # Extension link. The extension's ID is fixed by the `key` in extension/manifest.json, so
    # the WebSocket Origin header (set by the browser, not forgeable by web pages) identifies it.
    # The token file remains as a fallback for setups where the Origin check cannot be used.
    extension_id: str = "ngpcmljglingphokjangbhkalkjiddbi"
    extra_extension_ids: str = ""  # comma separated, e.g. a dev build with a different ID
    ws_heartbeat_s: float = 20.0
    ws_auth_timeout_s: float = 5.0

    # Retention in days per target, 0 = keep forever (see storage/retention.py). Pruned every
    # prune_interval_h hours (0 disables the schedule; POST /storage/prune still works).
    # Downloaded media is never pruned.
    retain_tasks_days: float = 30.0  # finished tasks only; their items stay in the cache
    retain_health_days: float = 30.0
    retain_raw_days: float = 30.0  # record-mode captures
    retain_uploads_days: float = 1.0  # chunks left by interrupted downloads
    retain_traces_days: float = 14.0  # redacted structural traces on parse_error / broken probes
    retain_risk_events_days: float = 0.0
    retain_queries_days: float = 0.0
    retain_snapshots_days: float = 0.0
    retain_items_days: float = 0.0
    prune_interval_h: float = 24.0
    # backend.log rotates at this size, keeping this many old files
    log_max_mb: float = 10.0
    log_backups: int = 3

    # Host header values the API answers to (see security.py). Loopback names are always allowed;
    # add more (comma separated) only if you reach the backend under another name on purpose.
    allowed_hosts: str = ""

    @property
    def allowed_host_names(self) -> set[str]:
        extra = {x.strip().lower() for x in self.allowed_hosts.split(",") if x.strip()}
        bind = self.host.strip().lower()
        if bind and bind not in ("0.0.0.0", "::"):
            extra.add(bind)
        return set(LOOPBACK_HOSTS) | extra

    @property
    def allowed_origins(self) -> set[str]:
        ids = [self.extension_id, *[x.strip() for x in self.extra_extension_ids.split(",")]]
        return {f"chrome-extension://{i}" for i in ids if i}

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def downloads_dir(self) -> Path:
        return self.data_dir / "downloads"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def traces_dir(self) -> Path:
        return self.data_dir / "traces"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "sociallens.db"

    @property
    def token_path(self) -> Path:
        return self.data_dir / "token"

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.raw_dir, self.downloads_dir, self.uploads_dir, self.traces_dir, self.logs_dir):
            d.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _chmod_private(path: Path) -> None:
        if os.name == "posix":
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass

    def load_or_create_token(self) -> str:
        self.ensure_dirs()
        if self.token_path.exists():
            token = self.token_path.read_text(encoding="utf-8").strip()
            if token:
                self._chmod_private(self.token_path)
                return token
        token = secrets.token_urlsafe(32)
        if os.name == "posix":
            fd = os.open(self.token_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(token)
            self._chmod_private(self.token_path)
        else:
            self.token_path.write_text(token, encoding="utf-8")
        return token


@lru_cache
def get_settings() -> Settings:
    return Settings()
