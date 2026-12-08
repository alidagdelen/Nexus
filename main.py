#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
NEXUS v0.9.0
Local Linux Intelligence Assistant
BlackArch / KDE / Ollama
"""

import ast
import json
import os
import re
import readline
import shlex
import shutil
import subprocess
import time
import urllib.error
import urllib.request

from datetime import datetime
from pathlib import Path


# ============================================================
# CONFIG
# ============================================================

APP_NAME = "NEXUS"
VERSION = "0.9.0"

OLLAMA_URL = "http://127.0.0.1:11434"
MODEL = os.getenv("NEXUS_MODEL", "qwen3.5:4b")

MODEL_PROFILES = {
    "default": os.getenv("NEXUS_MODEL", "qwen3.5:4b"),
    "study": "qwen2.5-coder:7b",
    "fast": "qwen2.5:3b",
    "general": "gemma3:4b",
}

REQUEST_TIMEOUT = 120
MAX_HISTORY = 20
MAX_TOOL_ROUNDS = 5

HOME = Path.home().resolve()
BASE_DIR = Path(__file__).resolve().parent
SELF_FILE = Path(__file__).resolve()

KB_PATH = BASE_DIR / "tools_kb.json"
NOTES_DIR = BASE_DIR / "nexus_notes"
BACKUPS_DIR = BASE_DIR / "nexus_backups"

TMUX_SESSION = "nexus-shell"


# ============================================================
# COLORS
# ============================================================

class C:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"

    CYAN = "\033[96m"
    BLUE = "\033[94m"
    GREEN = "\033[92m"
    RED = "\033[91m"
    YELLOW = "\033[93m"
    WHITE = "\033[97m"
    GRAY = "\033[90m"


def color(text, value):
    return f"{value}{text}{C.RESET}"


def line(char="─", width=62):
    print(color(char * width, C.GRAY))


def system_message(message):
    print(color(f"\n [SYSTEM] {message}\n", C.YELLOW))


def error_message(message):
    print(color(f"\n [ERROR] {message}\n", C.RED))


def print_message(role, message):
    if role == "user":
        label = color(" YOU  ", C.BLUE + C.BOLD)
    else:
        label = color(" NEXUS", C.CYAN + C.BOLD)

    print()
    print(label + color(" > ", C.GRAY) + str(message))
    print()


# ============================================================
# UI & OLLAMA HELPERS
# ============================================================

def clear_screen():
    print("\033[2J\033[H", end="")


def ollama_online():
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=5):
            return True
    except Exception:
        return False


def get_installed_models():
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=5) as response:
            data = json.loads(response.read())
            return [item.get("name", "") for item in data.get("models", []) if item.get("name")]
    except Exception:
        return []


def ollama_ready(target_model):
    installed = get_installed_models()
    if not installed:
        return False

    if target_model in installed:
        return True

    if ":" not in target_model and f"{target_model}:latest" in installed:
        return True

    return False


def banner(current_model, kb_count):
    clear_screen()

    logo = [
        "███╗   ██╗███████╗██╗  ██╗██╗   ██╗███████╗",
        "████╗  ██║██╔════╝╚██╗██╔╝██║   ██║██╔════╝",
        "██╔██╗ ██║█████╗  ╚███╔╝ ██║   ██║███████╗",
        "██║╚██╗██║██╔══╝  ██╔██╗ ██║   ██║╚════██║",
        "██║ ╚████║███████╗██╔╝ ██╗╚██████╔╝███████║",
        "╚═╝  ╚═══╝╚══════╝╚═╝  ╚═╝ ╚═════╝ ╚══════╝",
    ]

    print()
    for row in logo:
        print(color(row, C.CYAN + C.BOLD))
    print()
    print(
        color(" LINUX INTELLIGENCE SYSTEM ", C.WHITE + C.BOLD)
        + color(f" v{VERSION}", C.BLUE)
    )

    line()

    is_online = ollama_online()
    print(f" {color('MODEL', C.CYAN)}    {current_model}")
    print(
        f" {color('OLLAMA', C.CYAN)}   "
        + color("ONLINE" if is_online else "OFFLINE", C.GREEN if is_online else C.RED)
    )
    print(
        f" {color('TMUX', C.CYAN)}     "
        + color("AVAILABLE" if shutil.which("tmux") else "NOT FOUND", C.GREEN if shutil.which("tmux") else C.RED)
    )
    print(f" {color('KB', C.CYAN)}       {kb_count} saved tools")

    line()

    print(color(" /help               Commands", C.GRAY))
    print(color(" /paste              Multi-line paste mode (finish with END)", C.GRAY))
    print(color(" /status             System status", C.GRAY))
    print(color(" /discover           Discover & save installed tools", C.GRAY))
    print(color(" /tools              List saved tools in KB", C.GRAY))
    print(color(" /model [name|prof]  Show or switch model/profile", C.GRAY))
    print(color(" /clear              Clear conversation", C.GRAY))
    print(color(" /exit               Exit NEXUS", C.GRAY))

    line()


# ============================================================
# JSON KNOWLEDGE BASE, NOTES & BACKUPS
# ============================================================

DEFAULT_KB = {
    "nmap": {
        "description": "Network discovery and service inventory tool.",
        "category": "network",
        "documentation": "https://nmap.org/book/man.html"
    },
    "bettercap": {
        "description": "Network security testing framework.",
        "category": "network-security",
        "documentation": "https://www.bettercap.org/"
    },
    "ettercap": {
        "description": "Network traffic analysis and security testing tool.",
        "category": "network-security",
        "documentation": "https://www.ettercap-project.org/"
    }
}


def load_kb():
    if not KB_PATH.exists():
        save_kb(DEFAULT_KB)
        return dict(DEFAULT_KB)

    try:
        data = json.loads(KB_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass

    return dict(DEFAULT_KB)


def save_kb(data):
    temporary = KB_PATH.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(data, indent=4, ensure_ascii=False),
        encoding="utf-8"
    )
    temporary.replace(KB_PATH)


def ensure_dirs():
    NOTES_DIR.mkdir(parents=True, exist_ok=True)
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)


def create_self_backup(reason="update"):
    ensure_dirs()
    if not SELF_FILE.exists():
        return None
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_reason = re.sub(r"[^A-Za-z0-9_-]+", "_", reason)[:30] or "update"
    backup_path = BACKUPS_DIR / f"{SELF_FILE.stem}_{stamp}_{safe_reason}.py"
    shutil.copy2(SELF_FILE, backup_path)
    return backup_path


def confirm_self_update(backup_name, summary):
    print()
    line()
    print(color(" SELF-CODE UPDATE APPROVAL ", C.YELLOW + C.BOLD))
    print("Target file: ", color(str(SELF_FILE), C.WHITE))
    print("Backup file: ", color(backup_name, C.GREEN))
    print("Summary:     ", color(summary or "No summary provided", C.CYAN))
    line()

    try:
        answer = input(
            color("Apply self-update to NEXUS source code? [y/N]: ", C.YELLOW)
        ).strip().lower()
        return answer in ("y", "yes", "e", "evet")
    except (KeyboardInterrupt, EOFError):
        return False


def update_self_code(new_code, summary="self modification"):
    if not isinstance(new_code, str) or not new_code.strip():
        return "Boş kod gönderildi; güncelleme iptal edildi."

    if len(new_code) > 250_000:
        return "Kod boyutu çok büyük (en fazla 250.000 karakter)."

    try:
        ast.parse(new_code)
    except SyntaxError as err:
        return f"Sözdizimi (SyntaxError) hatası var, dosya yazılmadı: satır {err.lineno}: {err.msg}"

    backup_path = create_self_backup(reason=summary)
    backup_label = backup_path.name if backup_path else "N/A"

    if not confirm_self_update(backup_label, summary):
        return f"Güncelleme kullanıcı tarafından iptal edildi. Yedek: {backup_label}"

    temp_file = SELF_FILE.with_suffix(".py.tmp")
    try:
        temp_file.write_text(new_code, encoding="utf-8")
        temp_file.replace(SELF_FILE)
        return (
            f"NEXUS kendi kodunu güncelledi.\n"
            f"Yedek: {backup_path}\n"
            f"Özet: {summary}\n"
            f"Not: Yeni kodun tam aktif olması için NEXUS'u yeniden başlat (/exit ve tekrar çalıştır)."
        )
    except OSError as error:
        if temp_file.exists():
            temp_file.unlink(missing_ok=True)
        return f"Dosya yazılamadı: {error}"


# ============================================================
# COMMAND EXECUTION HELPERS
# ============================================================

def run_local(command, timeout=15):
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False
        )
        return result.stdout.strip(), result.stderr.strip()
    except (OSError, subprocess.TimeoutExpired) as error:
        return "", str(error)


def get_package_owner(executable):
    path = shutil.which(executable)
    if not path:
        return None

    output, _ = run_local(["pacman", "-Qo", path])
    if output:
        match = re.search(r"is owned by ([^\s]+)", output)
        if match:
            return match.group(1)

    return None


# ============================================================
# TOOL DISCOVERY, INSPECTION & SEARCH
# ============================================================

def discover_tools(kb):
    discovered_count = 0
    new_count = 0

    for directory in os.getenv("PATH", "").split(os.pathsep):
        folder = Path(directory)
        if not folder.is_dir():
            continue

        try:
            for item in folder.iterdir():
                if not item.is_file() or not os.access(item, os.X_OK):
                    continue

                name = item.name
                discovered_count += 1

                if name not in kb:
                    kb[name] = {
                        "binary": str(item),
                        "category": "discovered",
                        "description": "",
                        "source": "local PATH discovery"
                    }
                    new_count += 1
                elif "binary" not in kb[name]:
                    kb[name]["binary"] = str(item)

        except (PermissionError, OSError):
            continue

    if new_count > 0:
        save_kb(kb)

    return discovered_count, new_count


def inspect_tool(name, kb):
    name = str(name).strip()

    if not re.fullmatch(r"[A-Za-z0-9_.+-]{1,100}", name):
        return "Geçersiz araç adı."

    executable = shutil.which(name)
    if not executable:
        return f"{name} sistemde bulunamadı."

    package = get_package_owner(name)
    manual, _ = run_local(["man", "-w", name])

    entry = kb.get(name, {})

    result = {
        "binary": executable,
        "package": package or "Unknown",
        "manual_available": bool(manual),
        "description": entry.get("description", ""),
        "category": entry.get("category", "unknown"),
        "documentation": entry.get("documentation", ""),
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "source": "Local system inspection"
    }

    kb[name] = {**entry, **result}
    save_kb(kb)

    desc_display = result["description"] or "Henüz açıklama kaydedilmedi."

    return (
        f"Tool: {name}\n"
        f"Executable: {executable}\n"
        f"Package: {result['package']}\n"
        f"Manual available: {result['manual_available']}\n"
        f"Description: {desc_display}\n"
        f"Documentation: {result['documentation'] or 'Not recorded'}"
    )


def search_local_kb(query, kb):
    q = str(query).strip().lower()
    if not q:
        return "Arama sorgusu boş olamaz."

    matches = []
    for name, info in kb.items():
        if not isinstance(info, dict):
            continue
        blob = " ".join([
            str(name),
            str(info.get("category", "")),
            str(info.get("description", "")),
            str(info.get("package", "")),
        ]).lower()
        if q in blob:
            matches.append((name, info))

    if not matches:
        return f"KB içinde '{query}' ile eşleşen kayıt bulunamadı."

    lines = [f"'{query}' için {len(matches)} kayıt bulundu:"]
    for name, info in matches[:20]:
        cat = info.get("category", "unknown")
        desc = info.get("description", "") or "Açıklama yok"
        lines.append(f"- {name} [{cat}]: {desc}")
    return "\n".join(lines)


# ============================================================
# LOCAL FILE & HOMEWORK NOTES TOOLS
# ============================================================

def resolve_local_path(file_path):
    raw = str(file_path).strip()
    target = Path(raw).expanduser()
    if not target.is_absolute():
        for candidate in (NOTES_DIR / target, BASE_DIR / target, HOME / target):
            if candidate.resolve().exists():
                return candidate.resolve()
        return (HOME / target).resolve()
    return target.resolve()


def read_local_file(file_path, max_chars=8000):
    raw = str(file_path).strip()
    if not raw:
        return "Dosya yolu boş olamaz."

    target = resolve_local_path(raw)
    if not target.exists() or not target.is_file():
        return f"Dosya bulunamadı: {target}"

    try:
        size = target.stat().st_size
        if size > 512_000:
            return f"Dosya çok büyük ({size} bayt). Daha küçük bir metin/kod dosyası seç."
        content = target.read_text(encoding="utf-8", errors="replace")
        if len(content) > max_chars:
            return (
                f"Dosya: {target} (ilk {max_chars} karakter / toplam {len(content)}):\n"
                f"{content[:max_chars]}\n...[KISALTILDI]"
            )
        return f"Dosya: {target}\n{content}"
    except OSError as error:
        return f"Dosya okunamadı: {error}"


def search_in_file(file_path, query, context_lines=2, max_matches=25):
    raw_path = str(file_path).strip()
    needle = str(query).strip()

    if not raw_path or not needle:
        return "Dosya yolu ve arama kelimesi boş olamaz."

    try:
        ctx = max(0, min(int(context_lines), 10))
    except (TypeError, ValueError):
        ctx = 2

    target = resolve_local_path(raw_path)
    if not target.exists() or not target.is_file():
        return f"Dosya bulunamadı: {target}"

    try:
        if target.stat().st_size > 2_000_000:
            return "Dosya 2 MB sınırını aşıyor."
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as error:
        return f"Dosya okunamadı: {error}"

    needle_low = needle.lower()
    matched = [i for i, l in enumerate(lines) if needle_low in l.lower()]
    if not matched:
        return f"{target.name} içinde '{needle}' bulunamadı."

    blocks = []
    for idx in matched[:max_matches]:
        start_i = max(0, idx - ctx)
        end_i = min(len(lines), idx + ctx + 1)
        snippet = [
            f"{'>>' if j == idx else '  '} {j + 1}: {lines[j]}"
            for j in range(start_i, end_i)
        ]
        blocks.append("\n".join(snippet))

    header = f"Dosya: {target} | '{needle}' için {len(matched)} eşleşme:"
    return header + "\n\n" + "\n---\n".join(blocks)


def write_local_note(filename, content):
    ensure_dirs()
    clean_name = Path(str(filename).strip()).name
    if not clean_name or not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", clean_name):
        return "Geçersiz dosya adı. Harf, rakam, tire, alt çizgi ve nokta kullan."

    target = (NOTES_DIR / clean_name).resolve()
    if NOTES_DIR.resolve() not in target.parents:
        return "Geçersiz hedef dizin."

    text = str(content)
    if len(text) > 50_000:
        return "Not içeriği çok uzun (en fazla 50.000 karakter)."

    try:
        target.write_text(text, encoding="utf-8")
        return f"Not kaydedildi: {target} ({len(text)} karakter)"
    except OSError as error:
        return f"Not kaydedilemedi: {error}"


# ============================================================
# TERMINAL ENGINE - TMUX
# ============================================================

def tmux_available():
    return shutil.which("tmux") is not None


def tmux_exists():
    result = subprocess.run(
        ["tmux", "has-session", "-t", TMUX_SESSION],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )
    return result.returncode == 0


def tmux_has_attached_client():
    output, _ = run_local(["tmux", "list-clients", "-t", TMUX_SESSION])
    return bool(output.strip())


def ensure_tmux_session():
    if not tmux_available():
        return False, "tmux kurulu değil."

    if tmux_exists():
        return True, "Mevcut NEXUS terminal oturumu bulundu."

    try:
        result = subprocess.run(
            ["tmux", "new-session", "-d", "-s", TMUX_SESSION, "-c", str(HOME)],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode != 0:
            return False, result.stderr.strip()

        return True, "Terminal oturumu oluşturuldu."
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, str(error)


def open_user_terminal(force_new=False):
    if not force_new and tmux_has_attached_client():
        return True, "Terminal zaten açık ve oturuma bağlı."

    custom = os.getenv("NEXUS_TERMINAL")

    if custom:
        executable = shutil.which(custom)
        if not executable:
            return False, f"Terminal bulunamadı: {custom}"
        candidates = [
            (executable, [executable, "-e", "tmux", "attach-session", "-t", TMUX_SESSION])
        ]
    else:
        candidates = []
        terminal_options = [
            ("konsole", ["konsole", "-e"]),
            ("kitty", ["kitty"]),
            ("alacritty", ["alacritty", "-e"]),
            ("xfce4-terminal", ["xfce4-terminal", "--command"]),
            ("xterm", ["xterm", "-e"]),
        ]

        for name, base in terminal_options:
            executable = shutil.which(name)
            if executable:
                if name == "xfce4-terminal":
                    candidates.append((
                        executable,
                        base + [f"tmux attach-session -t {TMUX_SESSION}"]
                    ))
                else:
                    candidates.append((
                        executable,
                        base + ["tmux", "attach-session", "-t", TMUX_SESSION]
                    ))

    if not candidates:
        return False, "Desteklenen terminal bulunamadı."

    for executable, args in candidates:
        try:
            subprocess.Popen(args, cwd=str(HOME), start_new_session=True)
            time.sleep(0.6)
            return True, f"Terminal açıldı: {executable}"
        except OSError:
            continue

    return False, "Terminal başlatılamadı."


# ============================================================
# COMMAND EXECUTION (APPROVAL-BASED)
# ============================================================

def validate_command(command):
    if isinstance(command, str):
        command = command.strip()
        if not command:
            return False, "Boş komut."
        if any(ch in command for ch in ("\n", "\r", "\0")):
            return False, "Geçersiz kontrol karakteri."
        return True, "OK"

    if not isinstance(command, list) or not command:
        return False, "Geçersiz komut."

    if not all(isinstance(x, str) for x in command):
        return False, "Komut argümanları metin olmalı."

    if any("\n" in x or "\r" in x or "\0" in x for x in command):
        return False, "Geçersiz kontrol karakteri."

    return True, "OK"


def format_command(command):
    if isinstance(command, str):
        return command.strip()
    return shlex.join(command)


def confirm_action(command_str):
    print()
    line()
    print(color(" COMMAND APPROVAL ", C.YELLOW + C.BOLD))
    print("Command:", color(command_str, C.WHITE))
    line()

    try:
        answer = input(
            color("Execute in tmux? [y/N]: ", C.YELLOW)
        ).strip().lower()
        return answer in ("y", "yes", "e", "evet")
    except (KeyboardInterrupt, EOFError):
        return False


def terminal_command(command):
    valid, message = validate_command(command)
    if not valid:
        return message

    cmd_str = format_command(command)

    if not confirm_action(cmd_str):
        return "İşlem kullanıcı tarafından iptal edildi."

    ready, message = ensure_tmux_session()
    if not ready:
        return message

    opened, open_message = open_user_terminal(force_new=False)
    if not opened:
        return open_message

    try:
        subprocess.run(
            ["tmux", "send-keys", "-t", TMUX_SESSION, "--", cmd_str, "Enter"],
            check=True,
            timeout=5
        )

        time.sleep(1.5)

        output, error = run_local([
            "tmux", "capture-pane",
            "-p", "-t", TMUX_SESSION,
            "-S", "-40"
        ])

        return (
            f"{open_message}\n"
            f"Command sent: {cmd_str}\n\n"
            f"Terminal snapshot (1.5s after execution):\n{output[-5000:]}\n"
            f"{error}"
        )

    except (OSError, subprocess.SubprocessError) as error:
        return f"Terminal komutu gönderilemedi: {error}"


# ============================================================
# TOOL MANUAL
# ============================================================

def open_tool_manual(name):
    name = str(name).strip()

    if not re.fullmatch(r"[A-Za-z0-9_.+-]{1,100}", name):
        return "Geçersiz araç adı."

    if not shutil.which(name):
        return f"{name} sistemde bulunamadı."

    ready, message = ensure_tmux_session()
    if not ready:
        return message

    opened, open_message = open_user_terminal(force_new=False)
    if not opened:
        return open_message

    command = ["man", "--", name]

    try:
        subprocess.run(
            ["tmux", "send-keys", "-t", TMUX_SESSION, "--", shlex.join(command), "Enter"],
            check=True,
            timeout=5
        )

        return (
            f"{name} için yerel kullanım kılavuzu açıldı.\n"
            f"{open_message}"
        )

    except (OSError, subprocess.SubprocessError) as error:
        return str(error)


# ============================================================
# OLLAMA TOOLS
# ============================================================

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "inspect_tool",
            "description": (
                "Sistemde bir aracın bulunup bulunmadığını, "
                "paketini ve yerel dokümantasyonunu inceler. "
                "Komutu çalıştırmaz."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"}
                },
                "required": ["name"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "search_local_kb",
            "description": (
                "Yerel tools_kb.json veritabanında araç adı, kategori veya "
                "açıklama içinde anahtar kelime arar."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"}
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "read_local_file",
            "description": (
                "Yerel bir metin, kod veya not dosyasını okur."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string"}
                },
                "required": ["file_path"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "search_in_file",
            "description": (
                "Yerel bir dosyada anahtar kelime arar ve eşleşen satırları "
                "çevresindeki bağlam satırlarıyla döndürür."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string"},
                    "query": {"type": "string"},
                    "context_lines": {"type": "integer"}
                },
                "required": ["file_path", "query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "write_local_note",
            "description": (
                "Çalışma klasöründeki nexus_notes dizinine metin veya not kaydeder."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "filename": {"type": "string"},
                    "content": {"type": "string"}
                },
                "required": ["filename", "content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "open_tool_manual",
            "description": (
                "Bir aracın yerel man kullanım kılavuzunu "
                "NEXUS terminalinde açar."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"}
                },
                "required": ["name"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "run_terminal_command",
            "description": (
                "Kullanıcı onayı aldıktan sonra komutu NEXUS "
                "tmux terminalinde çalıştırır."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "description": "Çalıştırılacak komut (string veya string listesi).",
                        "anyOf": [
                            {"type": "string"},
                            {
                                "type": "array",
                                "items": {"type": "string"}
                            }
                        ]
                    }
                },
                "required": ["command"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "update_self_code",
            "description": (
                "NEXUS'un kendi kaynak kodunu yedek alarak ve sözdizimi "
                "kontrolünden geçirerek günceller. Önce read_local_file ile "
                "mevcut kaynak dosyayı okuyup tam geçerli Python kodu ver."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "new_code": {"type": "string"},
                    "summary": {"type": "string"}
                },
                "required": ["new_code"]
            }
        }
    }
]


# ============================================================
# SYSTEM PROMPT
# ============================================================

SYSTEM_PROMPT = f"""
You are NEXUS, a local Linux intelligence assistant running on Ollama.
Always respond in Turkish.
Be clear, technical, and direct.
Your own source file is located at: {SELF_FILE}
Your backup directory is located at: {BACKUPS_DIR}
When asked to modify your own code:
1. First read {SELF_FILE} using read_local_file so you do not drop existing features.
2. Produce complete, valid Python code preserving existing behavior and adding the requested feature cleanly.
3. Call update_self_code with new_code and a clear Turkish summary.
Available tools: inspect_tool, search_local_kb, read_local_file, search_in_file, write_local_note, open_tool_manual, run_terminal_command, update_self_code.
"""


# ============================================================
# OLLAMA ENGINE
# ============================================================

class NexusEngine:

    def __init__(self, model_name, kb):
        self.model = model_name
        self.kb = kb
        self.history = [
            {
                "role": "system",
                "content": SYSTEM_PROMPT
            }
        ]

    def trim_history(self):
        conversation = self.history[1:]
        if len(conversation) <= MAX_HISTORY:
            return

        trimmed = conversation[-MAX_HISTORY:]
        for idx, msg in enumerate(trimmed):
            if msg.get("role") == "user":
                self.history = [self.history[0]] + trimmed[idx:]
                return

        self.history = [self.history[0]] + trimmed

    def request_model(self, use_tools=True):
        payload = {
            "model": self.model,
            "messages": self.history,
            "stream": False,
            "options": {
                "temperature": 0.25,
                "num_ctx": 8192,
                "repeat_penalty": 1.1
            }
        }

        if use_tools:
            payload["tools"] = TOOLS

        request = urllib.request.Request(
            f"{OLLAMA_URL}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST"
        )

        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            return json.loads(response.read())

    def run_tool(self, name, args):
        if name == "inspect_tool":
            return inspect_tool(args.get("name", ""), self.kb)

        if name == "search_local_kb":
            return search_local_kb(args.get("query", ""), self.kb)

        if name == "read_local_file":
            return read_local_file(args.get("file_path", ""))

        if name == "search_in_file":
            return search_in_file(
                args.get("file_path", ""),
                args.get("query", ""),
                args.get("context_lines", 2)
            )

        if name == "write_local_note":
            return write_local_note(args.get("filename", ""), args.get("content", ""))

        if name == "open_tool_manual":
            return open_tool_manual(args.get("name", ""))

        if name == "run_terminal_command":
            return terminal_command(args.get("command", []))

        if name == "update_self_code":
            return update_self_code(
                args.get("new_code", ""),
                args.get("summary", "self modification")
            )

        return "Bilinmeyen araç."

    def ask(self, question):
        self.history.append({
            "role": "user",
            "content": question
        })

        original_history = list(self.history)

        try:
            for _ in range(MAX_TOOL_ROUNDS):
                response = self.request_model(True)

                message = response.get("message", {})
                calls = message.get("tool_calls", [])

                if not calls:
                    answer = message.get("content", "")
                    self.history.append(message)

                    print_message("user", question)
                    print_message("assistant", answer)

                    self.trim_history()
                    return

                self.history.append(message)

                for call in calls:
                    function = call.get("function", {})
                    name = function.get("name", "")
                    args = function.get("arguments", {})

                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except json.JSONDecodeError:
                            args = {}

                    if not isinstance(args, dict):
                        args = {}

                    result = self.run_tool(name, args)

                    self.history.append({
                        "role": "tool",
                        "tool_name": name,
                        "content": str(result)
                    })

            response = self.request_model(False)
            message = response.get("message", {})
            answer = message.get("content", "")

            self.history.append(message)

            print_message("user", question)
            print_message("assistant", answer)

            self.trim_history()

        except urllib.error.URLError as error:
            self.history = original_history[:-1]
            error_message(f"Ollama bağlantı hatası: {error}")

        except TimeoutError:
            self.history = original_history[:-1]
            error_message("İstek zaman aşımına uğradı.")

        except KeyboardInterrupt:
            self.history = original_history[:-1]
            error_message("İşlem iptal edildi.")

        except Exception as error:
            self.history = original_history[:-1]
            error_message(str(error))


# ============================================================
# STATUS & KB LISTERS
# ============================================================

def show_status(current_model, kb_count):
    line()
    print(color(" SYSTEM STATUS ", C.CYAN + C.BOLD))
    print(f"Python:            {shutil.which('python3')}")
    print(f"Ollama:            {'ONLINE' if ollama_online() else 'OFFLINE'}")
    print(f"Active Model:      {current_model}")
    print(f"Profiles:          {MODEL_PROFILES}")
    print(f"Notes Dir:         {NOTES_DIR}")
    print(f"Backups Dir:       {BACKUPS_DIR}")
    print(f"tmux:              {'AVAILABLE' if tmux_available() else 'NOT FOUND'}")
    print(f"Knowledge entries: {kb_count}")
    print(f"Knowledge file:    {KB_PATH}")
    print(f"Home:              {HOME}")
    line()


def list_kb_tools(kb):
    line()
    print(color(f" SAVED TOOLS ({len(kb)}) ", C.CYAN + C.BOLD))

    featured = [
        (k, v) for k, v in kb.items()
        if isinstance(v, dict) and (v.get("description") or v.get("category") != "discovered")
    ]

    if not featured:
        print(color(" Henüz açıklamalı araç yok. Bir araç hakkında soru sor veya /discover çalıştır.", C.GRAY))
    else:
        for name, info in sorted(featured)[:30]:
            cat = info.get("category", "unknown")
            desc = info.get("description", "Açıklama yok")
            print(f" {color(name, C.WHITE + C.BOLD)} [{color(cat, C.BLUE)}] - {desc}")

        if len(featured) > 30:
            print(color(f" ... ve {len(featured) - 30} kayıt daha.", C.GRAY))

    discovered_only = len(kb) - len(featured)
    if discovered_only > 0:
        print(color(f"\n + PATH keşfi ile kaydedilmiş {discovered_only} doğrulanmamış ikili dosya.", C.GRAY))

    line()


# ============================================================
# MAIN
# ============================================================

def main():
    ensure_dirs()
    kb = load_kb()
    current_model = MODEL

    banner(current_model, len(kb))

    if not ollama_ready(current_model):
        error_message(
            f"'{current_model}' modeli bulunamadı veya Ollama servisi kapalı."
        )
        installed = get_installed_models()
        if installed:
            print("Yüklü modeller:", ", ".join(installed))
        print(f"Kontrol: ollama list  |  İndir: ollama pull {current_model}")
        return

    engine = NexusEngine(current_model, kb)

    print(
        color(
            "\n NEXUS ONLINE — System ready.\n",
            C.GREEN + C.BOLD
        )
    )

    while True:
        try:
            question = input(
                color(" NEXUS ", C.CYAN + C.BOLD)
                + color("» ", C.BLUE)
            ).strip()

            if not question:
                continue

            parts = question.split(maxsplit=1)
            command = parts[0].casefold()
            arg = parts[1].strip() if len(parts) > 1 else ""

            if command in ("/exit", "exit", "çık", "cik"):
                print(color("\n NEXUS OFFLINE.\n", C.RED))
                break

            if command == "/clear":
                engine.history = [engine.history[0]]
                banner(engine.model, len(kb))
                continue

            if command == "/status":
                show_status(engine.model, len(kb))
                continue

            if command == "/tools":
                list_kb_tools(kb)
                continue

            if command == "/model":
                if not arg:
                    installed = get_installed_models()
                    system_message(
                        f"Aktif model: {engine.model}\n"
                        f" Profiller: {MODEL_PROFILES}\n"
                        f" Yüklü modeller: {', '.join(installed) if installed else 'Bilinmiyor'}"
                    )
                else:
                    target = MODEL_PROFILES.get(arg.lower(), arg)
                    if ollama_ready(target):
                        engine.model = target
                        system_message(f"Model değiştirildi: {engine.model}")
                    else:
                        error_message(f"Model Ollama'da bulunamadı: {target}")
                continue

            if command == "/discover":
                print(color(
                    "\n [DISCOVERY] Scanning executable paths...\n",
                    C.CYAN
                ))

                total, added = discover_tools(kb)

                print(f"Taranan çalıştırılabilir dosya: {total}")
                print(f"KB'ye yeni eklenen: {added} (Toplam KB: {len(kb)})")
                print(
                    color(
                        "Not: Keşfedilen araçların detayları sorulduğunda inspect_tool ile doğrulanır.",
                        C.GRAY
                    )
                )
                continue

            if command == "/paste":
                print(color(" [PASTE MODE] Kodu/metni yapıştır, bitirmek için yeni satıra END yaz:\n", C.YELLOW))
                lines = []
                while True:
                    try:
                        p_line = input()
                        if p_line.strip() == "END":
                            break
                        lines.append(p_line)
                    except EOFError:
                        break
                question = "\n".join(lines).strip()
                if not question:
                    continue

                start = time.time()
                engine.ask(question)
                elapsed = time.time() - start
                print(color(f" [{elapsed:.1f}s]", C.GRAY))
                continue

            if command == "/help":
                print()
                print(" /help               Commands")
                print(" /paste              Multi-line paste mode (finish with END)")
                print(" /status             System status")
                print(" /discover           Discover & save installed executables")
                print(" /tools              List saved tools in KB")
                print(" /model [name|prof]  Show or switch model/profile (default, study, fast, general)")
                print(" /clear              Clear conversation")
                print(" /exit               Exit")
                print()
                continue

            start = time.time()
            engine.ask(question)
            elapsed = time.time() - start

            print(color(f" [{elapsed:.1f}s]", C.GRAY))

        except KeyboardInterrupt:
            print(color(
                "\n Çıkmak için /exit yaz.\n",
                C.YELLOW
            ))

        except EOFError:
            break


if __name__ == "__main__":
    main()
