"""Idempotent, non-destructive multi-host adapter installer for Smart Micro-Break.

Supports: antigravity, claude, codex, pi, dsh (or 'auto' / 'all').
Always installs the shared Python core into ~/.smart-microbreak/core/scripts/
so all 5 agent hosts share one unified state directory and single background daemon.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

MARKER = "smart-microbreak"

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


def _copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def _copy_core_scripts(repo_root: Path, dst_scripts: Path) -> None:
    src_scripts = repo_root / "scripts"
    dst_scripts.mkdir(parents=True, exist_ok=True)
    for item in src_scripts.iterdir():
        if item.is_file() and item.suffix in (".py", ".cmd", ".sh"):
            _copy_file(item, dst_scripts / item.name)


def _hook_cmd_for_platform(core_scripts: Path, source: str, event: str) -> str:
    if os.name == "nt":
        wrapper = str(core_scripts / "run_hook.cmd").replace("\\", "/")
        return f'"{wrapper}" --source {source} --event {event} || echo {{}}'
    wrapper = str(core_scripts / "run_hook.sh")
    return f'"{wrapper}" --source {source} --event {event} || echo {{}}'


def _entry_has_marker(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    hooks = entry.get("hooks")
    if not isinstance(hooks, list):
        return False
    return any(
        isinstance(h, dict) and MARKER in str(h.get("command", "")).lower()
        for h in hooks
    )


def merge_hooks_map(
    existing_hooks: dict[str, Any],
    desired_events: dict[str, list[dict[str, Any]]],
    uninstall: bool = False,
) -> dict[str, Any]:
    """Non-destructively merge or remove Smart Micro-Break hook entries."""
    result = copy.deepcopy(existing_hooks) if isinstance(existing_hooks, dict) else {}
    for ev_name, desired_entries in desired_events.items():
        cur_list = result.get(ev_name)
        if not isinstance(cur_list, list):
            cur_list = []
        cleaned = [e for e in cur_list if not _entry_has_marker(e)]
        if uninstall:
            if cleaned:
                result[ev_name] = cleaned
            else:
                result.pop(ev_name, None)
        else:
            result[ev_name] = cleaned + copy.deepcopy(desired_entries)
    return result


def _desired_claude_hooks(core_scripts: Path) -> dict[str, list[dict[str, Any]]]:
    cmd = lambda ev: _hook_cmd_for_platform(core_scripts, "claude-code", ev)
    heavy = "Bash|Agent|Task|WebSearch|WebFetch|AskUserQuestion"
    return {
        "SessionStart": [{"hooks": [{"type": "command", "command": cmd("SessionStart"), "timeout": 5}]}],
        "UserPromptSubmit": [{"hooks": [{"type": "command", "command": cmd("UserPromptSubmit"), "timeout": 5}]}],
        "PreToolUse": [{"matcher": heavy, "hooks": [{"type": "command", "command": cmd("PreToolUse"), "timeout": 5}]}],
        "PostToolUse": [{"matcher": heavy, "hooks": [{"type": "command", "command": cmd("PostToolUse"), "timeout": 5}]}],
        "PostToolUseFailure": [{"matcher": heavy, "hooks": [{"type": "command", "command": cmd("PostToolUseFailure"), "timeout": 5}]}],
        "PermissionRequest": [{"matcher": "*", "hooks": [{"type": "command", "command": cmd("PermissionRequest"), "timeout": 5}]}],
        "Stop": [{"hooks": [{"type": "command", "command": cmd("Stop"), "timeout": 5}]}],
        "StopFailure": [{"hooks": [{"type": "command", "command": cmd("StopFailure"), "timeout": 5}]}],
    }


def _desired_codex_hooks(core_scripts: Path) -> dict[str, list[dict[str, Any]]]:
    cmd = lambda ev: _hook_cmd_for_platform(core_scripts, "codex", ev)
    heavy = "Bash|shell|exec_command|run_command|Agent|Task"
    return {
        "SessionStart": [{"hooks": [{"type": "command", "command": cmd("SessionStart"), "timeout": 5}]}],
        "UserPromptSubmit": [{"hooks": [{"type": "command", "command": cmd("UserPromptSubmit"), "timeout": 5}]}],
        "PreToolUse": [{"matcher": heavy, "hooks": [{"type": "command", "command": cmd("PreToolUse"), "timeout": 5}]}],
        "PostToolUse": [{"matcher": heavy, "hooks": [{"type": "command", "command": cmd("PostToolUse"), "timeout": 5}]}],
        "PermissionRequest": [{"matcher": "*", "hooks": [{"type": "command", "command": cmd("PermissionRequest"), "timeout": 5}]}],
        "Stop": [{"hooks": [{"type": "command", "command": cmd("Stop"), "timeout": 5}]}],
    }


def _read_json_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        return {}
    data = json.loads(text)
    return data if isinstance(data, dict) else {}


def _write_json_with_backup(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        bak = path.with_name(f"{path.name}.microbreak.bak")
        if not bak.exists():
            shutil.copy2(path, bak)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def install_core(repo_root: Path, home: Path) -> Path:
    core_scripts = home / ".smart-microbreak" / "core" / "scripts"
    _copy_core_scripts(repo_root, core_scripts)
    return core_scripts


def install_antigravity(repo_root: Path, home: Path, uninstall: bool = False) -> str:
    target = home / ".gemini" / "config" / "plugins" / "smart-microbreak"
    if uninstall:
        if target.exists():
            shutil.rmtree(target)
        return f"antigravity: removed {target}"
    for rel in (
        "plugin.json",
        "hooks.json",
        "README.md",
        "LICENSE",
        "assets/logo.svg",
        "skills/smart-microbreak/SKILL.md",
    ):
        src = repo_root / rel
        if src.exists():
            _copy_file(src, target / rel)
    _copy_core_scripts(repo_root, target / "scripts")
    return f"antigravity: installed plugin at {target}"


def install_claude(
    repo_root: Path, home: Path, core_scripts: Path, uninstall: bool = False
) -> str:
    claude_dir = home / ".claude"
    skill_dst = claude_dir / "skills" / "smart-microbreak" / "SKILL.md"
    settings_path = claude_dir / "settings.json"

    if uninstall:
        if skill_dst.parent.exists():
            shutil.rmtree(skill_dst.parent)
        if settings_path.exists():
            cfg = _read_json_file(settings_path)
            cfg["hooks"] = merge_hooks_map(
                cfg.get("hooks", {}), _desired_claude_hooks(core_scripts), uninstall=True
            )
            _write_json_with_backup(settings_path, cfg)
        return "claude-code: removed hooks & skill"

    _copy_file(repo_root / "skills" / "smart-microbreak" / "SKILL.md", skill_dst)
    cfg = _read_json_file(settings_path)
    cfg["hooks"] = merge_hooks_map(
        cfg.get("hooks", {}), _desired_claude_hooks(core_scripts), uninstall=False
    )
    _write_json_with_backup(settings_path, cfg)
    return f"claude-code: merged hooks into {settings_path} + installed skill"


def install_codex(
    repo_root: Path, home: Path, core_scripts: Path, uninstall: bool = False
) -> str:
    codex_dir = home / ".codex"
    skill_dir = codex_dir / "skills" / "smart-microbreak"
    hooks_path = codex_dir / "hooks.json"

    if uninstall:
        if skill_dir.exists():
            shutil.rmtree(skill_dir)
        if hooks_path.exists():
            doc = _read_json_file(hooks_path)
            doc["hooks"] = merge_hooks_map(
                doc.get("hooks", {}), _desired_codex_hooks(core_scripts), uninstall=True
            )
            _write_json_with_backup(hooks_path, doc)
        return "codex: removed hooks & skill"

    _copy_file(
        repo_root / "skills" / "smart-microbreak" / "SKILL.md",
        skill_dir / "SKILL.md",
    )
    openai_yaml = repo_root / "adapters" / "codex" / "agents" / "openai.yaml"
    if openai_yaml.exists():
        _copy_file(openai_yaml, skill_dir / "agents" / "openai.yaml")

    doc = _read_json_file(hooks_path)
    doc["hooks"] = merge_hooks_map(
        doc.get("hooks", {}), _desired_codex_hooks(core_scripts), uninstall=False
    )
    _write_json_with_backup(hooks_path, doc)
    return f"codex: merged hooks into {hooks_path} + installed skill (config.toml untouched)"


def install_pi(repo_root: Path, home: Path, uninstall: bool = False) -> str:
    ext_dst = home / ".pi" / "agent" / "extensions" / "smart-microbreak.ts"
    skill_dst = home / ".pi" / "agent" / "skills" / "smart-microbreak" / "SKILL.md"
    if uninstall:
        if ext_dst.exists():
            ext_dst.unlink()
        if skill_dst.parent.exists():
            shutil.rmtree(skill_dst.parent)
        return "pi: removed extension & skill"

    _copy_file(repo_root / "adapters" / "pi" / "smart-microbreak.ts", ext_dst)
    _copy_file(repo_root / "skills" / "smart-microbreak" / "SKILL.md", skill_dst)
    return f"pi: installed extension at {ext_dst} + skill (run /reload in Pi)"


def install_dsh(repo_root: Path, home: Path, uninstall: bool = False) -> str:
    dsh_dir = home / ".dsh"
    skill_dst = dsh_dir / "skills" / "smart-microbreak" / "SKILL.md"
    bundle_dst = home / ".smart-microbreak" / "adapters" / "dsh"
    if uninstall:
        if skill_dst.parent.exists():
            shutil.rmtree(skill_dst.parent)
        if bundle_dst.exists():
            shutil.rmtree(bundle_dst)
        return "dsh: removed skill & staged bundle"

    _copy_file(repo_root / "skills" / "smart-microbreak" / "SKILL.md", skill_dst)
    src_dsh = repo_root / "adapters" / "dsh"
    if bundle_dst.exists():
        shutil.rmtree(bundle_dst)
    shutil.copytree(
        src_dsh,
        bundle_dst,
        ignore=shutil.ignore_patterns("node_modules", "*.log"),
    )
    return (
        f"dsh: installed skill at {skill_dst} + staged DSH plugin bundle at {bundle_dst} "
        f"(register with: dsh plugin --profile desktop add \"{bundle_dst}\")"
    )


def resolve_targets(raw_targets: str, home: Path) -> list[str]:
    low = (raw_targets or "auto").strip().lower()
    all_list = ["antigravity", "claude", "codex", "pi", "dsh"]
    if low == "all":
        return all_list
    if low == "auto":
        chosen = ["antigravity"]
        if (home / ".claude").exists():
            chosen.append("claude")
        if (home / ".codex").exists():
            chosen.append("codex")
        if (home / ".pi").exists():
            chosen.append("pi")
        if (home / ".dsh").exists():
            chosen.append("dsh")
        return chosen
    alias = {"claude-code": "claude", "agy": "antigravity", "dsh-go": "dsh"}
    out: list[str] = []
    for tok in low.split(","):
        t = alias.get(tok.strip(), tok.strip())
        if t in all_list and t not in out:
            out.append(t)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Install Smart Micro-Break adapters")
    parser.add_argument("--repo-root", default=str(Path(__file__).resolve().parent.parent))
    parser.add_argument("--home", default=str(Path.home()))
    parser.add_argument("--targets", default="auto", help="auto | all | comma-separated subset of antigravity,claude,codex,pi,dsh")
    parser.add_argument("--uninstall", action="store_true")
    args = parser.parse_args()

    repo_root = Path(args.repo_root).resolve()
    home = Path(args.home).resolve()
    targets = resolve_targets(args.targets, home)

    core_scripts = home / ".smart-microbreak" / "core" / "scripts"
    if not args.uninstall:
        core_scripts = install_core(repo_root, home)
        print(f"core: installed shared Python engine at {core_scripts}")

    for t in targets:
        if t == "antigravity":
            print(install_antigravity(repo_root, home, uninstall=args.uninstall))
        elif t == "claude":
            print(install_claude(repo_root, home, core_scripts, uninstall=args.uninstall))
        elif t == "codex":
            print(install_codex(repo_root, home, core_scripts, uninstall=args.uninstall))
        elif t == "pi":
            print(install_pi(repo_root, home, uninstall=args.uninstall))
        elif t == "dsh":
            print(install_dsh(repo_root, home, uninstall=args.uninstall))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
