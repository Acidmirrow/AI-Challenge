"""Безопасный раннер локальных пайплайнов урока 31.

Наружу отдаются только названия этапов, статусы и обобщённые ошибки.
Вывод git/gh, пути и переменные окружения остаются внутри процесса.
"""

from __future__ import annotations

import json
import shlex
import shutil
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from .settings import Settings

SYNC_PATHS = ["."]
COMMIT_MESSAGE = "chore(personal-notion): sync app"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class PipelineError(Exception):
    """Ошибка с безопасным сообщением для UI (без stdout/stderr)."""


class BusyError(Exception):
    """Уже выполняется другой пайплайн."""


class PipelineManager:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._jobs: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    # ---------- публичное состояние ----------

    def status(self) -> dict[str, Any]:
        git_ready = bool(shutil.which("git"))
        gh_ready = bool(shutil.which("gh"))
        repo_ready = self.settings.repo_root.exists() and (
            self.settings.repo_root / ".git"
        ).exists()
        branch_ok = False
        clean = False
        if git_ready and repo_ready:
            branch = self._run(["git", "rev-parse", "--abbrev-ref", "HEAD"], timeout=10)
            if branch.returncode == 0:
                branch_ok = branch.stdout.strip() == self.settings.branch
            dirty = self._run(["git", "status", "--porcelain"], timeout=10)
            clean = dirty.returncode == 0 and not dirty.stdout.strip()
        return {
            "service": "personal-notion-pipeline",
            "dry_run": self.settings.dry_run,
            "repo_ready": repo_ready,
            "vps_ready": self.settings.vps_configured,
            "tools": {"git": git_ready, "gh": gh_ready},
            "branch": self.settings.branch,
            "branch_ok": branch_ok,
            "clean": clean,
            "workflow": self.settings.workflow,
        }

    def start(self, action: str) -> dict[str, Any]:
        with self._lock:
            if any(job["status"] in {"queued", "running"} for job in self._jobs.values()):
                raise BusyError()
            job_id = uuid.uuid4().hex[:12]
            job = {
                "id": job_id,
                "action": action,
                "status": "queued",
                "stages": [],
                "error": None,
                "result": None,
                "started_at": _now(),
                "finished_at": None,
            }
            self._jobs[job_id] = job
        thread = threading.Thread(
            target=self._execute, args=(job_id, action), daemon=True, name=f"pipeline-{job_id}"
        )
        thread.start()
        return self._public(job_id)

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            if job_id not in self._jobs:
                return None
            return self._public(job_id)

    def _public(self, job_id: str) -> dict[str, Any]:
        job = self._jobs[job_id]
        return {
            "id": job["id"],
            "action": job["action"],
            "status": job["status"],
            "stages": [dict(stage) for stage in job["stages"]],
            "error": job["error"],
            "result": job["result"],
            "started_at": job["started_at"],
            "finished_at": job["finished_at"],
        }

    # ---------- выполнение ----------

    def _execute(self, job_id: str, action: str) -> None:
        with self._lock:
            job = self._jobs[job_id]
            job["status"] = "running"
        try:
            if action == "sync":
                result = self._sync(job_id)
            elif action == "deploy":
                result = self._deploy(job_id)
            elif action == "rebuild":
                result = self._rebuild(job_id)
            else:
                raise PipelineError("Неизвестное действие")
            with self._lock:
                job = self._jobs[job_id]
                job["status"] = "done"
                job["result"] = result
                job["finished_at"] = _now()
        except PipelineError as exc:
            self._fail(job_id, str(exc))
        except Exception:  # noqa: BLE001
            self._fail(job_id, "Внутренняя ошибка пайплайна")

    def _fail(self, job_id: str, message: str) -> None:
        with self._lock:
            job = self._jobs[job_id]
            job["status"] = "failed"
            job["error"] = message
            job["finished_at"] = _now()
            for stage in job["stages"]:
                if stage["state"] == "running":
                    stage["state"] = "failed"
                    stage["detail"] = message

    def _stage(self, job_id: str, name: str, state: str, detail: str = "") -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            for stage in job["stages"]:
                if stage["name"] == name:
                    stage.update({"state": state, "detail": detail})
                    return
            job["stages"].append({"name": name, "state": state, "detail": detail})

    def _run(self, args: list[str], *, timeout: float = 120) -> subprocess.CompletedProcess[str]:
        try:
            return subprocess.run(
                args,
                cwd=str(self.settings.repo_root),
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise PipelineError("Команда пайплайна недоступна или превысила лимит времени") from exc

    def _git_ready(self) -> None:
        if not shutil.which("git"):
            raise PipelineError("Git не установлен")
        branch = self._run(["git", "rev-parse", "--abbrev-ref", "HEAD"], timeout=10)
        if branch.returncode != 0:
            raise PipelineError("Не удалось определить ветку репозитория")
        if branch.stdout.strip() != self.settings.branch:
            raise PipelineError(f"Пайплайн работает только из ветки {self.settings.branch}")

    def _sync(self, job_id: str) -> dict[str, Any]:
        self._stage(job_id, "Проверка репозитория", "running")
        self._git_ready()
        self._stage(job_id, "Проверка репозитория", "done", f"ветка {self.settings.branch}")

        if self.settings.dry_run:
            self._stage(job_id, "Подготовка изменений", "done", "dry-run")
            self._stage(job_id, "Коммит", "done", "dry-run")
            self._stage(job_id, "Push в origin", "done", "dry-run")
            return {"dry_run": True, "commit": None, "pushed": False}

        self._stage(job_id, "Подготовка изменений", "running")
        status = self._run(["git", "status", "--porcelain"], timeout=15)
        if status.returncode != 0:
            raise PipelineError("Не удалось проверить состояние репозитория")
        dirty = bool(status.stdout.strip())
        short_sha = self._short_sha()

        if dirty:
            existing = [path for path in SYNC_PATHS if (self.settings.repo_root / path).exists()]
            staged = self._run(["git", "add", "-A", "--", *existing], timeout=60)
            if staged.returncode != 0:
                raise PipelineError("Не удалось подготовить изменения к коммиту")
            self._stage(job_id, "Подготовка изменений", "done", "изменения подготовлены")
            self._stage(job_id, "Коммит", "running")
            commit = self._run(["git", "commit", "-m", COMMIT_MESSAGE], timeout=60)
            if commit.returncode != 0:
                raise PipelineError("Не удалось создать коммит")
            short_sha = self._short_sha()
            self._stage(job_id, "Коммит", "done", f"коммит {short_sha}")
        else:
            self._stage(job_id, "Подготовка изменений", "done", "новых изменений нет")
            self._stage(job_id, "Коммит", "done", "не требуется")

        self._stage(job_id, "Push в origin", "running")
        push = self._run(["git", "push", "origin", self.settings.branch], timeout=180)
        if push.returncode != 0:
            raise PipelineError("Не удалось отправить изменения в origin")
        self._stage(job_id, "Push в origin", "done", "изменения в удалённой ветке")
        return {"dry_run": False, "commit": short_sha, "pushed": True}

    def _short_sha(self) -> str | None:
        result = self._run(["git", "rev-parse", "--short", "HEAD"], timeout=10)
        if result.returncode != 0:
            return None
        value = result.stdout.strip()
        return value if value and len(value) <= 12 else None

    def _deploy(self, job_id: str) -> dict[str, Any]:
        self._stage(job_id, "Проверка GitHub CLI", "running")
        if not shutil.which("gh"):
            raise PipelineError("GitHub CLI не установлен на локальной машине")
        auth = self._run(["gh", "auth", "status"], timeout=20)
        if auth.returncode != 0:
            raise PipelineError("GitHub CLI не авторизован")
        self._stage(job_id, "Проверка GitHub CLI", "done", "доступ к GitHub есть")

        if self.settings.dry_run:
            self._stage(job_id, "Запуск workflow", "done", "dry-run")
            self._stage(job_id, "Ожидание деплоя", "done", "dry-run")
            return {
                "dry_run": True,
                "workflow": self.settings.workflow,
                "run_id": None,
                "conclusion": "dry-run",
            }

        previous = self._latest_run_id()
        self._stage(job_id, "Запуск workflow", "running")
        trigger = self._run(
            [
                "gh",
                "workflow",
                "run",
                self.settings.workflow,
                "--repo",
                self.settings.github_repo,
                "--ref",
                self.settings.branch,
            ],
            timeout=60,
        )
        if trigger.returncode != 0:
            raise PipelineError("Не удалось запустить workflow деплоя")
        self._stage(job_id, "Запуск workflow", "done", self.settings.workflow)

        self._stage(job_id, "Ожидание деплоя", "running", "workflow выполняется")
        deadline = time.monotonic() + self.settings.deploy_wait_s
        run_id: int | None = None
        conclusion: str | None = None
        while time.monotonic() < deadline:
            run_id = self._latest_run_id()
            if run_id is not None and run_id != previous:
                state = self._run_state(run_id)
                if state is None:
                    raise PipelineError("Не удалось получить статус workflow")
                status, conclusion = state
                if status == "completed":
                    break
            time.sleep(2.0)
        if run_id is None or run_id == previous:
            raise PipelineError("Workflow не появился в очереди GitHub Actions")
        if conclusion is None:
            raise PipelineError("Деплой ещё выполняется или превысил лимит ожидания")
        if conclusion != "success":
            self._stage(job_id, "Ожидание деплоя", "failed", f"workflow: {conclusion}")
            raise PipelineError("Workflow деплоя завершился с ошибкой")
        self._stage(job_id, "Ожидание деплоя", "done", "workflow завершён успешно")
        return {
            "dry_run": False,
            "workflow": self.settings.workflow,
            "run_id": run_id,
            "conclusion": conclusion,
        }

    def _ssh(self, command: str, *, timeout: float = 120) -> subprocess.CompletedProcess[str]:
        if not self.settings.vps_configured:
            raise PipelineError("VPS для управления не настроен")
        return self._run(
            [
                "ssh",
                "-i",
                str(self.settings.vps_key),
                "-o",
                "IdentitiesOnly=yes",
                "-o",
                "StrictHostKeyChecking=accept-new",
                "-o",
                "ConnectTimeout=10",
                "-p",
                str(self.settings.vps_ssh_port),
                f"{self.settings.vps_user}@{self.settings.vps_host}",
                command,
            ],
            timeout=timeout,
        )

    def _rebuild(self, job_id: str) -> dict[str, Any]:
        """Полное удаление каталога приложения на VPS и деплой с нуля."""
        self._stage(job_id, "Проверка VPS", "running")
        if self.settings.dry_run:
            for name in ("Остановка сервиса", "Удаление приложения", "Сборка и деплой", "Проверка health"):
                self._stage(job_id, name, "done", "dry-run")
            self._stage(job_id, "Проверка VPS", "done", "dry-run")
            return {"dry_run": True, "deleted": False, "rebuilt": False}
        if not self.settings.vps_configured:
            raise PipelineError("VPS для удаления не настроен")
        probe = self._ssh("true", timeout=20)
        if probe.returncode != 0:
            raise PipelineError("VPS недоступен")
        self._stage(job_id, "Проверка VPS", "done", "SSH доступен")

        app = shlex.quote(self.settings.vps_path)
        self._stage(job_id, "Остановка сервиса", "running")
        stop = self._ssh(
            f"""set -e
APP={app}
if [ -f "$APP/run.pid" ]; then
  PID="$(cat "$APP/run.pid" || true)"
  if [ -n "$PID" ] && kill -0 "$PID" 2>/dev/null; then
    kill "$PID" 2>/dev/null || true
    sleep 1
  fi
fi
if command -v pkill >/dev/null 2>&1; then
  pkill -f "$APP/ai-inbox-server" 2>/dev/null || true
fi
""",
            timeout=60,
        )
        if stop.returncode != 0:
            raise PipelineError("Не удалось остановить сервис на VPS")
        self._stage(job_id, "Остановка сервиса", "done", "процесс остановлен")

        self._stage(job_id, "Удаление приложения", "running")
        remove = self._ssh(
            f"""set -e
APP={app}
BACKUP="$(dirname "$APP")/.personal-notion-env.bak"
if [ -f "$APP/.env" ]; then
  cp "$APP/.env" "$BACKUP"
  chmod 600 "$BACKUP"
fi
rm -rf "$APP"
mkdir -p "$APP"
if [ -f "$BACKUP" ]; then
  cp "$BACKUP" "$APP/.env"
  chmod 600 "$APP/.env"
  rm -f "$BACKUP"
fi
crontab -l 2>/dev/null | grep -vF "$APP" | crontab - 2>/dev/null || true
""",
            timeout=120,
        )
        if remove.returncode != 0:
            raise PipelineError("Не удалось удалить приложение на VPS")
        self._stage(job_id, "Удаление приложения", "done", "каталог удалён, .env сохранён для деплоя")

        self._stage(job_id, "Сборка и деплой", "running", "workflow Personal Notion")
        result = self._deploy(job_id)
        self._stage(job_id, "Сборка и деплой", "done", "workflow завершён")

        self._stage(job_id, "Проверка health", "running")
        health = self._ssh(
            f"curl -fsS --max-time 10 http://127.0.0.1:{self.settings.vps_port}/api/health",
            timeout=25,
        )
        if health.returncode != 0:
            raise PipelineError("Health-check после пересоздания не прошёл")
        self._stage(job_id, "Проверка health", "done", "сервис отвечает")
        result.update({"deleted": True, "rebuilt": True, "health": True})
        return result

    def _latest_run_id(self) -> int | None:
        result = self._run(
            [
                "gh",
                "run",
                "list",
                "--repo",
                self.settings.github_repo,
                "--workflow",
                self.settings.workflow,
                "--branch",
                self.settings.branch,
                "--limit",
                "1",
                "--json",
                "databaseId",
            ],
            timeout=30,
        )
        if result.returncode != 0:
            return None
        try:
            rows = json.loads(result.stdout or "[]")
            if rows and isinstance(rows[0], dict):
                return int(rows[0]["databaseId"])
        except (ValueError, KeyError, TypeError):
            return None
        return None

    def _run_state(self, run_id: int) -> tuple[str, str | None] | None:
        result = self._run(
            [
                "gh",
                "run",
                "view",
                str(run_id),
                "--repo",
                self.settings.github_repo,
                "--json",
                "status,conclusion",
            ],
            timeout=30,
        )
        if result.returncode != 0:
            return None
        try:
            data = json.loads(result.stdout or "{}")
            return str(data.get("status") or ""), data.get("conclusion")
        except ValueError:
            return None
