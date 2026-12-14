"""Настройки локального пульта Personal Notion."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    repo_root: Path
    github_repo: str
    branch: str
    workflow: str
    dry_run: bool
    deploy_wait_s: float
    vps_host: str
    vps_user: str
    vps_ssh_port: int
    vps_port: int
    vps_path: str
    vps_key: Path
    vps_public_url: str

    @classmethod
    def load(cls) -> "Settings":
        # app/settings.py -> portal_api -> Lesson 31 -> AI Challenge; Personal Notion рядом.
        ai_challenge_root = Path(__file__).resolve().parents[3]
        default_root = os.getenv(
            "PERSONAL_NOTION_REPO",
            os.getenv("PIPELINE_REPO_ROOT", str(ai_challenge_root.parent / "Personal Notion")),
        )
        return cls(
            repo_root=Path(default_root).expanduser().resolve(),
            github_repo=os.getenv("PIPELINE_GITHUB_REPO", "Acidmirrow/Personal-Notion").strip()
            or "Acidmirrow/Personal-Notion",
            branch=os.getenv("PIPELINE_BRANCH", "main").strip() or "main",
            workflow=os.getenv("PIPELINE_WORKFLOW", "deploy.yml").strip() or "deploy.yml",
            dry_run=os.getenv("PIPELINE_DRY_RUN", "0").strip() == "1",
            deploy_wait_s=float(os.getenv("PIPELINE_DEPLOY_WAIT_S", "300")),
            vps_host=os.getenv("PERSONAL_NOTION_VPS_HOST", "").strip(),
            vps_user=os.getenv("PERSONAL_NOTION_VPS_USER", "").strip(),
            vps_ssh_port=int(os.getenv("PERSONAL_NOTION_SSH_PORT", "22")),
            vps_port=int(os.getenv("PERSONAL_NOTION_VPS_PORT", "8031")),
            vps_path=os.getenv("PERSONAL_NOTION_VPS_PATH", "").strip().rstrip("/"),
            vps_key=Path(os.getenv("PERSONAL_NOTION_SSH_KEY", "~/.ssh/ai_inbox_deploy"))
            .expanduser()
            .resolve(),
            vps_public_url=os.getenv("PERSONAL_NOTION_PUBLIC_URL", "").strip().rstrip("/"),
        )

    @property
    def vps_configured(self) -> bool:
        return bool(self.vps_host and self.vps_user and self.vps_path and self.vps_key.exists())
