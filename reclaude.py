#!/usr/bin/env python3
"""ReClaude - local Apache + MariaDB + PHP + phpMyAdmin + Mail control panel (XAMPP replacement).

Double-click ReClaude.exe (or ReClaude.pyw) for the control panel.
Optional command line:
    reclaude.py setup    install components without the GUI
    reclaude.py start    run headless (Ctrl+C stops cleanly)
    reclaude.py ports    list listening ports and their owners
    reclaude.py service install|remove apache|mariadb   (needs administrator rights)
    reclaude.py hosts sync      write virtual host names to the hosts file (needs administrator rights)
"""
import asyncio
import gzip
import hmac
import html as htmllib
import json
import os
import posixpath
import queue
import random
import re
import secrets
import shutil
import signal
import smtplib
import socket
import ssl
import string
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
import webbrowser
import zipfile
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

try:
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog
except Exception:
    tk = None

try:
    import pystray
    from PIL import Image
except Exception:
    pystray = None
    Image = None

APP = "ReClaude"
VERSION = "1.4.0"

BASE = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
BIN = BASE / "bin"
WWW = BASE / "www"
DATA = BASE / "data"
LOGS = BASE / "logs"
RUN = BASE / "run"
CONF = BASE / "conf"
USERCONF = CONF / "user"
SSL_DIR = CONF / "ssl"
TMP = BASE / "tmp"
DL = BASE / "downloads"
PMA = BIN / "phpmyadmin"
MAIL_DIR = DATA / "mail"
BACKUPS = BASE / "backups"
CGI_DIR = BASE / "cgi-bin"
TOMCAT_HOME = BIN / "tomcat"
TOMCAT_BASE = DATA / "tomcat"
JRE_DIR = BIN / "jre"
VHOSTS_FILE = USERCONF / "vhosts.json"
VERSIONS_FILE = BIN / "versions.json"
CFG_FILE = BASE / "reclaude.json"
LOCK_PORT = 47653

IS_WIN = os.name == "nt"
NOWIN = 0x08000000 if IS_WIN else 0
NEWGROUP = 0x00000200 if IS_WIN else 0
NEWCONSOLE = 0x00000010 if IS_WIN else 0

KILLABLE = {"httpd.exe", "mysqld.exe", "mariadbd.exe", "mysqld-nt.exe", "nginx.exe", "php-cgi.exe"}
VC_CRASH_CODES = {3221225781, -1073741515}
VC_URL = "https://aka.ms/vs/17/release/vc_redist.x64.exe"

PHP_ARCHIVE = "https://windows.php.net/downloads/releases/archives/"
PHP_FALLBACK = {
    "8.1": "php-8.1.31-Win32-vs16-x64.zip",
    "8.2": "php-8.2.26-Win32-vs16-x64.zip",
    "8.3": "php-8.3.14-Win32-vs16-x64.zip",
    "8.4": "php-8.4.1-Win32-vs17-x64.zip",
}
MANUAL_LINKS = {
    "apache": "https://www.apachelounge.com/download/  (Apache 2.4 Win64 zip)",
    "php": "https://windows.php.net/download/  (Thread Safe x64 zip)",
    "mariadb": "https://mariadb.org/download/  (Windows x86_64, ZIP)",
    "phpmyadmin": "https://www.phpmyadmin.net/downloads/  (all-languages zip)",
    "perl": "https://strawberryperl.com/  (64bit portable zip)",
    "tomcat": "https://tomcat.apache.org/download-10.cgi  (64-bit Windows zip)",
    "jre": "https://adoptium.net/temurin/releases/  (JRE 17, Windows x64, zip)",
}

DEFAULT_CFG = {
    "apache_port": 80,
    "ssl_port": 443,
    "mysql_port": 3306,
    "ftp_port": 21,
    "ftp_user": "dev",
    "ftp_password": "",
    "ftp_tls": True,
    "ftp_require_tls": False,
    "ftp_users": [],
    "pop3_port": 1110,
    "mail_relay": {"host": "", "port": 587, "user": "", "password": "", "security": "starttls", "auto": False},
    "smtp_port": 1025,
    "mail_web_port": 8025,
    "mysql_root_password": "",
    "tomcat_port": 8085,
    "tomcat_shutdown_port": 8005,
    "enable_perl": False,
    "enable_tomcat": False,
    "autostart_modules": [],
    "apache_extra_modules": [],
    "db_backup_on_stop": False,
    "db_backup_keep": 10,
    "check_updates_on_start": False,
    "update_repo": "comsolodev-1/ReClaude",
    "php_series": "8.3",
    "https": True,
    "auto_vhosts": True,
    "auto_port": True,
    "kill_stale_stack_processes": True,
    "auto_restart": True,
    "allow_lan": False,
    "launch_at_login": False,
    "minimize_to_tray": True,
    "start_minimized": False,
    "timezone": "Asia/Manila",
    "php_extensions": ["curl", "fileinfo", "gd", "intl", "mbstring", "mysqli", "openssl", "pdo_mysql", "pdo_sqlite", "sqlite3", "zip", "exif"],
    "downloads": {
        "apache": "https://www.apachelounge.com/download/VS17/binaries/httpd-2.4.62-240904-win64-VS17.zip",
        "php": PHP_ARCHIVE + PHP_FALLBACK["8.3"],
        "mariadb": "https://archive.mariadb.org/mariadb-11.4.3/winx64-packages/mariadb-11.4.3-winx64.zip",
        "phpmyadmin": "https://files.phpmyadmin.net/phpMyAdmin/5.2.2/phpMyAdmin-5.2.2-all-languages.zip",
        "perl": "https://strawberryperl.com/download/5.40.0.1/strawberry-perl-5.40.0.1-64bit-portable.zip",
        "tomcat": "https://archive.apache.org/dist/tomcat/tomcat-10/v10.1.34/bin/apache-tomcat-10.1.34-windows-x64.zip",
        "jre": "https://api.adoptium.net/v3/binary/latest/17/ga/windows/x64/jre/hotspot/normal/eclipse",
    },
}

USER_TEMPLATES = {
    "httpd.conf": (
        "# ReClaude: your Apache overrides. Loaded after the generated config and never overwritten.\n"
        "# Every folder inside www is already available as http(s)://foldername.localhost/ (no hosts file needed).\n"
        "# Example custom virtual host (add the name to C:\\Windows\\System32\\drivers\\etc\\hosts):\n"
        "#<VirtualHost *:80>\n"
        "#    ServerName myapp.test\n"
        "#    DocumentRoot \"C:/path/to/myapp/public\"\n"
        "#    <Directory \"C:/path/to/myapp/public\">\n"
        "#        AllowOverride All\n"
        "#        Require all granted\n"
        "#    </Directory>\n"
        "#</VirtualHost>\n"
    ),
    "php.ini": "; ReClaude: your PHP overrides. Appended after the generated php.ini and never overwritten.\n; Example:\n; memory_limit = 1G\n",
    "my.ini": "# ReClaude: your MariaDB overrides. Appended after the generated my.ini and never overwritten.\n[mysqld]\n# max_connections=200\n",
}

HTTPD_HEAD_EXTRA = ""

DASHBOARD_PHP = r'''<?php
$cfg = json_decode((string)@file_get_contents(dirname(__DIR__) . '/reclaude.json'), true) ?: [];
if (isset($_GET['info'])) { phpinfo(); exit; }
function h($s) { return htmlspecialchars((string)$s, ENT_QUOTES, 'UTF-8'); }
$https = !empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off';
$scheme = $https ? 'https' : 'http';
$port = (int)($_SERVER['SERVER_PORT'] ?? 80);
$suffix = (($port === 80 && !$https) || ($port === 443 && $https)) ? '' : ':' . $port;
$projects = [];
foreach (scandir(__DIR__) ?: [] as $entry) {
    if ($entry[0] !== '.' && is_dir(__DIR__ . '/' . $entry)) { $projects[] = $entry; }
}
$tools = [['phpMyAdmin', '/phpmyadmin/'], ['phpinfo()', '/?info']];
if (!empty($cfg['mail_web_port'])) { $tools[] = ['Mail inbox', 'http://localhost:' . (int)$cfg['mail_web_port'] . '/']; }
if (!empty($cfg['enable_tomcat']) && !empty($cfg['tomcat_port'])) { $tools[] = ['Tomcat', 'http://localhost:' . (int)$cfg['tomcat_port'] . '/']; }
$exts = array_intersect(['mysqli', 'pdo_mysql', 'curl', 'gd', 'intl', 'mbstring', 'openssl', 'zip'], get_loaded_extensions());
?><!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>ReClaude</title>
<style>
:root{color-scheme:light dark;--bg:#f5f6f8;--card:#fff;--text:#1c2128;--muted:#6e7781;--line:#e1e4e8;--accent:#2e9e4f}
@media (prefers-color-scheme:dark){:root{--bg:#0d1117;--card:#161b22;--text:#e6edf3;--muted:#8b98a9;--line:#262c36}}
body{margin:0;font-family:system-ui,Segoe UI,sans-serif;background:var(--bg);color:var(--text);line-height:1.5}
header{background:#10151c;color:#fff;padding:22px 28px}header h1{margin:0;font-size:22px}header p{margin:4px 0 0;color:#8b98a9}
main{max-width:900px;margin:24px auto;padding:0 18px;display:grid;gap:18px}
section{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:18px 20px}
h2{margin:0 0 10px;font-size:13px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
.grid{display:flex;flex-wrap:wrap;gap:10px}
a.tile{padding:8px 14px;border:1px solid var(--line);border-radius:8px;color:var(--text);text-decoration:none;background:var(--bg)}
a.tile:hover{border-color:var(--accent);color:var(--accent)}
.facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:8px 24px;margin:0}
.facts dt{color:var(--muted);font-size:12px}.facts dd{margin:0 0 6px;font-weight:600}
code{background:var(--bg);padding:2px 6px;border-radius:5px}
</style></head><body>
<header><h1>ReClaude is running</h1><p>Your local web development stack</p></header>
<main>
<section><h2>Tools</h2><div class="grid">
<?php foreach ($tools as [$label, $href]): ?><a class="tile" href="<?= h($href) ?>"><?= h($label) ?></a><?php endforeach; ?>
</div></section>
<section><h2>Projects</h2>
<?php if ($projects): ?><div class="grid">
<?php foreach ($projects as $name): ?><a class="tile" href="<?= h("$scheme://$name.localhost$suffix/") ?>"><?= h($name) ?>.localhost</a><?php endforeach; ?>
</div>
<?php else: ?><p>No projects yet. Create a folder inside <code>www</code>, for example <code>www/shop</code>, and open it at <code>shop.localhost</code>.</p><?php endif; ?>
</section>
<section><h2>This server</h2><dl class="facts">
<dt>PHP</dt><dd><?= h(PHP_VERSION) ?></dd>
<dt>Web server</dt><dd><?= h($_SERVER['SERVER_SOFTWARE'] ?? '') ?></dd>
<dt>Connection</dt><dd><?= $https ? 'HTTPS' : 'HTTP' ?> on port <?= $port ?></dd>
<dt>Timezone</dt><dd><?= h(date_default_timezone_get()) ?></dd>
<dt>Extensions</dt><dd><?= h(implode(', ', $exts)) ?></dd>
<dt>Document root</dt><dd><?= h(__DIR__) ?></dd>
</dl></section>
</main></body></html>
'''


# ---------------------------------------------------------------- config + folders

def load_cfg():
    cfg = json.loads(json.dumps(DEFAULT_CFG))
    changed = False
    if CFG_FILE.exists():
        try:
            user = json.loads(CFG_FILE.read_text(encoding="utf-8"))
            for k, v in user.items():
                if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                    cfg[k].update(v)
                else:
                    cfg[k] = v
        except Exception:
            pass
    else:
        changed = True
    if cfg.get("autostart") and not cfg.get("autostart_modules"):
        cfg["autostart_modules"] = ["apache", "mariadb", "mail", "ftp"]
        cfg["autostart"] = False
        changed = True
    if not cfg.get("ftp_password"):
        cfg["ftp_password"] = secrets.token_urlsafe(9)
        changed = True
    if changed:
        save_cfg(cfg)
    return cfg


def save_cfg(cfg):
    CFG_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def ensure_dirs():
    for d in (BIN, WWW, DATA, LOGS, RUN, CONF, USERCONF, SSL_DIR, TMP, TMP / "pma", DL, MAIL_DIR, BACKUPS, CGI_DIR):
        d.mkdir(parents=True, exist_ok=True)
    for name, text in USER_TEMPLATES.items():
        f = USERCONF / name
        if not f.exists():
            f.write_text(text, encoding="utf-8")
    if not any(WWW.iterdir()):
        (WWW / "index.php").write_text(DASHBOARD_PHP, encoding="utf-8")


def fwd(p):
    return str(p).replace("\\", "/")


def read_user(name):
    try:
        return (USERCONF / name).read_text(encoding="utf-8")
    except OSError:
        return ""


def resource(name):
    base = Path(getattr(sys, "_MEIPASS", BASE))
    p = base / name
    return p if p.exists() else BASE / name


# ---------------------------------------------------------------- system helpers

def run(cmd, timeout=60, env=None, cwd=None):
    return subprocess.run(
        [str(c) for c in cmd], stdin=subprocess.DEVNULL, capture_output=True, text=True,
        timeout=timeout, creationflags=NOWIN, env=env, cwd=cwd,
    )


def sh(cmd, timeout=20, env=None, cwd=None):
    try:
        r = run(cmd, timeout, env, cwd)
        return (r.stdout or "") + (r.stderr or "")
    except Exception:
        return ""


_LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def local_get(url, timeout=3):
    return _LOCAL.open(url, timeout=timeout)


def process_name(pid):
    if IS_WIN:
        out = sh(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"])
        m = re.match(r'"([^"]+)"', out.strip())
        return m.group(1) if m else "unknown"
    return sh(["ps", "-p", str(pid), "-o", "comm="]).strip() or "unknown"


def pid_alive(pid):
    if IS_WIN:
        return f'"{pid}"' in sh(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"])
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def kill_pid(pid):
    if IS_WIN:
        sh(["taskkill", "/PID", str(pid), "/T", "/F"])
    else:
        try:
            if os.getpgid(pid) == pid:
                os.killpg(pid, signal.SIGKILL)
            else:
                os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def port_free(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if not IS_WIN:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("0.0.0.0", port))
    except OSError:
        return False
    finally:
        s.close()
    c = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    c.settimeout(0.5)
    try:
        c.connect(("127.0.0.1", port))
        return False
    except OSError:
        return True
    finally:
        c.close()


def listening_ports():
    """Return a sorted list of (port, address, pid, process_name)."""
    rows = set()
    if IS_WIN:
        names = {}
        for line in sh(["tasklist", "/FO", "CSV", "/NH"], timeout=30).splitlines():
            m = re.match(r'"([^"]+)","(\d+)"', line)
            if m:
                names[int(m.group(2))] = m.group(1)
        for line in sh(["netstat", "-ano", "-p", "tcp"], timeout=30).splitlines():
            p = line.split()
            if len(p) >= 5 and p[3] == "LISTENING":
                try:
                    addr, port = p[1].rsplit(":", 1)
                    pid = int(p[4])
                    rows.add((int(port), addr, pid, names.get(pid, "?")))
                except ValueError:
                    pass
    else:
        for line in sh(["ss", "-ltnp"]).splitlines()[1:]:
            p = line.split()
            if len(p) >= 4:
                try:
                    addr, port = p[3].rsplit(":", 1)
                    m = re.search(r"pid=(\d+)", line)
                    pid = int(m.group(1)) if m else 0
                    name = re.search(r'"([^"]+)"', line)
                    rows.add((int(port), addr, pid, name.group(1) if name else "?"))
                except ValueError:
                    pass
    return sorted(rows)


def port_owner(port):
    for p, _addr, pid, name in listening_ports():
        if p == port:
            return pid, name
    return None


def explain_port(port):
    owner = port_owner(port)
    if owner:
        pid, name = owner
        if IS_WIN and (pid == 4 or name.lower() == "system"):
            return (f"port {port} is held by Windows itself (HTTP.sys: IIS or the World Wide Web Publishing service). "
                    "Run 'net stop http' in an administrator prompt to free it"), owner
        return f"port {port} is taken by {name} (pid {pid})", owner
    if IS_WIN:
        return (f"port {port} is blocked but no program owns it (a Windows reserved range, often Hyper-V, WSL or Docker). "
                "See: netsh int ipv4 show excludedportrange protocol=tcp"), None
    return f"port {port} is in use", None


def tail(path, n=12):
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 65536))
            data = f.read().decode("utf-8", errors="replace")
        return data.splitlines()[-n:]
    except Exception:
        return []


def find_exe(root, names):
    root = Path(root)
    if not root.exists():
        return None
    for name in names:
        for p in root.rglob(name):
            if p.is_file():
                return p
    return None


def stale_pidfile(path):
    path = Path(path)
    if not path.exists():
        return False
    try:
        pid = int(path.read_text().strip().split()[0])
        if pid_alive(pid):
            return False
    except Exception:
        pass
    try:
        path.unlink()
        return True
    except OSError:
        return False


def components_missing():
    missing = []
    if not find_exe(BIN / "apache", ["httpd.exe", "httpd"]):
        missing.append("Apache")
    if not (BIN / "php").exists() or not next((BIN / "php").glob("php*apache2_4.dll"), None):
        missing.append("PHP")
    if not find_exe(BIN / "mariadb", ["mariadbd.exe", "mysqld.exe", "mariadbd", "mysqld"]):
        missing.append("MariaDB")
    if not (PMA / "index.php").exists():
        missing.append("phpMyAdmin")
    return missing


def installed_php_series():
    try:
        return (BIN / "php" / "reclaude.series").read_text().strip()
    except OSError:
        return None


def launch_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe = pythonw if pythonw.exists() else Path(sys.executable)
    return f'"{exe}" "{Path(__file__).resolve()}"'


def set_launch_at_login(enabled):
    if not IS_WIN:
        return
    import winreg
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE)
    try:
        if enabled:
            winreg.SetValueEx(key, APP, 0, winreg.REG_SZ, launch_command())
        else:
            try:
                winreg.DeleteValue(key, APP)
            except FileNotFoundError:
                pass
    finally:
        winreg.CloseKey(key)


def vtuple(text):
    return tuple(int(x) for x in re.findall(r"\d+", text or ""))


def perl_exe():
    root = BIN / "strawberry"
    if not root.exists():
        return None
    found = [p for p in list(root.rglob("perl.exe")) + list(root.rglob("perl")) if p.is_file()]
    for p in found:
        if p.parent.name == "bin" and p.parent.parent.name == "perl":
            return p
    return found[0] if found else None


def perl_path_dirs():
    exe = perl_exe()
    if not exe:
        return []
    root = exe.parent.parent.parent
    return [str(p) for p in (root / "c" / "bin", root / "perl" / "site" / "bin", root / "perl" / "bin") if p.exists()]


def find_java():
    local = find_exe(JRE_DIR, ["java.exe", "java"])
    if local:
        return local
    home = os.environ.get("JAVA_HOME")
    if home:
        for name in ("java.exe", "java"):
            p = Path(home) / "bin" / name
            if p.is_file():
                return p
    found = shutil.which("java")
    return Path(found) if found else None


def tomcat_installed():
    return (TOMCAT_HOME / "bin" / "bootstrap.jar").exists()


def load_versions():
    try:
        return json.loads(VERSIONS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_version(key, name):
    versions = load_versions()
    versions[key] = name
    try:
        VERSIONS_FILE.write_text(json.dumps(versions, indent=2), encoding="utf-8")
    except OSError:
        pass


def optional_missing(cfg):
    missing = []
    if cfg.get("enable_perl") and not perl_exe():
        missing.append("Perl")
    if cfg.get("enable_tomcat"):
        if not tomcat_installed():
            missing.append("Tomcat")
        if not find_java():
            missing.append("Java")
    return missing


def write_perl_wrapper():
    """The one-line launcher Apache's Action handler runs for every .pl/.cgi file."""
    CGI_DIR.mkdir(parents=True, exist_ok=True)
    exe = perl_exe()
    if IS_WIN:
        dirs = ";".join(perl_path_dirs())
        name = "reclaude-perl.bat"
        text = ("@echo off\r\n"
                f'set "PATH={dirs};%PATH%"\r\n'
                'for %%F in ("%PATH_TRANSLATED%") do cd /d "%%~dpF"\r\n'
                f'"{exe}" "%PATH_TRANSLATED%"\r\n')
    else:
        name = "reclaude-perl.sh"
        text = f'#!/bin/sh\ncd "$(dirname "$PATH_TRANSLATED")"\nexec "{exe}" "$PATH_TRANSLATED"\n'
    path = CGI_DIR / name
    path.write_bytes(text.encode("utf-8"))
    if not IS_WIN:
        path.chmod(0o755)
    return name


# ---- virtual hosts + hosts file

VHOST_NAME = re.compile(r"^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?$")
HOSTS_BEGIN = "# ReClaude begin (managed, do not edit)"
HOSTS_END = "# ReClaude end"


def hosts_path():
    override = os.environ.get("RECLAUDE_HOSTS")
    if override:
        return Path(override)
    return Path(r"C:\Windows\System32\drivers\etc\hosts") if IS_WIN else Path("/etc/hosts")


def load_vhosts():
    try:
        data = json.loads(VHOSTS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []
    out = []
    for v in data if isinstance(data, list) else []:
        if not isinstance(v, dict):
            continue
        name = str(v.get("name", "")).strip().lower()
        path = str(v.get("path", "")).strip()
        if VHOST_NAME.match(name) and path:
            out.append({"name": name, "path": path, "ssl": bool(v.get("ssl", True))})
    return out


def save_vhosts(items):
    VHOSTS_FILE.write_text(json.dumps(items, indent=2), encoding="utf-8")


def hosts_names(items):
    return sorted({v["name"] for v in items if not (v["name"] == "localhost" or v["name"].endswith(".localhost"))})


def hosts_split(text):
    """Return (text_without_our_block, names_in_our_block)."""
    names = []
    m = re.search(rf"^{re.escape(HOSTS_BEGIN)}.*?^{re.escape(HOSTS_END)}[ \t]*\r?\n?", text, flags=re.S | re.M)
    if not m:
        return text, names
    for line in m.group(0).splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == "127.0.0.1":
            names.append(parts[1])
    return text[:m.start()] + text[m.end():], sorted(names)


def read_hosts_text():
    return hosts_path().read_bytes().decode("latin-1")


def hosts_in_sync(names):
    try:
        text = read_hosts_text()
    except OSError:
        return not names
    return hosts_split(text)[1] == sorted(names)


def sync_hosts(names):
    """Write our managed block into the hosts file, byte-exact. Raises PermissionError without administrator rights."""
    path = hosts_path()
    text = read_hosts_text()
    nl = "\r\n" if "\r\n" in text else "\n"
    base, _ = hosts_split(text)
    base = base.rstrip("\r\n")
    new = base + nl
    if names:
        new += nl.join([HOSTS_BEGIN] + [f"127.0.0.1 {n}" for n in sorted(names)] + [HOSTS_END]) + nl
    if new == text:
        return False
    path.write_bytes(new.encode("latin-1"))
    return True


SERVICE_SDDL = (
    "D:(A;;CCLCSWRPWPDTLOCRRC;;;SY)(A;;CCDCLCSWRPWPDTLOCRSDRCWDWO;;;BA)"
    "(A;;CCLCSWRPWPDTLOCRRC;;;IU)S:(AU;FA;CCDCLCSWRPWPDTLOCRSDRCWDWO;;;WD)"
)


def sc_state(name):
    """Windows service state (RUNNING, STOPPED, START_PENDING...) or None when it is not installed."""
    if not IS_WIN:
        return None
    out = sh(["sc", "query", name], timeout=15)
    if re.search(r"FAILED\s+1060|does not exist", out, re.I):
        return None
    m = re.search(r"STATE\s*:\s*\d+\s+([A-Z_]+)", out)
    return m.group(1) if m else None


def is_admin():
    if not IS_WIN:
        return False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_elevated(args):
    """Re-run ReClaude with the given arguments after a Windows UAC prompt."""
    import ctypes
    if getattr(sys, "frozen", False):
        exe, params = sys.executable, subprocess.list2cmdline(args)
    else:
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        exe = str(pythonw if pythonw.exists() else sys.executable)
        params = subprocess.list2cmdline([str(Path(__file__).resolve())] + list(args))
    return ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, str(BASE), 1) > 32


def set_service_environment(name, env):
    import winreg
    key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SYSTEM\CurrentControlSet\Services\{name}", 0, winreg.KEY_SET_VALUE)
    try:
        winreg.SetValueEx(key, "Environment", 0, winreg.REG_MULTI_SZ, [f"{k}={v}" for k, v in env.items()])
    finally:
        winreg.CloseKey(key)


def wait_service(name, targets, timeout):
    end = time.time() + timeout
    while time.time() < end:
        if sc_state(name) in targets:
            return True
        time.sleep(1)
    return sc_state(name) in targets


def finish_service_setup(name, description):
    run(["sc", "config", name, "start=", "auto"])
    run(["sc", "description", name, description])
    run(["sc", "failure", name, "reset=", "86400", "actions=", "restart/5000/restart/5000/restart/10000"])
    run(["sc", "sdset", name, SERVICE_SDDL])


def remove_windows_service(name, native_remove):
    if sc_state(name) is None:
        raise RuntimeError("That service is not installed")
    run(["sc", "stop", name])
    wait_service(name, (None, "STOPPED"), 60)
    try:
        native_remove()
    except Exception:
        pass
    if sc_state(name) is not None:
        run(["sc", "delete", name])
    time.sleep(1)
    if sc_state(name) is not None:
        raise RuntimeError("The service is marked for deletion. Close the Windows Services window and try again, or restart Windows.")


def ensure_cert(apache_root, log):
    cert, key = SSL_DIR / "localhost.crt", SSL_DIR / "localhost.key"
    if cert.exists() and key.exists():
        return cert, key
    openssl = find_exe(Path(apache_root), ["openssl.exe", "openssl"]) or shutil.which("openssl")
    if not openssl:
        log("HTTPS disabled: openssl was not found")
        return None
    SSL_DIR.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    cnf = Path(apache_root) / "conf" / "openssl.cnf"
    if cnf.exists():
        env["OPENSSL_CONF"] = str(cnf)
    try:
        r = run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert,
                 "-days", "825", "-sha256", "-subj", "/CN=localhost",
                 "-addext", "subjectAltName=DNS:localhost,DNS:*.localhost,IP:127.0.0.1"], timeout=90, env=env)
        ok = r.returncode == 0 and cert.exists() and key.exists()
        err = (r.stderr or r.stdout or "").strip()
    except Exception as e:
        ok, err = False, str(e)
    if not ok:
        log("HTTPS disabled: could not create a certificate: " + err[-300:])
        for f in (cert, key):
            try:
                f.unlink()
            except OSError:
                pass
        return None
    log("created a local HTTPS certificate for localhost and *.localhost")
    return cert, key


# ---------------------------------------------------------------- config rendering

APACHE_MODULES = [
    "access_compat", "alias", "auth_basic", "authn_core", "authn_file", "authz_core",
    "authz_host", "authz_user", "autoindex", "deflate", "dir", "env", "expires",
    "filter", "headers", "log_config", "mime", "negotiation", "rewrite", "setenvif",
    "vhost_alias",
]


def php_module_lines(php_root, dll, ts):
    return f'LoadFile "{fwd(ts)}"\nLoadModule php_module "{fwd(dll)}"\nPHPIniDir "{fwd(CONF)}"\n'


def vhost_block(name, path, port, ssl_lines):
    p = fwd(path)
    return (
        f'<VirtualHost *:{port}>\n    ServerName {name}\n    DocumentRoot "{p}"\n{ssl_lines}'
        f'    <Directory "{p}">\n        Options Indexes FollowSymLinks\n        AllowOverride All\n        Require all granted\n    </Directory>\n'
        "</VirtualHost>\n"
    )


def build_vhosts(port, ssl, cfg):
    ssl_lines = ""
    if ssl:
        ssl_lines = f'    SSLEngine on\n    SSLCertificateFile "{fwd(ssl["cert"])}"\n    SSLCertificateKeyFile "{fwd(ssl["key"])}"\n'
    out = f'<VirtualHost *:{port}>\n    ServerName localhost\n    DocumentRoot "{fwd(WWW)}"\n{ssl_lines}</VirtualHost>\n'
    for v in load_vhosts():
        if ssl and not v["ssl"]:
            continue
        out += vhost_block(v["name"], v["path"], port, ssl_lines)
    if cfg["auto_vhosts"]:
        out += (
            f'<VirtualHost *:{port}>\n    ServerName auto.localhost\n    ServerAlias *.localhost\n'
            f'    UseCanonicalName Off\n    VirtualDocumentRoot "{fwd(WWW)}/%1"\n{ssl_lines}</VirtualHost>\n'
        )
    return out


def render_httpd_conf(apache_root, php_lines, port, ssl, cfg, perl_wrapper=None, extra_modules=()):
    modules = list(APACHE_MODULES) + list(extra_modules) + (["ssl"] if ssl else []) + (["cgi", "actions"] if perl_wrapper else [])
    seen, ordered = set(), []
    for m in modules:
        if m not in seen:
            seen.add(m)
            ordered.append(m)
    mods = "\n".join(f"LoadModule {m}_module modules/mod_{m}.so" for m in ordered)
    loopback = not cfg["allow_lan"]
    listen = f"Listen 127.0.0.1:{port}" if loopback else f"Listen {port}"
    if ssl:
        listen += f"\nListen 127.0.0.1:{ssl['port']}" if loopback else f"\nListen {ssl['port']}"
    pma = ""
    if (PMA / "index.php").exists():
        access = "Require all granted" if cfg["allow_lan"] else "Require local"
        pma = f"""
Alias /phpmyadmin "{fwd(PMA)}"
<Directory "{fwd(PMA)}">
    Options FollowSymLinks
    AllowOverride None
    DirectoryIndex index.php
    {access}
</Directory>
"""
    cgi = ""
    if perl_wrapper:
        cgi = f"""
ScriptAlias /cgi-bin/ "{fwd(CGI_DIR)}/"
<Directory "{fwd(CGI_DIR)}">
    AllowOverride None
    Options +ExecCGI
    Require all granted
</Directory>
Action reclaude-perl "/cgi-bin/{perl_wrapper}" virtual
AddHandler reclaude-perl .pl .cgi
"""
    vhosts = build_vhosts(port, None, cfg) + (build_vhosts(ssl["port"], ssl, cfg) if ssl else "")
    return f"""{HTTPD_HEAD_EXTRA}ServerRoot "{fwd(apache_root)}"
{listen}
{mods}
{php_lines}ServerName localhost:{port}
ServerAdmin admin@localhost
PidFile "{fwd(RUN / 'httpd.pid')}"
ErrorLog "{fwd(LOGS / 'apache_error.log')}"
LogLevel warn
LogFormat "%h %l %u %t \\"%r\\" %>s %b" common
CustomLog "{fwd(LOGS / 'apache_access.log')}" common
TypesConfig "{fwd(Path(apache_root) / 'conf' / 'mime.types')}"
AddDefaultCharset UTF-8
DocumentRoot "{fwd(WWW)}"
<Directory />
    AllowOverride None
    Require all denied
</Directory>
<Directory "{fwd(WWW)}">
    Options Indexes FollowSymLinks
    AllowOverride All
    Require all granted
</Directory>
DirectoryIndex index.php index.html index.htm
<FilesMatch "\\.php$">
    SetHandler application/x-httpd-php
</FilesMatch>
<Files ".ht*">
    Require all denied
</Files>
EnableSendfile Off
{pma}{cgi}
{vhosts}
IncludeOptional "{fwd(USERCONF / 'httpd.conf')}"
"""


def render_php_ini(php_root, cfg, smtp_port):
    src = Path(php_root) / "php.ini-development"
    text = src.read_text(encoding="utf-8", errors="replace") if src.exists() else ""
    ext_dir = fwd(Path(php_root) / "ext")
    text = re.sub(r'^;\s*extension_dir\s*=\s*"ext"', f'extension_dir = "{ext_dir}"', text, flags=re.M)
    for ext in cfg["php_extensions"]:
        text = re.sub(rf"^;\s*extension={ext}\s*$", f"extension={ext}", text, flags=re.M)
    text = re.sub(r"^;\s*date\.timezone\s*=.*$", f'date.timezone = "{cfg["timezone"]}"', text, flags=re.M)
    text += (
        f'\n[ReClaude]\nerror_log = "{fwd(LOGS / "php_error.log")}"\n'
        f'upload_tmp_dir = "{fwd(TMP)}"\n'
        f'session.save_path = "{fwd(TMP)}"\n'
        "upload_max_filesize = 128M\npost_max_size = 128M\nmemory_limit = 512M\n"
        f'SMTP = 127.0.0.1\nsmtp_port = {smtp_port}\nsendmail_from = "dev@localhost"\n\n'
    )
    return text + read_user("php.ini")


def render_my_ini(mariadb_root, port):
    return f"""[client]
port={port}
host=127.0.0.1

[mysqld]
port={port}
bind-address=127.0.0.1
basedir={fwd(mariadb_root)}
datadir={fwd(DATA / 'mysql')}
pid-file={fwd(RUN / 'mariadb.pid')}
log_error={fwd(LOGS / 'mariadb_error.log')}
character-set-server=utf8mb4
collation-server=utf8mb4_general_ci
skip-name-resolve
innodb_flush_log_at_trx_commit=1
innodb_buffer_pool_size=128M
max_allowed_packet=128M

""" + read_user("my.ini")


def php_quote(value):
    return value.replace("\\", "\\\\").replace("'", "\\'")


def render_pma_config(port, password):
    secret = "".join(random.choice(string.ascii_letters + string.digits) for _ in range(32))
    return f"""<?php
$cfg['blowfish_secret'] = '{secret}';
$i = 1;
$cfg['Servers'][$i]['auth_type'] = 'config';
$cfg['Servers'][$i]['host'] = '127.0.0.1';
$cfg['Servers'][$i]['port'] = '{port}';
$cfg['Servers'][$i]['user'] = 'root';
$cfg['Servers'][$i]['password'] = '{php_quote(password)}';
$cfg['Servers'][$i]['AllowNoPassword'] = true;
$cfg['TempDir'] = '{fwd(TMP / "pma")}';
$cfg['UploadDir'] = '';
$cfg['SaveDir'] = '';
"""


# ---------------------------------------------------------------- services

class Service:
    label = ""
    logfile = ""
    stop_timeout = 20

    def __init__(self, app):
        self.app = app
        self.proc = None
        self.state = "stopped"
        self.port = None
        self.wanted = False
        self.restarts = 0
        self.gen = 0
        self.lock = threading.RLock()

    def prepare(self):
        raise NotImplementedError

    def command(self):
        raise NotImplementedError

    def wait_ready(self, timeout=30):
        raise NotImplementedError

    def graceful(self):
        self.proc.terminate()

    def pidfile(self):
        return None

    def errorlog(self):
        return None

    def log(self, msg):
        self.app.log(f"[{self.label}] {msg}")

    def pid(self):
        if self.via_service:
            return "service" if self.state == "running" else None
        return self.proc.pid if self.proc and self.proc.poll() is None else None

    def port_text(self):
        return str(self.port) if self.port and self.state != "stopped" else ""

    def choose_port(self, preferred, fallbacks):
        cfg = self.app.cfg
        candidates = [preferred] + [p for p in fallbacks if p != preferred]
        for port in candidates:
            if port_free(port):
                if port != preferred:
                    self.log(f"port {preferred} is busy, using {port} instead")
                return port
            why, owner = explain_port(port)
            self.log(why)
            if owner and cfg["kill_stale_stack_processes"] and owner[1].lower() in KILLABLE:
                self.log(f"killing leftover {owner[1]} to free port {port}")
                kill_pid(owner[0])
                time.sleep(1.5)
                if port_free(port):
                    return port
            if not cfg["auto_port"]:
                raise RuntimeError(why)
        raise RuntimeError("no free port found")

    service_name = None
    service_installed = False
    via_service = False

    def installed_as_service(self):
        return bool(self.service_name) and sc_state(self.service_name) is not None

    def adopt_ports(self):
        pass

    def adopt(self):
        self.via_service = True
        self.adopt_ports()
        self.wanted = True
        self.state = "running"
        self.log(f"attached to the running Windows service {self.service_name} (port {self.port_text() or self.port})")

    def alive(self):
        if self.proc:
            return self.proc.poll() is None
        if self.via_service:
            return sc_state(self.service_name) in ("RUNNING", "START_PENDING")
        return False

    def start_service(self):
        self.via_service = True
        self.proc = None
        self.log("starting the Windows service...")
        r = run(["sc", "start", self.service_name])
        out = ((r.stdout or "") + (r.stderr or "")).strip()
        if r.returncode not in (0, 1056):
            if "FAILED 5" in out or "denied" in out.lower():
                raise RuntimeError("Windows denied access to the service. Run ReClaude as administrator once, "
                                   "or remove and reinstall the service from the Config menu.")
            raise RuntimeError(out[-300:] or "sc start failed")

    def stop_service(self):
        self.state = "stopping"
        self.log("stopping the Windows service...")
        r = run(["sc", "stop", self.service_name])
        out = ((r.stdout or "") + (r.stderr or "")).strip()
        if r.returncode not in (0, 1062) and ("FAILED 5" in out or "denied" in out.lower()):
            self.log("Windows denied stopping the service. Run ReClaude as administrator or reinstall the service.")
        if wait_service(self.service_name, (None, "STOPPED"), self.stop_timeout + 40):
            self.via_service = False
            self.state = "stopped"
            self.log("stopped")
        else:
            self.state = "running"
            self.log("the service did not stop in time")

    def install_service(self):
        raise RuntimeError(f"{self.label} cannot run as a Windows service")

    def remove_service(self):
        raise RuntimeError(f"{self.label} cannot run as a Windows service")

    def launch(self):
        cmd, cwd, env = self.command()
        out = open(LOGS / f"{self.label.lower()}_console.log", "ab")
        self.log("starting...")
        self.proc = subprocess.Popen(
            [str(c) for c in cmd], cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
            stdout=out, stderr=subprocess.STDOUT, creationflags=NOWIN | NEWGROUP,
            start_new_session=not IS_WIN,
        )

    def show_tail(self):
        if self.proc is not None:
            self.proc.poll()
            if self.proc.returncode in VC_CRASH_CODES:
                self.log(f"Windows says a required DLL is missing. Install the Visual C++ runtime: {VC_URL}")
        for path in (self.errorlog(), LOGS / f"{self.label.lower()}_console.log"):
            if path and Path(path).exists():
                lines = tail(path)
                if lines:
                    self.log(f"last lines of {Path(path).name}:")
                    for line in lines:
                        self.log("    " + line)
                    return

    def start(self):
        with self.lock:
            if self.state in ("running", "starting", "stopping"):
                return
            self.state = "starting"
            self.wanted = True
            self.restarts = 0
            self.gen += 1
            gen = self.gen
        try:
            if self.installed_as_service() and sc_state(self.service_name) in ("RUNNING", "START_PENDING"):
                self.adopt()
                return
            self.prepare()
            if self.installed_as_service():
                self.start_service()
            else:
                self.via_service = False
                self.launch()
            if not self.wait_ready():
                raise RuntimeError("started but never became ready")
            self.state = "running"
            self.log(f"running on port {self.port}")
            if not self.via_service:
                threading.Thread(target=self.watch, args=(gen,), daemon=True).start()
        except Exception as e:
            self.log(f"FAILED: {e}")
            self.show_tail()
            self.wanted = False
            self.force_kill()
            self.state = "crashed"

    def watch(self, gen):
        while self.wanted and self.gen == gen:
            time.sleep(1)
            if not (self.wanted and self.gen == gen and self.proc and self.proc.poll() is not None):
                continue
            self.log(f"exited unexpectedly (code {self.proc.returncode})")
            self.show_tail()
            if not self.app.cfg["auto_restart"] or self.restarts >= 3:
                self.state = "crashed"
                self.wanted = False
                return
            self.restarts += 1
            self.state = "starting"
            self.log(f"auto-restart attempt {self.restarts}/3")
            time.sleep(2 * self.restarts)
            try:
                self.prepare()
                self.launch()
                if not self.wait_ready():
                    raise RuntimeError("restart failed")
                self.state = "running"
                self.log("recovered")
            except Exception as e:
                self.log(f"restart failed: {e}")
                self.show_tail()
                self.state = "crashed"
                self.wanted = False
                return

    def force_kill(self):
        if self.proc and self.proc.poll() is None:
            kill_pid(self.proc.pid)
            try:
                self.proc.wait(5)
            except Exception:
                pass

    def stop(self):
        self.wanted = False
        self.gen += 1
        with self.lock:
            if self.via_service:
                self.stop_service()
                return
            if self.proc and self.proc.poll() is None:
                self.state = "stopping"
                self.log("stopping gracefully...")
                try:
                    self.graceful()
                    self.proc.wait(timeout=self.stop_timeout)
                except Exception:
                    self.log("graceful stop did not finish, forcing")
                    self.force_kill()
            self.proc = None
            self.state = "stopped"
            pf = self.pidfile()
            if pf:
                stale_pidfile(pf)
            self.log("stopped")


class Apache(Service):
    label = "Apache"
    logfile = "apache_error.log"
    stop_timeout = 15

    def __init__(self, app):
        super().__init__(app)
        self.ssl_port = None

    def exe(self):
        exe = find_exe(BIN / "apache", ["httpd.exe", "httpd"])
        if not exe:
            raise RuntimeError("Apache is not installed. Click Install / Repair.")
        return exe

    def php_setup(self):
        php_root = BIN / "php"
        dll = next(php_root.glob("php*apache2_4.dll"), None) if php_root.exists() else None
        ts = next(php_root.glob("php*ts.dll"), None) if php_root.exists() else None
        if not dll or not ts:
            raise RuntimeError("PHP (Thread Safe x64 build) is not installed. Click Install / Repair.")
        return php_root, php_module_lines(php_root, dll, ts)

    def pidfile(self):
        return RUN / "httpd.pid"

    def errorlog(self):
        return LOGS / "apache_error.log"

    def port_text(self):
        if not self.port or self.state == "stopped":
            return ""
        return f"{self.port}/{self.ssl_port}" if self.ssl_port else str(self.port)

    def usable_modules(self, apache_root, names):
        usable = []
        for name in names:
            if (Path(apache_root) / "modules" / f"mod_{name}.so").exists():
                usable.append(name)
            else:
                self.log(f"extra module '{name}' is not part of this Apache build, skipped")
        return usable

    def prepare(self):
        exe = self.exe()
        php_root, php_lines = self.php_setup()
        stale_pidfile(self.pidfile())
        cfg = self.app.cfg
        self.port = self.choose_port(int(cfg["apache_port"]), [8080, 8081, 8000, 8888, 8090])
        apache_root = exe.parent.parent
        self.ssl_port = None
        ssl = None
        if cfg["https"]:
            pair = ensure_cert(apache_root, self.log)
            if pair:
                try:
                    self.ssl_port = self.choose_port(int(cfg["ssl_port"]), [8443, 4443, 9443])
                    ssl = {"port": self.ssl_port, "cert": pair[0], "key": pair[1]}
                except RuntimeError:
                    self.log("HTTPS disabled: no free HTTPS port")
        smtp = self.app.mail.port or int(cfg["smtp_port"])
        (CONF / "php.ini").write_text(render_php_ini(php_root, cfg, smtp), encoding="utf-8")
        conf = CONF / "httpd.conf"
        extras = self.usable_modules(apache_root, cfg.get("apache_extra_modules", []))
        wrapper = write_perl_wrapper() if (cfg.get("enable_perl") and perl_exe()) else None
        conf.write_text(render_httpd_conf(apache_root, php_lines, self.port, ssl, cfg, wrapper, extras), encoding="utf-8")
        _cmd, cwd, env = self.command()
        out = sh([str(exe), "-t", "-f", str(conf)], timeout=30, env=env, cwd=str(cwd))
        if "Syntax OK" not in out:
            raise RuntimeError("Apache config check failed:\n" + out.strip())

    def command(self):
        exe = self.exe()
        env = os.environ.copy()
        env["PATH"] = str(BIN / "php") + os.pathsep + env.get("PATH", "")
        env["PHPRC"] = str(CONF)
        return [exe, "-f", CONF / "httpd.conf"], exe.parent, env

    def graceful(self):
        if IS_WIN:
            exe = self.exe()
            run([exe, "-f", CONF / "httpd.conf", "-k", "shutdown"], timeout=20, cwd=str(exe.parent))
        else:
            self.proc.terminate()

    service_name = "ReClaudeApache"

    def adopt_ports(self):
        try:
            text = (CONF / "httpd.conf").read_text(encoding="utf-8")
            ports = [int(p) for p in re.findall(r"^Listen (?:127\.0\.0\.1:)?(\d+)", text, flags=re.M)]
            self.port = ports[0] if ports else int(self.app.cfg["apache_port"])
            self.ssl_port = ports[1] if len(ports) > 1 else None
        except Exception:
            self.port = int(self.app.cfg["apache_port"])

    def install_service(self):
        if not IS_WIN:
            raise RuntimeError("Windows services are only available on Windows")
        if sc_state(self.service_name) is not None:
            raise RuntimeError("The Apache service is already installed")
        self.prepare()
        exe = self.exe()
        r = run([exe, "-k", "install", "-n", self.service_name, "-f", CONF / "httpd.conf"], cwd=str(exe.parent))
        out = ((r.stdout or "") + (r.stderr or "")).strip()
        if r.returncode != 0 and "successfully" not in out.lower():
            raise RuntimeError("Apache service install failed:\n" + out[-400:])
        set_service_environment(self.service_name, {"PATH": str(BIN / "php") + os.pathsep + os.environ.get("PATH", ""), "PHPRC": str(CONF)})
        finish_service_setup(self.service_name, "ReClaude Apache web server")
        return "Apache is now a Windows service that starts with Windows. Start and Stop in ReClaude control it."

    def remove_service(self):
        exe = self.exe()
        remove_windows_service(self.service_name, lambda: run([exe, "-k", "uninstall", "-n", self.service_name], cwd=str(exe.parent)))
        return "The Apache service was removed."

    def wait_ready(self, timeout=25):
        end = time.time() + timeout
        while time.time() < end:
            if not self.alive():
                return False
            try:
                local_get(f"http://127.0.0.1:{self.port}/", timeout=2)
                return True
            except urllib.error.HTTPError:
                return True
            except Exception:
                time.sleep(0.5)
        return False


class MariaDB(Service):
    label = "MariaDB"
    logfile = "mariadb_error.log"
    stop_timeout = 40

    def exe(self):
        exe = find_exe(BIN / "mariadb", ["mariadbd.exe", "mysqld.exe", "mariadbd", "mysqld"])
        if not exe:
            raise RuntimeError("MariaDB is not installed. Click Install / Repair.")
        return exe

    def admin(self):
        return find_exe(BIN / "mariadb", ["mariadb-admin.exe", "mysqladmin.exe", "mariadb-admin", "mysqladmin"])

    def admin_args(self):
        args = [str(self.admin()), "-uroot", "-h127.0.0.1", f"--port={self.port}"]
        pw = self.app.cfg.get("mysql_root_password", "")
        if pw:
            args.append(f"--password={pw}")
        return args

    def pidfile(self):
        return RUN / "mariadb.pid"

    def errorlog(self):
        return LOGS / "mariadb_error.log"

    def prepare(self):
        exe = self.exe()
        root = exe.parent.parent
        stale_pidfile(self.pidfile())
        cfg = self.app.cfg
        self.port = self.choose_port(int(cfg["mysql_port"]), [3307, 3308, 3309, 3310])
        (CONF / "my.ini").write_text(render_my_ini(root, self.port), encoding="utf-8")
        if not (DATA / "mysql" / "mysql").exists():
            self.log("first run: initialising data directory...")
            installer = find_exe(BIN / "mariadb", ["mariadb-install-db.exe", "mysql_install_db.exe", "mariadb-install-db"])
            if not installer:
                raise RuntimeError("mariadb-install-db was not found in the MariaDB package")
            (DATA / "mysql").mkdir(parents=True, exist_ok=True)
            r = run([installer, f"--datadir={DATA / 'mysql'}", f"--port={self.port}"], timeout=180)
            if r.returncode != 0:
                raise RuntimeError("data directory init failed:\n" + (r.stdout + r.stderr).strip())
        if PMA.exists():
            (PMA / "config.inc.php").write_text(render_pma_config(self.port, cfg.get("mysql_root_password", "")), encoding="utf-8")

    def command(self):
        exe = self.exe()
        return [exe, f"--defaults-file={CONF / 'my.ini'}", "--console"], exe.parent, os.environ.copy()

    def graceful(self):
        if self.admin():
            run(self.admin_args() + ["shutdown"], timeout=45)
        else:
            self.proc.terminate()

    def tool(self, names):
        return find_exe(BIN / "mariadb", names)

    def password_args(self):
        pw = self.app.cfg.get("mysql_root_password", "")
        return [f"--password={pw}"] if pw else []

    def backup(self, dest=None):
        """Dump every database into a compressed .sql.gz file and return its path."""
        if self.state != "running":
            raise RuntimeError("Start MariaDB first")
        dump = self.tool(["mariadb-dump.exe", "mysqldump.exe", "mariadb-dump", "mysqldump"])
        if not dump:
            raise RuntimeError("mariadb-dump was not found in the MariaDB package")
        BACKUPS.mkdir(parents=True, exist_ok=True)
        dest = Path(dest) if dest else BACKUPS / f"mariadb-{time.strftime('%Y%m%d-%H%M%S')}.sql.gz"
        part = dest.with_name(dest.name + ".part")
        args = [str(dump), "-uroot", "-h127.0.0.1", f"--port={self.port}"] + self.password_args() + [
            "--default-character-set=utf8mb4", "--all-databases", "--single-transaction", "--routines", "--events", "--triggers", "--hex-blob"]
        with tempfile.TemporaryFile() as err:
            proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err, creationflags=NOWIN)
            with gzip.open(part, "wb") as out:
                shutil.copyfileobj(proc.stdout, out)
            rc = proc.wait()
            if rc != 0:
                err.seek(0)
                message = err.read().decode("utf-8", "replace").strip()
                try:
                    part.unlink()
                except OSError:
                    pass
                raise RuntimeError("Backup failed:\n" + message[-400:])
        os.replace(part, dest)
        self.prune_backups()
        return dest

    def prune_backups(self):
        keep = max(1, int(self.app.cfg.get("db_backup_keep", 10)))
        files = sorted(BACKUPS.glob("mariadb-*.sql.gz"))
        for old in files[:-keep]:
            try:
                old.unlink()
            except OSError:
                pass

    def restore(self, path):
        """Load a .sql or .sql.gz file into the running server (replaces matching databases)."""
        if self.state != "running":
            raise RuntimeError("Start MariaDB first")
        client = self.tool(["mariadb.exe", "mysql.exe", "mariadb", "mysql"])
        if not client:
            raise RuntimeError("The mariadb client was not found in the MariaDB package")
        path = Path(path)
        opener = gzip.open if path.suffix == ".gz" else open
        args = [str(client), "-uroot", "-h127.0.0.1", f"--port={self.port}"] + self.password_args() + ["--default-character-set=utf8mb4", "--max-allowed-packet=128M"]
        with tempfile.TemporaryFile() as err:
            proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err, creationflags=NOWIN)
            try:
                with opener(path, "rb") as src:
                    shutil.copyfileobj(src, proc.stdin)
            except (BrokenPipeError, OSError):
                pass
            finally:
                try:
                    proc.stdin.close()
                except OSError:
                    pass
            rc = proc.wait()
            if rc != 0:
                err.seek(0)
                raise RuntimeError("Restore failed:\n" + err.read().decode("utf-8", "replace").strip()[-400:])

    def stop(self):
        if self.app.cfg.get("db_backup_on_stop") and self.state == "running":
            try:
                self.log(f"backing up before stopping: {self.backup()}")
            except Exception as e:
                self.log(f"backup before stop failed: {e}")
        super().stop()

    service_name = "ReClaudeMariaDB"

    def adopt_ports(self):
        try:
            text = (CONF / "my.ini").read_text(encoding="utf-8")
            m = re.search(r"^port=(\d+)", text, flags=re.M)
            self.port = int(m.group(1)) if m else int(self.app.cfg["mysql_port"])
        except Exception:
            self.port = int(self.app.cfg["mysql_port"])

    def install_service(self):
        if not IS_WIN:
            raise RuntimeError("Windows services are only available on Windows")
        if sc_state(self.service_name) is not None:
            raise RuntimeError("The MariaDB service is already installed")
        self.prepare()
        exe = self.exe()
        r = run([exe, "--install", self.service_name, f"--defaults-file={CONF / 'my.ini'}"], cwd=str(exe.parent))
        out = ((r.stdout or "") + (r.stderr or "")).strip()
        if r.returncode != 0 and "successfully" not in out.lower():
            raise RuntimeError("MariaDB service install failed:\n" + out[-400:])
        finish_service_setup(self.service_name, "ReClaude MariaDB database server")
        return "MariaDB is now a Windows service that starts with Windows. Start and Stop in ReClaude control it."

    def remove_service(self):
        exe = self.exe()
        remove_windows_service(self.service_name, lambda: run([exe, "--remove", self.service_name], cwd=str(exe.parent)))
        return "The MariaDB service was removed."

    def wait_ready(self, timeout=60):
        end = time.time() + timeout
        while time.time() < end:
            if not self.alive():
                return False
            if self.admin():
                try:
                    if run(self.admin_args() + ["ping"], timeout=10).returncode == 0:
                        return True
                except Exception:
                    pass
            else:
                try:
                    socket.create_connection(("127.0.0.1", self.port), timeout=1).close()
                    return True
                except OSError:
                    pass
            time.sleep(1)
        return False


# ---------------------------------------------------------------- mail catcher

MAIL_ID = re.compile(r"^\d{14}-[0-9a-f]{8}\.eml$")


class MailStore:
    def __init__(self, folder):
        self.dir = Path(folder)
        self.dir.mkdir(parents=True, exist_ok=True)

    def save(self, raw, sender, recipients):
        name = f"{time.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8]}.eml"
        header = f"X-Envelope-From: {sender}\r\nX-Envelope-To: {', '.join(recipients)}\r\n".encode("utf-8", "replace")
        (self.dir / name).write_bytes(header + raw)
        return name

    def path(self, mail_id):
        if mail_id and MAIL_ID.match(mail_id):
            p = self.dir / mail_id
            return p if p.exists() else None
        return None

    def listing(self):
        items = []
        for p in sorted(self.dir.glob("*.eml"), reverse=True):
            try:
                msg = BytesParser(policy=policy.default).parsebytes(p.read_bytes(), headersonly=True)
                items.append({
                    "id": p.name,
                    "date": str(msg["date"] or ""),
                    "from": str(msg["from"] or msg["x-envelope-from"] or ""),
                    "to": str(msg["to"] or msg["x-envelope-to"] or ""),
                    "subject": str(msg["subject"] or "(no subject)"),
                    "size": p.stat().st_size,
                })
            except Exception:
                items.append({"id": p.name, "date": "", "from": "?", "to": "?", "subject": "(unreadable)", "size": 0})
        return items

    def ordered(self):
        return sorted(self.dir.glob("*.eml"))

    def parts(self, mail_id):
        """Return (sender, recipients, message_bytes) with the envelope headers split off."""
        p = self.path(mail_id)
        if not p:
            return None
        lines = p.read_bytes().split(b"\r\n")
        sender, rcpts, i = "", [], 0
        while i < len(lines) and lines[i].startswith((b"X-Envelope-From:", b"X-Envelope-To:")):
            key, _, value = lines[i].decode("utf-8", "replace").partition(":")
            if key == "X-Envelope-From":
                sender = value.strip()
            else:
                rcpts = [x.strip() for x in value.split(",") if x.strip()]
            i += 1
        return sender, rcpts, b"\r\n".join(lines[i:])

    def delete(self, mail_id):
        p = self.path(mail_id)
        if p:
            p.unlink()

    def clear(self):
        for p in self.dir.glob("*.eml"):
            try:
                p.unlink()
            except OSError:
                pass


class SmtpServer:
    MAX_SIZE = 25 * 1024 * 1024

    def __init__(self, store, port, on_mail):
        self.store = store
        self.port = port
        self.on_mail = on_mail
        self.loop = None
        self.server = None
        self.thread = None
        self.error = None
        self.ready = threading.Event()

    def start(self):
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        self.ready.wait(8)
        if self.error:
            raise self.error

    def _run(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        try:
            self.server = self.loop.run_until_complete(asyncio.start_server(self._client, "127.0.0.1", self.port, limit=1 << 20))
        except Exception as e:
            self.error = e
            self.ready.set()
            return
        self.ready.set()
        try:
            self.loop.run_forever()
        finally:
            self.server.close()
            tasks = [t for t in asyncio.all_tasks(self.loop)]
            for t in tasks:
                t.cancel()
            self.loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))
            self.loop.close()

    def stop(self):
        if self.loop and self.loop.is_running():
            self.loop.call_soon_threadsafe(self.loop.stop)
        if self.thread:
            self.thread.join(5)

    async def _line(self, reader):
        return await asyncio.wait_for(reader.readline(), 60)

    async def _client(self, reader, writer):
        def send(text):
            writer.write(text.encode("ascii", "replace") + b"\r\n")

        sender, rcpts = "", []
        try:
            send("220 ReClaude mail catcher")
            await writer.drain()
            while True:
                raw = await self._line(reader)
                if not raw:
                    break
                cmd = raw.decode("utf-8", "replace").strip()
                up = cmd.upper()
                if up.startswith("EHLO"):
                    send("250-ReClaude")
                    send("250 SIZE %d" % self.MAX_SIZE)
                elif up.startswith("HELO"):
                    send("250 ReClaude")
                elif up.startswith("MAIL FROM"):
                    m = re.search(r"<([^>]*)>", cmd)
                    sender = m.group(1) if m else cmd[10:].strip()
                    rcpts = []
                    send("250 OK")
                elif up.startswith("RCPT TO"):
                    m = re.search(r"<([^>]*)>", cmd)
                    rcpts.append(m.group(1) if m else cmd[8:].strip())
                    send("250 OK")
                elif up == "DATA":
                    if not rcpts:
                        send("503 need RCPT first")
                    else:
                        send("354 end with <CRLF>.<CRLF>")
                        await writer.drain()
                        body, size, too_big = [], 0, False
                        while True:
                            line = await self._line(reader)
                            if not line:
                                return
                            if line in (b".\r\n", b".\n"):
                                break
                            if line.startswith(b".."):
                                line = line[1:]
                            size += len(line)
                            if size > self.MAX_SIZE:
                                too_big = True
                            elif not too_big:
                                body.append(line)
                        if too_big:
                            send("552 message too large")
                        else:
                            name = self.store.save(b"".join(body), sender, rcpts)
                            self.on_mail(name, sender, list(rcpts))
                            send("250 OK queued")
                        sender, rcpts = "", []
                elif up == "RSET":
                    sender, rcpts = "", []
                    send("250 OK")
                elif up == "NOOP":
                    send("250 OK")
                elif up == "QUIT":
                    send("221 bye")
                    await writer.drain()
                    break
                elif up.startswith(("AUTH", "STARTTLS")):
                    send("502 not supported, no login needed")
                else:
                    send("500 unrecognised command")
                await writer.drain()
        except (asyncio.TimeoutError, ConnectionError, asyncio.CancelledError):
            pass
        except Exception:
            pass
        finally:
            try:
                writer.close()
            except Exception:
                pass


INBOX_CSS = (
    "body{font-family:system-ui,Segoe UI,sans-serif;margin:0;background:#f5f6f8;color:#1c2128}"
    "header{background:#10151c;color:#fff;padding:14px 22px;display:flex;align-items:center;gap:16px}"
    "header h1{font-size:18px;margin:0;flex:1}header a{color:#8bb4ff;text-decoration:none}"
    "main{max-width:980px;margin:22px auto;padding:0 16px}"
    "table{width:100%;border-collapse:collapse;background:#fff;border-radius:8px;overflow:hidden}"
    "th,td{text-align:left;padding:10px 12px;border-bottom:1px solid #e6e9ee;font-size:14px}"
    "th{background:#eef1f5;font-size:12px;text-transform:uppercase;letter-spacing:.04em}"
    "tr:hover td{background:#f9fafc}a{color:#1f5fd6}"
    "button{font:inherit;padding:6px 12px;border:1px solid #c5ccd6;border-radius:6px;background:#fff;cursor:pointer}"
    "pre{white-space:pre-wrap;background:#fff;padding:14px;border-radius:8px}"
    "iframe{width:100%;height:520px;border:1px solid #dfe3e8;border-radius:8px;background:#fff}"
    ".meta{background:#fff;border-radius:8px;padding:14px 16px;margin-bottom:14px;line-height:1.7}"
    ".empty{padding:40px;text-align:center;color:#6e7781;background:#fff;border-radius:8px}"
)


def relay_message(cfg, sender, recipients, message):
    """Send one message for real through the user's own SMTP account (Settings > Mail relay)."""
    relay = cfg.get("mail_relay") or {}
    host = str(relay.get("host", "")).strip()
    if not host:
        raise RuntimeError("No mail relay is configured (Settings > Mail relay)")
    port = int(relay.get("port") or 587)
    mode = relay.get("security", "starttls")
    ctx = ssl.create_default_context()
    smtp = smtplib.SMTP_SSL(host, port, timeout=30, context=ctx) if mode == "ssl" else smtplib.SMTP(host, port, timeout=30)
    try:
        smtp.ehlo()
        if mode == "starttls":
            smtp.starttls(context=ctx)
            smtp.ehlo()
        if relay.get("user"):
            smtp.login(relay["user"], relay.get("password", ""))
        smtp.sendmail(sender or relay.get("user") or "dev@localhost", list(recipients), message)
    finally:
        try:
            smtp.quit()
        except Exception:
            pass


class Pop3Server:
    """Lets a desktop mail client (Thunderbird, Outlook) read the caught mail. Any login is accepted; localhost only."""

    def __init__(self, store, port, host="127.0.0.1"):
        self.store = store
        self.port = port
        self.host = host
        self.sock = None
        self.running = False

    def start(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if not IS_WIN:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((self.host, self.port))
        s.listen(10)
        self.sock = s
        self.running = True
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while self.running:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                break
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def stop(self):
        self.running = False
        if self.sock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self.sock.close()
            except OSError:
                pass

    @staticmethod
    def normalize(data):
        return data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")

    def _serve(self, conn):
        def send(text):
            conn.sendall(text.encode("utf-8", "replace") + b"\r\n")

        def send_message(data, limit=None):
            lines = data.split(b"\r\n")
            if limit is not None:
                head = lines.index(b"") if b"" in lines else len(lines)
                lines = lines[:head + 1 + limit]
            out = b"\r\n".join((b"." + ln) if ln.startswith(b".") else ln for ln in lines)
            conn.sendall(out + (b"" if out.endswith(b"\r\n") else b"\r\n") + b".\r\n")

        try:
            conn.settimeout(120)
            reader = conn.makefile("rb")
            send("+OK ReClaude POP3 ready")
            authed, msgs, deleted = False, [], set()
            while True:
                line = reader.readline(1024)
                if not line:
                    return
                cmd, _, arg = line.decode("utf-8", "replace").strip().partition(" ")
                cmd = cmd.upper()
                if cmd == "QUIT":
                    if authed:
                        for i in deleted:
                            self.store.delete(msgs[i][0])
                    send("+OK bye")
                    return
                if cmd == "CAPA":
                    send("+OK\r\nUSER\r\nUIDL\r\nTOP\r\n.")
                elif cmd == "USER":
                    send("+OK")
                elif cmd == "PASS":
                    msgs = []
                    for p in self.store.ordered():
                        parts = self.store.parts(p.name)
                        if parts:
                            msgs.append((p.name, self.normalize(parts[2])))
                    authed = True
                    send(f"+OK {len(msgs)} messages")
                elif not authed:
                    send("-ERR log in first")
                elif cmd == "NOOP":
                    send("+OK")
                elif cmd == "RSET":
                    deleted.clear()
                    send("+OK")
                elif cmd == "STAT":
                    live = [m for i, m in enumerate(msgs) if i not in deleted]
                    send(f"+OK {len(live)} {sum(len(m[1]) for m in live)}")
                elif cmd in ("LIST", "UIDL"):
                    if arg:
                        n = int(arg) - 1
                        if 0 <= n < len(msgs) and n not in deleted:
                            send(f"+OK {n + 1} {len(msgs[n][1]) if cmd == 'LIST' else msgs[n][0]}")
                        else:
                            send("-ERR no such message")
                    else:
                        rows = [f"{i + 1} {len(m[1]) if cmd == 'LIST' else m[0]}" for i, m in enumerate(msgs) if i not in deleted]
                        send("+OK\r\n" + "\r\n".join(rows + ["."]) if rows else "+OK\r\n.")
                elif cmd in ("RETR", "TOP", "DELE"):
                    parts = arg.split()
                    n = int(parts[0]) - 1 if parts else -1
                    if not (0 <= n < len(msgs)) or n in deleted:
                        send("-ERR no such message")
                    elif cmd == "DELE":
                        deleted.add(n)
                        send("+OK deleted")
                    elif cmd == "RETR":
                        send(f"+OK {len(msgs[n][1])} octets")
                        send_message(msgs[n][1])
                    else:
                        send("+OK")
                        send_message(msgs[n][1], int(parts[1]) if len(parts) > 1 else 0)
                else:
                    send("-ERR unknown command")
        except (OSError, ValueError):
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass


def make_mail_handler(store, release=None, can_release=None):
    esc = htmllib.escape

    def page(title, body, refresh=False):
        meta = '<meta http-equiv="refresh" content="10">' if refresh else ""
        return (f"<!doctype html><html><head><meta charset=utf-8>{meta}<title>{esc(title)}</title>"
                f"<style>{INBOX_CSS}</style></head><body>"
                f"<header><h1>ReClaude Mail</h1><a href=\"/\">Inbox</a></header><main>{body}</main></body></html>")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def host_ok(self):
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
            return host in ("localhost", "127.0.0.1", "::1") or host.endswith(".localhost")

        def reply(self, code, body, ctype="text/html; charset=utf-8", headers=None):
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if not self.host_ok():
                return self.reply(403, "forbidden", "text/plain")
            url = urlparse(self.path)
            mail_id = (parse_qs(url.query).get("id") or [""])[0]
            if url.path == "/":
                items = store.listing()
                if not items:
                    body = '<div class="empty">No mail yet. Send with PHP mail() or SMTP 127.0.0.1 and it lands here.</div>'
                else:
                    rows = "".join(
                        f"<tr><td>{esc(i['date'])}</td><td>{esc(i['from'])}</td><td>{esc(i['to'])}</td>"
                        f"<td><a href=\"/view?id={i['id']}\">{esc(i['subject'])}</a></td></tr>" for i in items
                    )
                    body = ("<form method=post action=/clear style=\"margin-bottom:12px\"><button>Delete all</button></form>"
                            f"<table><tr><th>Date</th><th>From</th><th>To</th><th>Subject</th></tr>{rows}</table>")
                return self.reply(200, page("Inbox", body, refresh=True))
            if url.path in ("/view", "/raw"):
                path = store.path(mail_id)
                if not path:
                    return self.reply(404, page("Not found", '<div class="empty">Message not found.</div>'))
                raw = path.read_bytes()
                if url.path == "/raw":
                    return self.reply(200, raw, "text/plain; charset=utf-8")
                msg = BytesParser(policy=policy.default).parsebytes(raw)

                def body_of(kind):
                    try:
                        part = msg.get_body(preferencelist=(kind,))
                        return part.get_content() if part else ""
                    except Exception:
                        return ""

                plain, htm = body_of("plain"), body_of("html")
                files = [a.get_filename() or "(unnamed)" for a in msg.iter_attachments()]
                meta = (f"<div class=meta><b>{esc(str(msg['subject'] or '(no subject)'))}</b><br>"
                        f"From: {esc(str(msg['from'] or msg['x-envelope-from'] or ''))}<br>"
                        f"To: {esc(str(msg['to'] or msg['x-envelope-to'] or ''))}<br>"
                        f"Date: {esc(str(msg['date'] or ''))}"
                        + (f"<br>Attachments: {esc(', '.join(files))}" if files else "")
                        + f"<br><a href=\"/raw?id={mail_id}\">View source</a></div>")
                content = ""
                if htm:
                    content += f'<iframe sandbox srcdoc="{esc(htm, quote=True)}"></iframe>'
                if plain:
                    content += f"<h4>Plain text</h4><pre>{esc(plain)}</pre>"
                if not content:
                    content = '<div class="empty">This message has no readable body.</div>'
                actions = (f"<form method=post action=\"/delete?id={mail_id}\" style=\"margin-top:12px;display:inline-block\">"
                           "<button>Delete this message</button></form>")
                if release and can_release and can_release():
                    actions += (f" <form method=post action=\"/release?id={mail_id}\" style=\"margin-top:12px;display:inline-block\""
                                " onsubmit=\"return confirm('Send this message to the real recipients through your mail relay?')\">"
                                "<button>Send for real</button></form>")
                return self.reply(200, page("Message", meta + content + actions))
            self.reply(404, "not found", "text/plain")

        def do_POST(self):
            if not self.host_ok():
                return self.reply(403, "forbidden", "text/plain")
            origin = self.headers.get("Origin")
            if origin and not any(h in origin for h in ("localhost", "127.0.0.1", "[::1]")):
                return self.reply(403, "forbidden", "text/plain")
            url = urlparse(self.path)
            mail_id = (parse_qs(url.query).get("id") or [""])[0]
            if url.path == "/release" and release:
                try:
                    release(mail_id)
                    text = "The message was sent through your mail relay."
                except Exception as e:
                    text = f"Could not send: {e}"
                return self.reply(200, page("Send for real", f'<div class="meta">{esc(text)}</div><p><a href="/">Back to the inbox</a></p>'))
            if url.path == "/clear":
                store.clear()
            elif url.path == "/delete":
                store.delete(mail_id)
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Content-Length", "0")
            self.end_headers()

    return Handler


class MailCatcher(Service):
    label = "Mail"
    logfile = "mail.log"
    stop_timeout = 5

    def __init__(self, app):
        super().__init__(app)
        self.web_port = None
        self.pop3_port = None
        self.smtp = None
        self.pop3 = None
        self.httpd = None
        self.store = None

    def pid(self):
        return "app" if self.state == "running" else None

    def errorlog(self):
        return LOGS / "mail.log"

    def prepare(self):
        pass

    def port_text(self):
        if not self.port or self.state == "stopped":
            return ""
        return f"{self.port}/{self.pop3_port}" if self.pop3_port else str(self.port)

    def relay_configured(self):
        return bool((self.app.cfg.get("mail_relay") or {}).get("host"))

    def release(self, mail_id):
        parts = (self.store or MailStore(MAIL_DIR)).parts(mail_id)
        if not parts:
            raise RuntimeError("Message not found")
        relay_message(self.app.cfg, *parts)
        self.log(f"sent {mail_id} for real through the relay")

    def auto_forward(self, name):
        try:
            self.release(name)
        except Exception as e:
            self.log(f"relay failed for {name}: {e}")

    def on_mail(self, name, sender, recipients):
        line = f"{time.strftime('%H:%M:%S')} mail from {sender or '?'} to {', '.join(recipients)} ({name})"
        try:
            with open(LOGS / "mail.log", "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
        self.log(f"received mail from {sender or '?'} to {', '.join(recipients)}")
        relay = self.app.cfg.get("mail_relay") or {}
        if relay.get("host") and relay.get("auto"):
            threading.Thread(target=self.auto_forward, args=(name,), daemon=True).start()

    def start(self):
        with self.lock:
            if self.state in ("running", "starting", "stopping"):
                return
            self.state = "starting"
            self.wanted = True
        try:
            cfg = self.app.cfg
            self.port = self.choose_port(int(cfg["smtp_port"]), [1026, 2525, 2526])
            self.web_port = self.choose_port(int(cfg["mail_web_port"]), [8026, 8125, 8126])
            self.pop3_port = self.choose_port(int(cfg["pop3_port"]), [1111, 1112, 2110])
            self.store = MailStore(MAIL_DIR)
            self.smtp = SmtpServer(self.store, self.port, self.on_mail)
            self.smtp.start()
            self.pop3 = Pop3Server(self.store, self.pop3_port)
            self.pop3.start()
            handler = make_mail_handler(self.store, self.release, self.relay_configured)
            self.httpd = ThreadingHTTPServer(("127.0.0.1", self.web_port), handler)
            threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
            self.state = "running"
            self.log(f"running: SMTP {self.port}, POP3 {self.pop3_port}, inbox http://localhost:{self.web_port}/")
        except Exception as e:
            self.log(f"FAILED: {e}")
            self.shutdown_servers()
            self.state = "crashed"
            self.wanted = False

    def shutdown_servers(self):
        if self.httpd:
            try:
                self.httpd.shutdown()
                self.httpd.server_close()
            except Exception:
                pass
            self.httpd = None
        for name in ("pop3", "smtp"):
            server = getattr(self, name)
            if server:
                server.stop()
                setattr(self, name, None)

    def stop(self):
        self.wanted = False
        with self.lock:
            self.state = "stopping"
            self.shutdown_servers()
            self.state = "stopped"
            self.log("stopped")


# ---------------------------------------------------------------- tomcat

TOMCAT_ADD_OPENS = [
    "--add-opens=java.base/java.lang=ALL-UNNAMED", "--add-opens=java.base/java.io=ALL-UNNAMED",
    "--add-opens=java.base/java.util=ALL-UNNAMED", "--add-opens=java.base/java.util.concurrent=ALL-UNNAMED",
    "--add-opens=java.rmi/sun.rmi.transport=ALL-UNNAMED",
]


class Tomcat(Service):
    label = "Tomcat"
    logfile = "tomcat_console.log"
    stop_timeout = 25

    def __init__(self, app):
        super().__init__(app)
        self.shutdown_port = None

    def home(self):
        if not tomcat_installed():
            raise RuntimeError("Tomcat is not installed. Turn on 'Tomcat' in Settings > Modules to download it.")
        return TOMCAT_HOME

    def java(self):
        java = find_java()
        if not java:
            raise RuntimeError("Java was not found. Turn on 'Tomcat' in Settings > Modules to download a Java runtime, or install one.")
        return java

    def errorlog(self):
        return None

    def prepare(self):
        home = self.home()
        self.java()
        cfg = self.app.cfg
        base = TOMCAT_BASE
        for d in ("conf", "logs", "temp", "work", "webapps"):
            (base / d).mkdir(parents=True, exist_ok=True)
        if not (base / "conf" / "server.xml").exists():
            shutil.copytree(home / "conf", base / "conf", dirs_exist_ok=True)
        if not any((base / "webapps").iterdir()):
            for app_dir in ("ROOT", "examples"):
                src = home / "webapps" / app_dir
                if src.exists():
                    shutil.copytree(src, base / "webapps" / app_dir, dirs_exist_ok=True)
        self.port = self.choose_port(int(cfg["tomcat_port"]), [8086, 8087, 8180, 8888])
        self.shutdown_port = self.choose_port(int(cfg["tomcat_shutdown_port"]), [8006, 8007, 8105])
        xml = base / "conf" / "server.xml"
        text = xml.read_text(encoding="utf-8")
        text = re.sub(r'(<Server\s+port=")-?\d+(")', rf"\g<1>{self.shutdown_port}\g<2>", text, count=1)
        text = re.sub(r'(<Connector\s+port=")\d+("\s+protocol="HTTP/1\.1")', rf"\g<1>{self.port}\g<2>", text, count=1)
        text = re.sub(r'(<Connector\s+port="\d+"\s+protocol="HTTP/1\.1")\s+address="[^"]*"', r"\1", text, count=1)
        if not cfg["allow_lan"]:
            text = re.sub(r'(<Connector\s+port="\d+"\s+protocol="HTTP/1\.1")', r'\1 address="127.0.0.1"', text, count=1)
        xml.write_text(text, encoding="utf-8")

    def base_command(self):
        java, home, base = self.java(), self.home(), TOMCAT_BASE
        cp = os.pathsep.join(str(home / "bin" / j) for j in ("bootstrap.jar", "tomcat-juli.jar") if (home / "bin" / j).exists())
        logging_conf = base / "conf" / "logging.properties"
        opts = ["-Xmx512m", f"-Dcatalina.home={home}", f"-Dcatalina.base={base}", f"-Djava.io.tmpdir={base / 'temp'}",
                "-Djava.util.logging.manager=org.apache.juli.ClassLoaderLogManager"]
        if logging_conf.exists():
            opts.append(f"-Djava.util.logging.config.file={logging_conf}")
        return [java] + opts + TOMCAT_ADD_OPENS + ["-classpath", cp, "org.apache.catalina.startup.Bootstrap"]

    def command(self):
        env = os.environ.copy()
        java = self.java()
        if java.parent.name == "bin":
            env["JAVA_HOME"] = str(java.parent.parent)
        return self.base_command() + ["start"], TOMCAT_BASE, env

    def graceful(self):
        run(self.base_command() + ["stop"], timeout=30, cwd=str(TOMCAT_BASE))

    def wait_ready(self, timeout=90):
        end = time.time() + timeout
        while time.time() < end:
            if not self.alive():
                return False
            try:
                local_get(f"http://127.0.0.1:{self.port}/", timeout=2)
                return True
            except urllib.error.HTTPError:
                return True
            except Exception:
                time.sleep(1)
        return False


# ---------------------------------------------------------------- ftp server

FTP_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


class FtpServer:
    """Small, dependency-free FTP/FTPS server. Each account is confined to its own folder."""

    def __init__(self, accounts, host, port, on_event, passive_range=None, tls=None, require_tls=False):
        self.accounts = [dict(a) for a in accounts]
        self.host = host
        self.port = port
        self.on_event = on_event
        self.passive_range = passive_range
        self.tls = tls
        self.require_tls = require_tls
        self.sock = None
        self.running = False
        self.sessions = set()
        self.lock = threading.Lock()

    def find_account(self, user, password):
        for a in self.accounts:
            if a["user"] == user and hmac.compare_digest(password.encode("utf-8"), str(a["password"]).encode("utf-8")):
                return a
        return None

    def start(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if not IS_WIN:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((self.host, self.port))
        s.listen(20)
        self.sock = s
        self.running = True
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while self.running:
            try:
                conn, addr = self.sock.accept()
            except OSError:
                break
            if not self.running:
                conn.close()
                break
            session = FtpSession(self, conn, addr)
            with self.lock:
                self.sessions.add(session)
            session.start()

    def stop(self):
        self.running = False
        if self.sock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self.sock.close()
            except OSError:
                pass
            try:
                socket.create_connection(("127.0.0.1", self.port), 0.5).close()
            except OSError:
                pass
        with self.lock:
            sessions = list(self.sessions)
        for s in sessions:
            s.close()


class FtpSession(threading.Thread):
    def __init__(self, server, conn, addr):
        super().__init__(daemon=True)
        self.server = server
        self.conn = conn
        self.addr = addr
        self.reader = None
        self.cwd = "/"
        self.user = None
        self.account = None
        self.root = None
        self.authed = False
        self.tls_on = False
        self.prot_p = False
        self.pasv = None
        self.active = None
        self.rnfr = None
        self.rest = 0
        self.fails = 0

    # ---- plumbing
    def send(self, text):
        self.conn.sendall((text + "\r\n").encode("utf-8", "replace"))

    def close(self):
        for s in (self.pasv, self.conn):
            if s:
                try:
                    s.close()
                except OSError:
                    pass
        self.pasv = None

    def event(self, text):
        try:
            self.server.on_event(f"{self.addr[0]} {text}")
        except Exception:
            pass

    def run(self):
        try:
            self.conn.settimeout(300)
            self.send("220 ReClaude FTP ready")
            self.reader = self.conn.makefile("rb")
            while True:
                line = self.reader.readline(4096)
                if not line:
                    break
                text = line.decode("utf-8", "replace").rstrip("\r\n")
                if not text:
                    continue
                cmd, _, arg = text.partition(" ")
                if not self.dispatch(cmd.upper(), arg.strip()):
                    break
        except (OSError, ValueError):
            pass
        finally:
            self.close()
            with self.server.lock:
                self.server.sessions.discard(self)

    # ---- paths (everything is confined to the account's folder, symlinks included)
    def inside(self, path):
        root = os.path.normcase(self.root)
        try:
            return os.path.commonpath([root, os.path.normcase(path)]) == root
        except ValueError:
            return False

    def virt(self, arg):
        p = arg if arg.startswith("/") else posixpath.join(self.cwd, arg)
        p = re.sub(r"^/+", "/", posixpath.normpath(p))
        return p if p.startswith("/") else "/" + p

    def real(self, virtual):
        path = os.path.realpath(os.path.join(self.root, virtual.lstrip("/")))
        return path if self.inside(path) else None

    def writable(self):
        if self.account and self.account.get("readonly"):
            self.send("550 This account is read-only")
            return False
        return True

    # ---- data connections
    def open_pasv(self):
        if self.pasv:
            try:
                self.pasv.close()
            except OSError:
                pass
        self.active = None
        host = self.conn.getsockname()[0]
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        bound = False
        rng = self.server.passive_range
        if rng:
            for port in range(rng[0], rng[1] + 1):
                try:
                    s.bind((host, port))
                    bound = True
                    break
                except OSError:
                    continue
        if not bound:
            s.bind((host, 0))
        s.listen(1)
        s.settimeout(30)
        self.pasv = s
        return host, s.getsockname()[1]

    def begin_data(self):
        if not (self.pasv or self.active):
            self.send("425 Use PASV or PORT first")
            return None
        self.send("150 Opening data connection")
        try:
            if self.pasv:
                try:
                    c, _ = self.pasv.accept()
                finally:
                    self.pasv.close()
                    self.pasv = None
            else:
                target, self.active = self.active, None
                c = socket.create_connection(target, 15)
            c.settimeout(60)
            if self.prot_p and self.server.tls:
                c = self.server.tls.wrap_socket(c, server_side=True)
            return c
        except (OSError, ssl.SSLError):
            self.send("425 Cannot open data connection")
            return None

    @staticmethod
    def close_data(c):
        """Close a data connection, sending a proper TLS close_notify first when it is encrypted."""
        if isinstance(c, ssl.SSLSocket):
            try:
                c.settimeout(5)
                c = c.unwrap()
            except (OSError, ssl.SSLError):
                pass
        try:
            c.close()
        except OSError:
            pass

    # ---- listings
    @staticmethod
    def list_line(path, name):
        st = os.stat(path)
        t = time.localtime(st.st_mtime)
        kind = "d" if os.path.isdir(path) else "-"
        perms = "rwxr-xr-x" if kind == "d" else "rw-r--r--"
        return f"{kind}{perms} 1 ftp ftp {st.st_size:>12} {FTP_MONTHS[t.tm_mon - 1]} {t.tm_mday:>2} {t.tm_hour:02d}:{t.tm_min:02d} {name}"

    @staticmethod
    def mlsx_line(path, name):
        st = os.stat(path)
        kind = "dir" if os.path.isdir(path) else "file"
        mod = time.strftime("%Y%m%d%H%M%S", time.gmtime(st.st_mtime))
        return f"type={kind};size={st.st_size};modify={mod}; {name}"

    def entries(self, target, fmt):
        if os.path.isfile(target):
            return [fmt(target, os.path.basename(target))]
        lines = []
        for name in sorted(os.listdir(target), key=str.lower):
            full = os.path.join(target, name)
            if not self.inside(os.path.realpath(full)):
                continue
            try:
                lines.append(fmt(full, name))
            except OSError:
                continue
        return lines

    def do_list(self, arg, kind):
        if arg.startswith("-"):
            parts = arg.split(" ", 1)
            arg = parts[1] if len(parts) > 1 else ""
        target = self.real(self.virt(arg) if arg else self.cwd)
        if not target or not os.path.exists(target):
            self.send("550 No such file or directory")
            return
        if kind == "NLST":
            lines = [os.path.basename(target)] if os.path.isfile(target) else sorted(os.listdir(target), key=str.lower)
        elif kind == "MLSD":
            if not os.path.isdir(target):
                self.send("501 Not a directory")
                return
            lines = self.entries(target, self.mlsx_line)
        else:
            lines = self.entries(target, self.list_line)
        c = self.begin_data()
        if not c:
            return
        try:
            c.sendall(("\r\n".join(lines) + ("\r\n" if lines else "")).encode("utf-8", "replace"))
            self.send("226 Directory send OK")
        except OSError:
            self.send("426 Transfer aborted")
        finally:
            self.close_data(c)

    # ---- commands
    def dispatch(self, cmd, arg):
        if cmd == "QUIT":
            self.send("221 Goodbye")
            return False
        if cmd == "AUTH":
            if not self.server.tls or arg.upper() not in ("TLS", "TLS-C", "SSL"):
                self.send("504 TLS is not available")
                return True
            self.send("234 Proceed with TLS negotiation")
            self.conn = self.server.tls.wrap_socket(self.conn, server_side=True)
            self.conn.settimeout(300)
            self.reader = self.conn.makefile("rb")
            self.tls_on = True
            return True
        if cmd == "PBSZ":
            self.send("200 PBSZ=0")
            return True
        if cmd == "PROT":
            if not self.tls_on:
                self.send("503 Use AUTH TLS first")
            elif arg.upper() in ("P", "C"):
                self.prot_p = arg.upper() == "P"
                self.send("200 Protection level set")
            else:
                self.send("536 Only C and P are supported")
            return True
        if cmd == "USER":
            if self.server.require_tls and not self.tls_on:
                self.send("530 This server requires FTP over TLS (use explicit FTPS)")
                return True
            self.user = arg
            self.authed = False
            self.send("331 Password required")
            return True
        if cmd == "PASS":
            account = self.server.find_account(self.user or "", arg)
            if account:
                root = os.path.realpath(str(account["root"]))
                os.makedirs(root, exist_ok=True)
                self.account, self.root, self.cwd, self.authed = account, root, "/", True
                self.send("230 Logged in")
                self.event(f"login ok ({self.user})")
                return True
            self.fails += 1
            self.event(f"login FAILED ({self.user})")
            time.sleep(1)
            if self.fails >= 3:
                self.send("421 Too many failed logins")
                return False
            self.send("530 Login incorrect")
            return True
        if cmd in ("NOOP", "OPTS", "SYST", "FEAT"):
            if cmd in ("NOOP", "OPTS"):
                self.send("200 OK")
            elif cmd == "SYST":
                self.send("215 UNIX Type: L8")
            else:
                tls = " AUTH TLS\r\n PBSZ\r\n PROT\r\n" if self.server.tls else ""
                self.send("211-Features:\r\n UTF8\r\n SIZE\r\n MDTM\r\n REST STREAM\r\n EPSV\r\n" + tls + " MLST type*;size*;modify*;\r\n211 End")
            return True
        if not self.authed:
            self.send("530 Please log in with USER and PASS")
            return True
        handler = getattr(self, "cmd_" + cmd.lower(), None)
        if handler is None:
            self.send("502 Command not implemented")
            return True
        try:
            handler(arg)
        except (OSError, ValueError):
            self.send("550 Operation failed")
        return True

    def cmd_pwd(self, arg):
        self.send('257 "%s" is the current directory' % self.cwd.replace('"', '""'))

    def cmd_cwd(self, arg):
        v = self.virt(arg)
        p = self.real(v)
        if p and os.path.isdir(p):
            self.cwd = v
            self.send("250 Directory changed")
        else:
            self.send("550 No such directory")

    def cmd_cdup(self, arg):
        self.cmd_cwd("..")

    def cmd_type(self, arg):
        self.send("200 Type set")

    cmd_mode = cmd_stru = cmd_type

    def cmd_pasv(self, arg):
        host, port = self.open_pasv()
        self.send("227 Entering Passive Mode (%s,%d,%d)" % (host.replace(".", ","), port >> 8, port & 255))

    def cmd_epsv(self, arg):
        _host, port = self.open_pasv()
        self.send("229 Entering Extended Passive Mode (|||%d|)" % port)

    def cmd_port(self, arg):
        nums = [int(x) for x in arg.split(",")]
        if len(nums) != 6:
            raise ValueError
        ip = ".".join(str(n) for n in nums[:4])
        if ip != self.addr[0]:
            self.send("504 Only the connecting address is allowed")
            return
        self.pasv = None
        self.active = (ip, nums[4] * 256 + nums[5])
        self.send("200 PORT command successful")

    def cmd_eprt(self, arg):
        _, proto, ip, port, _ = arg.split("|")
        if proto != "1" or ip != self.addr[0]:
            self.send("504 Only the connecting address is allowed")
            return
        self.pasv = None
        self.active = (ip, int(port))
        self.send("200 EPRT command successful")

    def cmd_list(self, arg):
        self.do_list(arg, "LIST")

    def cmd_nlst(self, arg):
        self.do_list(arg, "NLST")

    def cmd_mlsd(self, arg):
        self.do_list(arg, "MLSD")

    def cmd_mlst(self, arg):
        target = self.real(self.virt(arg) if arg else self.cwd)
        if not target or not os.path.exists(target):
            self.send("550 No such file or directory")
            return
        self.send("250-Listing\r\n " + self.mlsx_line(target, os.path.basename(target) or "/") + "\r\n250 End")

    def cmd_size(self, arg):
        p = self.real(self.virt(arg))
        if p and os.path.isfile(p):
            self.send("213 %d" % os.path.getsize(p))
        else:
            self.send("550 No such file")

    def cmd_mdtm(self, arg):
        p = self.real(self.virt(arg))
        if p and os.path.exists(p):
            self.send("213 " + time.strftime("%Y%m%d%H%M%S", time.gmtime(os.path.getmtime(p))))
        else:
            self.send("550 No such file")

    def cmd_rest(self, arg):
        self.rest = max(0, int(arg))
        self.send("350 Restarting at %d" % self.rest)

    def cmd_retr(self, arg):
        p = self.real(self.virt(arg))
        if not p or not os.path.isfile(p):
            self.send("550 No such file")
            return
        c = self.begin_data()
        if not c:
            return
        offset, self.rest = self.rest, 0
        try:
            with open(p, "rb") as f:
                f.seek(offset)
                while True:
                    chunk = f.read(65536)
                    if not chunk:
                        break
                    c.sendall(chunk)
            self.send("226 Transfer complete")
        except OSError:
            self.send("426 Transfer aborted")
        finally:
            self.close_data(c)

    def store(self, arg, append):
        if not self.writable():
            return
        v = self.virt(arg)
        p = self.real(v)
        if not p or os.path.isdir(p) or not os.path.isdir(os.path.dirname(p)):
            self.send("550 Cannot write there")
            return
        c = self.begin_data()
        if not c:
            return
        offset, self.rest = self.rest, 0
        mode = "ab" if append else ("r+b" if offset and os.path.exists(p) else "wb")
        try:
            with open(p, mode) as f:
                if mode == "r+b":
                    f.seek(offset)
                while True:
                    try:
                        chunk = c.recv(65536)
                    except ssl.SSLEOFError:
                        break
                    if not chunk:
                        break
                    f.write(chunk)
            self.send("226 Transfer complete")
            self.event(f"uploaded {v}")
        except OSError:
            self.send("426 Transfer aborted")
        finally:
            self.close_data(c)

    def cmd_stor(self, arg):
        self.store(arg, False)

    def cmd_appe(self, arg):
        self.store(arg, True)

    def cmd_dele(self, arg):
        if not self.writable():
            return
        v = self.virt(arg)
        p = self.real(v)
        if p and os.path.isfile(p):
            os.remove(p)
            self.event(f"deleted {v}")
            self.send("250 Deleted")
        else:
            self.send("550 No such file")

    def cmd_mkd(self, arg):
        if not self.writable():
            return
        v = self.virt(arg)
        p = self.real(v)
        if p and not os.path.exists(p):
            os.mkdir(p)
            self.event(f"created folder {v}")
            self.send('257 "%s" created' % v.replace('"', '""'))
        else:
            self.send("550 Cannot create folder")

    def cmd_rmd(self, arg):
        if not self.writable():
            return
        v = self.virt(arg)
        p = self.real(v)
        if p and p != self.root and os.path.isdir(p):
            os.rmdir(p)
            self.event(f"removed folder {v}")
            self.send("250 Removed")
        else:
            self.send("550 Cannot remove folder (it must be empty)")

    def cmd_rnfr(self, arg):
        if not self.writable():
            return
        p = self.real(self.virt(arg))
        if p and p != self.root and os.path.exists(p):
            self.rnfr = p
            self.send("350 Ready for RNTO")
        else:
            self.send("550 No such file")

    def cmd_rnto(self, arg):
        if not self.writable():
            return
        src, self.rnfr = self.rnfr, None
        dst = self.real(self.virt(arg))
        if src and dst and not os.path.exists(dst):
            os.rename(src, dst)
            self.event(f"renamed to {self.virt(arg)}")
            self.send("250 Renamed")
        else:
            self.send("550 Rename failed")

    def cmd_abor(self, arg):
        self.send("226 Nothing to abort")


def ftp_accounts(cfg):
    accounts = [{"user": cfg["ftp_user"], "password": cfg["ftp_password"], "root": str(WWW), "readonly": False}]
    seen = {cfg["ftp_user"]}
    for a in cfg.get("ftp_users", []):
        user, password, folder = str(a.get("user", "")).strip(), str(a.get("password", "")), str(a.get("folder", "")).strip()
        if user and password and folder and user not in seen:
            seen.add(user)
            accounts.append({"user": user, "password": password, "root": folder, "readonly": bool(a.get("readonly"))})
    return accounts


class FtpService(Service):
    label = "FTP"
    logfile = "ftp.log"
    stop_timeout = 5

    def __init__(self, app):
        super().__init__(app)
        self.server = None
        self.tls_active = False

    def pid(self):
        return "app" if self.state == "running" else None

    def errorlog(self):
        return LOGS / "ftp.log"

    def prepare(self):
        pass

    def on_event(self, text):
        try:
            with open(LOGS / "ftp.log", "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%H:%M:%S')} {text}\n")
        except OSError:
            pass
        self.log(text)

    def make_tls(self):
        exe = find_exe(BIN / "apache", ["httpd.exe", "httpd"])
        pair = ensure_cert(exe.parent.parent if exe else BIN / "apache", self.log)
        if not pair:
            return None
        try:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(str(pair[0]), str(pair[1]))
            return ctx
        except Exception as e:
            self.log(f"FTPS disabled: {e}")
            return None

    def start(self):
        with self.lock:
            if self.state in ("running", "starting", "stopping"):
                return
            self.state = "starting"
            self.wanted = True
        try:
            cfg = self.app.cfg
            self.port = self.choose_port(int(cfg["ftp_port"]), [2121, 2122, 2221])
            host = "0.0.0.0" if cfg["allow_lan"] else "127.0.0.1"
            tls = self.make_tls() if cfg.get("ftp_tls") else None
            self.tls_active = tls is not None
            accounts = ftp_accounts(cfg)
            self.server = FtpServer(accounts, host, self.port, self.on_event,
                                    passive_range=(50000, 50100) if cfg["allow_lan"] else None,
                                    tls=tls, require_tls=bool(tls and cfg.get("ftp_require_tls")))
            self.server.start()
            self.state = "running"
            self.log(f"running on port {self.port}, {len(accounts)} account(s), {'FTPS available' if tls else 'plain FTP'}")
        except Exception as e:
            self.log(f"FAILED: {e}")
            self.shutdown_server()
            self.state = "crashed"
            self.wanted = False

    def shutdown_server(self):
        if self.server:
            try:
                self.server.stop()
            except Exception:
                pass
            self.server = None

    def stop(self):
        self.wanted = False
        with self.lock:
            self.state = "stopping"
            self.shutdown_server()
            self.state = "stopped"
            self.log("stopped")


# ---------------------------------------------------------------- access statistics

STATS_LINE = re.compile(r'^(\S+) \S+ \S+ \[([^\]]+)\] "(?:(\S+) (\S+)[^"]*|[^"]*)" (\d{3}) (\S+)')


def human_bytes(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def build_stats_html(log_path, limit=10):
    """A small Webalizer-style report built from Apache's access log."""
    esc = htmllib.escape
    total = nbytes = 0
    ips, pages, missing, days = {}, {}, {}, {}
    hours = [0] * 24
    classes = {}
    try:
        with open(log_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                m = STATS_LINE.match(line)
                if not m:
                    continue
                ip, stamp, _method, url, status, size = m.groups()
                total += 1
                ips[ip] = ips.get(ip, 0) + 1
                nbytes += int(size) if size.isdigit() else 0
                path = (url or "-").split("?", 1)[0]
                pages[path] = pages.get(path, 0) + 1
                if status == "404":
                    missing[path] = missing.get(path, 0) + 1
                classes[status[0] + "xx"] = classes.get(status[0] + "xx", 0) + 1
                days[stamp[:11]] = days.get(stamp[:11], 0) + 1
                if stamp[12:14].isdigit():
                    hours[int(stamp[12:14]) % 24] += 1
    except OSError:
        pass

    def table(title, counts, n=limit):
        rows = sorted(counts.items(), key=lambda kv: -kv[1])[:n]
        top = rows[0][1] if rows else 1
        body = "".join(f"<tr><td>{esc(str(k))}</td><td class=n>{v}</td><td><i style='width:{int(100 * v / top)}%'></i></td></tr>" for k, v in rows)
        return f"<section><h2>{esc(title)}</h2><table>{body or '<tr><td>No data</td></tr>'}</table></section>"

    peak = max(hours) or 1
    hour_bars = "".join(f"<div title='{h}:00 - {c} requests'><i style='height:{int(100 * c / peak)}%'></i><span>{h}</span></div>" for h, c in enumerate(hours))
    ordered_days = dict(sorted(days.items(), key=lambda kv: time.strptime(kv[0], "%d/%b/%Y") if re.match(r"\d\d/\w{3}/\d{4}$", kv[0]) else time.gmtime(0)))
    css = ("body{font-family:system-ui,sans-serif;background:#f5f6f8;color:#1c2128;margin:0}header{background:#10151c;color:#fff;padding:18px 26px}"
           "main{max-width:960px;margin:20px auto;padding:0 16px;display:grid;gap:16px}section{background:#fff;border-radius:10px;padding:16px 18px}"
           "h2{margin:0 0 8px;font-size:13px;text-transform:uppercase;color:#6e7781}table{width:100%;border-collapse:collapse}td{padding:4px 6px;font-size:13px}"
           "td.n{text-align:right;width:70px}td i{display:block;height:8px;background:#2e9e4f;border-radius:4px}.cards{display:flex;gap:12px;flex-wrap:wrap}"
           ".card{flex:1;min-width:140px}.card b{display:block;font-size:22px}.hours{display:flex;align-items:flex-end;gap:3px;height:120px}"
           ".hours div{flex:1;height:100%;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;font-size:10px}"
           ".hours i{display:block;width:100%;background:#2e9e4f;border-radius:3px 3px 0 0}")
    cards = "".join(f"<div class=card><b>{esc(v)}</b>{esc(k)}</div>" for k, v in (
        ("Requests", str(total)), ("Unique visitors", str(len(ips))), ("Traffic", human_bytes(nbytes)), ("Pages", str(len(pages)))))
    return (f"<!doctype html><meta charset=utf-8><title>ReClaude access statistics</title><style>{css}</style>"
            f"<header><h1 style='margin:0'>Access statistics</h1><small>{esc(str(log_path))} &middot; {esc(time.strftime('%Y-%m-%d %H:%M'))}</small></header><main>"
            f"<section><div class=cards>{cards}</div></section>"
            f"<section><h2>Requests by hour</h2><div class=hours>{hour_bars}</div></section>"
            + table("Top pages", pages) + table("Status codes", classes) + table("Top visitors (IP)", ips)
            + table("Missing pages (404)", missing) + table("Requests per day", ordered_days, 31) + "</main>")


def write_stats():
    TMP.mkdir(parents=True, exist_ok=True)
    out = TMP / "stats.html"
    out.write_text(build_stats_html(LOGS / "apache_access.log"), encoding="utf-8")
    return out


# ---------------------------------------------------------------- installer

def browser_headers(url):
    h = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept": "*/*",
    }
    if "apachelounge.com" in url:
        h["Referer"] = "https://www.apachelounge.com/download/"
    return h


def fetch_text(url, timeout=25):
    req = urllib.request.Request(url, headers=browser_headers(url))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def resolve_url(app, key, log):
    """Prefer the newest build; a URL the user edited in reclaude.json always wins."""
    configured = app.cfg["downloads"].get(key)
    if configured != DEFAULT_CFG["downloads"].get(key):
        return configured
    series = str(app.cfg["php_series"])
    try:
        if key == "apache":
            page = fetch_text("https://www.apachelounge.com/download/")
            links = re.findall(r"/download/VS\d+/binaries/httpd-[\d.]+-\d+-win64-VS\d+\.zip", page)
            links.sort(key=lambda p: -int(re.search(r"VS(\d+)", p).group(1)))
            if links:
                return "https://www.apachelounge.com" + links[0]
        elif key == "php":
            page = fetch_text("https://windows.php.net/downloads/releases/")
            found = re.findall(rf"php-({re.escape(series)}\.\d+)-Win32-(vs\d+)-x64\.zip", page)
            if found:
                best = max(found, key=lambda m: int(m[0].split(".")[-1]))
                return f"https://windows.php.net/downloads/releases/php-{best[0]}-Win32-{best[1]}-x64.zip"
        elif key == "phpmyadmin":
            data = json.loads(fetch_text("https://www.phpmyadmin.net/home_page/version.json"))
            versions = [r.get("version", "") for r in data.get("releases", [])] + [data.get("version", "")]
            versions = [v for v in versions if re.fullmatch(r"5\.2\.\d+", v or "")]
            if versions:
                best = max(versions, key=lambda v: int(v.split(".")[-1]))
                return f"https://files.phpmyadmin.net/phpMyAdmin/{best}/phpMyAdmin-{best}-all-languages.zip"
        elif key == "tomcat":
            page = fetch_text("https://dlcdn.apache.org/tomcat/tomcat-10/")
            versions = re.findall(r'href="v(10\.1\.\d+)/"', page)
            if versions:
                best = max(versions, key=lambda v: int(v.split(".")[-1]))
                return f"https://dlcdn.apache.org/tomcat/tomcat-10/v{best}/bin/apache-tomcat-{best}-windows-x64.zip"
        elif key == "perl":
            releases = json.loads(fetch_text("https://strawberryperl.com/releases.json"))
            best = None
            for rel in releases if isinstance(releases, list) else []:
                label = (rel.get("archname", "") + " " + rel.get("name", "")).lower()
                url = ((rel.get("edition") or {}).get("portable") or {}).get("url")
                if url and ("x64" in label or "64bit" in label) and url.lower().endswith(".zip"):
                    if best is None or vtuple(rel.get("version", "")) > vtuple(best[0]):
                        best = (rel.get("version", ""), url)
            if best:
                return best[1]
    except Exception as e:
        log(f"[setup] could not look up the latest {key} ({e}), using the built-in link")
    if key == "php":
        name = PHP_FALLBACK.get(series)
        if name:
            return PHP_ARCHIVE + name
    return configured


def zip_name_for(url, key):
    name = Path(urlparse(url).path).name
    return name if name.lower().endswith(".zip") else f"{key}-download.zip"


def component_updates(app, log):
    """Compare the installed build of each component with the newest one available."""
    versions = load_versions()
    keys = [("apache", "Apache"), ("php", "PHP"), ("phpmyadmin", "phpMyAdmin")]
    if tomcat_installed():
        keys.append(("tomcat", "Tomcat"))
    if perl_exe():
        keys.append(("perl", "Perl"))
    updates = []
    for key, title in keys:
        latest = zip_name_for(resolve_url(app, key, log), key)
        current = versions.get(key)
        if current != latest:
            updates.append({"key": key, "title": title, "installed": current or "unknown version", "latest": latest})
    return updates


def app_update(app, log):
    repo = str(app.cfg.get("update_repo") or "").strip()
    if not repo:
        return None
    try:
        data = json.loads(fetch_text(f"https://api.github.com/repos/{repo}/releases/latest"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    tag = str(data.get("tag_name", ""))
    if vtuple(tag) > vtuple(VERSION):
        return {"tag": tag, "url": data.get("html_url") or f"https://github.com/{repo}/releases"}
    return None


def download(url, dest, on_pct):
    req = urllib.request.Request(url, headers=browser_headers(url))
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if total:
                on_pct(done * 100 // total)


def install_zip(zip_path, dest, hint=None):
    tmp = Path(str(dest) + "_tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(tmp)
    items = list(tmp.iterdir())
    root = tmp
    if hint and (tmp / hint).is_dir():
        root = tmp / hint
    elif len(items) == 1 and items[0].is_dir():
        root = items[0]
    shutil.rmtree(dest, ignore_errors=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(root), str(dest))
    shutil.rmtree(tmp, ignore_errors=True)


def setup(app, progress=None, log=None, force=()):
    log = log or app.log
    progress = progress or (lambda *a: None)
    ensure_dirs()
    cfg = app.cfg
    series = str(cfg["php_series"])
    php_patterns = [f"php-{series}.*.zip"] + ([] if "php" in force else ["php-*.zip"])
    plan = [
        ("apache", "Apache", BIN / "apache", "Apache24", ["httpd*.zip"], lambda: bool(find_exe(BIN / "apache", ["httpd.exe", "httpd"]))),
        ("php", "PHP", BIN / "php", None, php_patterns, lambda: bool(next((BIN / "php").glob("php*apache2_4.dll"), None)) if (BIN / "php").exists() else False),
        ("mariadb", "MariaDB", BIN / "mariadb", None, ["mariadb-*.zip"], lambda: bool(find_exe(BIN / "mariadb", ["mariadbd.exe", "mysqld.exe", "mariadbd", "mysqld"]))),
        ("phpmyadmin", "phpMyAdmin", PMA, None, ["phpMyAdmin*.zip", "phpmyadmin*.zip"], lambda: (PMA / "index.php").exists()),
    ]
    if cfg.get("enable_perl"):
        plan.append(("perl", "Perl", BIN / "strawberry", None, ["strawberry-perl*.zip"], lambda: bool(perl_exe())))
    if cfg.get("enable_tomcat"):
        plan.append(("tomcat", "Tomcat", TOMCAT_HOME, None, ["apache-tomcat*.zip"], tomcat_installed))
        plan.append(("jre", "Java runtime", JRE_DIR, None, ["jre-*.zip", "OpenJDK*.zip"], lambda: bool(find_java())))
    total = len(plan)
    ok = True
    for i, (key, title, dest, hint, patterns, installed) in enumerate(plan):
        progress(i, total, title, 0)
        if key not in force and installed():
            log(f"[setup] {title}: already installed")
            continue
        if key in force:
            for pat in patterns:
                for old in DL.glob(pat):
                    try:
                        old.unlink()
                    except OSError:
                        pass
        zp = None
        for pat in patterns:
            zp = next(DL.glob(pat), None)
            if zp:
                break
        if zp:
            log(f"[setup] {title}: using local file {zp.name}")
        else:
            url = resolve_url(app, key, log)
            zp = DL / zip_name_for(url, key)
            log(f"[setup] {title}: downloading {url}")
            try:
                download(url, zp, lambda pct, i=i, t=title: progress(i, total, f"Downloading {t}", pct))
                if not zipfile.is_zipfile(zp):
                    raise RuntimeError("the server sent a web page instead of a zip file (download blocked)")
            except Exception as e:
                log(f"[setup] {title}: download failed ({e})")
                log(f"[setup] Download it yourself from {MANUAL_LINKS.get(key, url)} then use 'Import zip files...' below.")
                try:
                    zp.unlink()
                except OSError:
                    pass
                ok = False
                continue
        progress(i, total, f"Extracting {title}", 100)
        log(f"[setup] {title}: extracting...")
        try:
            install_zip(zp, dest, hint)
            if key == "php":
                m = re.search(r"php-(\d+\.\d+)\.", zp.name)
                (dest / "reclaude.series").write_text(m.group(1) if m else series)
            if key != "jre":
                save_version(key, zp.name)
            log(f"[setup] {title}: done")
        except Exception as e:
            log(f"[setup] {title}: extract failed ({e})")
            ok = False
    progress(total, total, "Finished", 100)
    left = components_missing() + optional_missing(cfg)
    if left:
        ok = False
        log("[setup] still missing: " + ", ".join(left))
    else:
        log("[setup] everything is installed")
    return ok


# ---------------------------------------------------------------- app core

class App:
    def __init__(self):
        ensure_dirs()
        self.cfg = load_cfg()
        self.q = queue.Queue()
        self.headless = False
        self.apache = Apache(self)
        self.mariadb = MariaDB(self)
        self.mail = MailCatcher(self)
        self.ftp = FtpService(self)
        self.tomcat = Tomcat(self)
        self.services = [self.apache, self.mariadb, self.mail, self.ftp, self.tomcat]

    def log(self, msg):
        line = f"{time.strftime('%H:%M:%S')}  {msg}"
        try:
            with open(LOGS / "reclaude.log", "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
        if self.headless:
            print(line, flush=True)
        else:
            self.q.put(line)

    def site_url(self, path=""):
        port = self.apache.port or int(self.cfg["apache_port"])
        suffix = "" if port == 80 else f":{port}"
        return f"http://localhost{suffix}/{path}"

    def mail_url(self):
        return f"http://localhost:{self.mail.web_port or int(self.cfg['mail_web_port'])}/"

    def any_running(self, include_services=True):
        return any(s.state in ("running", "starting") and (include_services or not s.via_service) for s in self.services)

    def start_modules(self, names=None):
        order = [self.mail, self.mariadb, self.apache, self.ftp, self.tomcat]
        chosen = [m for m in order if names is None or m.label.lower() in names]

        def work():
            for m in chosen:
                m.start()

        threading.Thread(target=work, daemon=True).start()

    def start_all(self):
        self.start_modules(None)

    def stop_all(self, keep_services=False):
        for s in (self.tomcat, self.ftp, self.apache, self.mariadb, self.mail):
            if keep_services and s.via_service:
                continue
            s.stop()


# ---------------------------------------------------------------- GUI helpers

STATE_COLORS = {"running": "#2e9e4f", "starting": "#d9a21b", "stopping": "#d9a21b", "stopped": "#6e7681", "crashed": "#d1453b"}
LOG_FILES = ["reclaude.log", "apache_error.log", "apache_access.log", "apache_console.log", "php_error.log", "mariadb_error.log", "mariadb_console.log", "mail.log", "ftp.log", "tomcat_console.log"]


def open_in_editor(path):
    path = Path(path)
    if not path.exists():
        messagebox.showinfo(APP, f"{path.name} does not exist yet. Start the service once to generate it.")
        return
    if path.is_dir():
        open_folder(path)
    elif IS_WIN:
        subprocess.Popen(["notepad.exe", str(path)], stdin=subprocess.DEVNULL)
    else:
        webbrowser.open(path.as_uri())


def open_folder(path):
    if IS_WIN:
        os.startfile(str(path))
    else:
        webbrowser.open(Path(path).as_uri())


class LogViewer:
    def __init__(self, root, start_file):
        self.win = tk.Toplevel(root)
        self.win.title(f"{APP} logs")
        self.win.geometry("820x480")
        top = ttk.Frame(self.win)
        top.pack(fill="x", padx=8, pady=6)
        self.choice = tk.StringVar(value=start_file if start_file in LOG_FILES else LOG_FILES[0])
        combo = ttk.Combobox(top, textvariable=self.choice, values=LOG_FILES, state="readonly", width=24)
        combo.pack(side="left")
        combo.bind("<<ComboboxSelected>>", lambda e: self.load())
        self.follow = tk.BooleanVar(value=True)
        ttk.Checkbutton(top, text="Auto-refresh", variable=self.follow).pack(side="left", padx=10)
        ttk.Button(top, text="Clear", command=self.clear).pack(side="right")
        ttk.Button(top, text="Open in Notepad", command=lambda: open_in_editor(LOGS / self.choice.get())).pack(side="right", padx=6)
        self.text = tk.Text(self.win, bg="#0d1117", fg="#c9d1d9", font=("Consolas", 9), wrap="none")
        sb = ttk.Scrollbar(self.win, command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.text.pack(fill="both", expand=True, padx=(8, 0), pady=(0, 8))
        self.load()
        self.tick()

    def load(self):
        lines = tail(LOGS / self.choice.get(), 500)
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("end", "\n".join(lines) if lines else "(empty)")
        self.text.see("end")
        self.text.configure(state="disabled")

    def clear(self):
        try:
            (LOGS / self.choice.get()).write_text("", encoding="utf-8")
        except OSError:
            pass
        self.load()

    def tick(self):
        if not self.win.winfo_exists():
            return
        if self.follow.get():
            self.load()
        self.win.after(1500, self.tick)


def netstat_window(root):
    win = tk.Toplevel(root)
    win.title(f"{APP} netstat")
    win.geometry("560x420")
    cols = ("port", "address", "pid", "process")
    tree = ttk.Treeview(win, columns=cols, show="headings")
    for c, w in zip(cols, (80, 160, 80, 200)):
        tree.heading(c, text=c.capitalize())
        tree.column(c, width=w, anchor="w")
    sb = ttk.Scrollbar(win, command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    bar = ttk.Frame(win)
    bar.pack(side="bottom", fill="x", padx=8, pady=8)
    sb.pack(side="right", fill="y")
    tree.pack(fill="both", expand=True, padx=(8, 0), pady=(8, 0))

    def refresh():
        for item in tree.get_children():
            tree.delete(item)
        for port, addr, pid, name in listening_ports():
            tree.insert("", "end", values=(port, addr, pid, name))

    def end_process():
        sel = tree.selection()
        if not sel:
            return
        port, _addr, pid, name = tree.item(sel[0], "values")
        if messagebox.askyesno(APP, f"End {name} (pid {pid}) listening on port {port}?", parent=win):
            kill_pid(int(pid))
            win.after(800, refresh)

    ttk.Button(bar, text="Refresh", command=refresh).pack(side="left")
    ttk.Button(bar, text="End selected process", command=end_process).pack(side="right")
    refresh()


PORT_KEYS = ("apache_port", "ssl_port", "mysql_port", "smtp_port", "mail_web_port", "ftp_port", "tomcat_port", "tomcat_shutdown_port", "pop3_port")
MODULE_KEYS = ("apache", "mariadb", "mail", "ftp", "tomcat")


def split_list(text, strip_prefix=""):
    items = []
    for part in re.split(r"[,\s]+", text or ""):
        part = part.strip().lower()
        if strip_prefix and part.startswith(strip_prefix):
            part = part[len(strip_prefix):]
        if part and part not in items:
            items.append(part)
    return items


def settings_window(root, app, on_saved=None):
    win = tk.Toplevel(root)
    win.title(f"{APP} settings")
    win.resizable(False, False)
    win.transient(root)
    cfg = app.cfg
    notebook = ttk.Notebook(win)
    notebook.pack(padx=12, pady=12)
    fields, flags = {}, {}

    def tab(title):
        frame = ttk.Frame(notebook, padding=14)
        notebook.add(frame, text=title)
        return frame

    def entry(frame, row, key, label, value=None, secret=False, width=30):
        ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=3)
        var = tk.StringVar(value=str(cfg[key] if value is None else value))
        ttk.Entry(frame, textvariable=var, width=width, show="*" if secret else "").grid(row=row, column=1, pady=3, padx=(10, 0), sticky="w")
        fields[key] = var

    def toggle(frame, row, key, label):
        var = tk.BooleanVar(value=bool(cfg.get(key)))
        ttk.Checkbutton(frame, text=label, variable=var).grid(row=row, column=0, columnspan=2, sticky="w", pady=1)
        flags[key] = var

    ports = tab("Ports")
    for r, (key, label) in enumerate([
        ("apache_port", "Apache HTTP"), ("ssl_port", "Apache HTTPS"), ("mysql_port", "MariaDB"),
        ("smtp_port", "Mail (SMTP)"), ("pop3_port", "Mail (POP3)"), ("mail_web_port", "Mail inbox"), ("ftp_port", "FTP"),
        ("tomcat_port", "Tomcat HTTP"), ("tomcat_shutdown_port", "Tomcat shutdown"),
    ]):
        entry(ports, r, key, label, width=12)

    accounts = tab("Accounts")
    entry(accounts, 0, "ftp_user", "FTP user (full access to www)")
    entry(accounts, 1, "ftp_password", "FTP password", secret=True)
    ttk.Button(accounts, text="More FTP users...", command=lambda: ftp_users_window(win, app)).grid(row=2, column=0, columnspan=2, sticky="w", pady=4)
    toggle(accounts, 3, "ftp_tls", "Offer encrypted FTP (FTPS) as well as plain FTP")
    toggle(accounts, 4, "ftp_require_tls", "Refuse plain FTP logins (FTPS only)")
    entry(accounts, 5, "mysql_root_password", "MariaDB root password", secret=True)
    ttk.Label(accounts, foreground="#6e7681", wraplength=380, justify="left",
              text="The MariaDB root password field must match the real password. To change the real one, open Shell "
                   "and run: mariadb-admin -uroot password NEW").grid(row=6, column=0, columnspan=2, sticky="w", pady=(10, 0))

    mail_tab = tab("Mail relay")
    relay_cfg = cfg.get("mail_relay") or {}
    ttk.Label(mail_tab, foreground="#6e7681", wraplength=400, justify="left",
              text="By default mail is only caught, never delivered. To actually send selected messages (the Send for real button in the "
                   "inbox, or everything automatically) enter your own SMTP account here.").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
    entry(mail_tab, 1, "relay_host", "SMTP server", value=relay_cfg.get("host", ""))
    entry(mail_tab, 2, "relay_port", "Port", value=relay_cfg.get("port", 587), width=10)
    entry(mail_tab, 3, "relay_user", "User", value=relay_cfg.get("user", ""))
    entry(mail_tab, 4, "relay_password", "Password", value=relay_cfg.get("password", ""), secret=True)
    ttk.Label(mail_tab, text="Security").grid(row=5, column=0, sticky="w", pady=3)
    sec_var = tk.StringVar(value=relay_cfg.get("security", "starttls"))
    ttk.Combobox(mail_tab, textvariable=sec_var, values=["starttls", "ssl", "none"], state="readonly", width=12).grid(row=5, column=1, pady=3, padx=(10, 0), sticky="w")
    auto_var = tk.BooleanVar(value=bool(relay_cfg.get("auto")))
    ttk.Checkbutton(mail_tab, text="Forward every caught message automatically", variable=auto_var).grid(row=6, column=0, columnspan=2, sticky="w", pady=(6, 0))

    web = tab("PHP and Apache")
    ttk.Label(web, text="PHP version").grid(row=0, column=0, sticky="w", pady=3)
    php_var = tk.StringVar(value=str(cfg["php_series"]))
    ttk.Combobox(web, textvariable=php_var, values=sorted(PHP_FALLBACK), state="readonly", width=12).grid(row=0, column=1, pady=3, padx=(10, 0), sticky="w")
    entry(web, 1, "timezone", "PHP timezone")
    entry(web, 2, "php_extensions", "PHP extensions", value=", ".join(cfg["php_extensions"]), width=46)
    entry(web, 3, "apache_extra_modules", "Extra Apache modules", value=", ".join(cfg.get("apache_extra_modules", [])), width=46)
    ttk.Label(web, foreground="#6e7681", wraplength=420, justify="left",
              text="Comma separated. Example modules: proxy, proxy_http, proxy_wstunnel, http2, headers. "
                   "Modules that are not in your Apache build are skipped with a note in the log.").grid(row=4, column=0, columnspan=2, sticky="w", pady=(10, 0))

    modules = tab("Modules")
    ttk.Label(modules, text="Optional components", font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w")
    toggle(modules, 1, "enable_perl", "Perl (CGI scripts: .pl and .cgi files just work)")
    toggle(modules, 2, "enable_tomcat", "Tomcat (Java servlet container, downloads Java too if needed)")
    ttk.Label(modules, text="Start automatically when ReClaude opens", font=("Segoe UI", 9, "bold")).grid(row=3, column=0, sticky="w", pady=(12, 0))
    auto_vars = {}
    chosen = set(cfg.get("autostart_modules", []))
    for i, key in enumerate(MODULE_KEYS):
        var = tk.BooleanVar(value=key in chosen)
        ttk.Checkbutton(modules, text={"apache": "Apache", "mariadb": "MariaDB", "mail": "Mail", "ftp": "FTP", "tomcat": "Tomcat"}[key], variable=var).grid(row=4 + i, column=0, sticky="w")
        auto_vars[key] = var

    behavior = tab("Behavior")
    items = [
        ("https", "Enable HTTPS (self-signed certificate)"),
        ("auto_vhosts", "Every www/folder becomes folder.localhost automatically"),
        ("auto_port", "Switch to a free port automatically when busy"),
        ("kill_stale_stack_processes", "Kill leftover httpd/mysqld processes that block a port"),
        ("auto_restart", "Auto-restart a module that crashes (max 3 times)"),
        ("allow_lan", "Allow other devices on my network to reach Apache, phpMyAdmin, FTP and Tomcat"),
        ("launch_at_login", "Open ReClaude when I sign in to Windows"),
        ("minimize_to_tray", "Closing the window keeps ReClaude in the system tray"),
        ("start_minimized", "Start hidden in the system tray"),
        ("db_backup_on_stop", "Back up all databases every time MariaDB stops"),
        ("check_updates_on_start", "Check for updates when ReClaude opens"),
    ]
    for r, (key, label) in enumerate(items):
        toggle(behavior, r, key, label)
    entry(behavior, len(items), "db_backup_keep", "Backups to keep", width=8)
    entry(behavior, len(items) + 1, "update_repo", "Update source (GitHub owner/repo)", width=30)

    def save():
        try:
            for key in PORT_KEYS:
                value = int(fields[key].get())
                if not 1 <= value <= 65535:
                    raise ValueError
                cfg[key] = value
            keep = int(fields["db_backup_keep"].get())
            if keep < 1:
                raise ValueError
            cfg["db_backup_keep"] = keep
        except ValueError:
            messagebox.showerror(APP, "Ports must be numbers between 1 and 65535, and backups to keep must be at least 1.", parent=win)
            return
        user = fields["ftp_user"].get().strip()
        password = fields["ftp_password"].get()
        if not user or not password:
            messagebox.showerror(APP, "The FTP user and password cannot be empty.", parent=win)
            return
        try:
            relay_port = int(fields["relay_port"].get() or 587)
            if not 1 <= relay_port <= 65535:
                raise ValueError
        except ValueError:
            messagebox.showerror(APP, "The mail relay port must be a number between 1 and 65535.", parent=win)
            return
        cfg["mail_relay"] = {"host": fields["relay_host"].get().strip(), "port": relay_port, "user": fields["relay_user"].get().strip(),
                             "password": fields["relay_password"].get(), "security": sec_var.get(), "auto": bool(auto_var.get())}
        cfg["ftp_user"], cfg["ftp_password"] = user, password
        cfg["mysql_root_password"] = fields["mysql_root_password"].get()
        cfg["timezone"] = fields["timezone"].get().strip() or "UTC"
        cfg["php_extensions"] = split_list(fields["php_extensions"].get())
        cfg["apache_extra_modules"] = split_list(fields["apache_extra_modules"].get(), "mod_")
        cfg["update_repo"] = fields["update_repo"].get().strip()
        cfg["autostart_modules"] = [k for k, v in auto_vars.items() if v.get()]
        for key, var in flags.items():
            cfg[key] = bool(var.get())
        previous = str(cfg["php_series"])
        cfg["php_series"] = php_var.get()
        save_cfg(cfg)
        try:
            set_launch_at_login(cfg["launch_at_login"])
        except Exception as e:
            app.log(f"could not change launch at login: {e}")
        app.log("settings saved")
        php_changed = cfg["php_series"] != previous or bool(installed_php_series() and installed_php_series() != cfg["php_series"])
        win.destroy()
        if on_saved:
            on_saved(php_changed)

    btns = ttk.Frame(win)
    btns.pack(fill="x", padx=12, pady=(0, 12))
    ttk.Button(btns, text="Edit reclaude.json", command=lambda: open_in_editor(CFG_FILE)).pack(side="left")
    ttk.Button(btns, text="Save", command=save).pack(side="right")
    ttk.Button(btns, text="Cancel", command=win.destroy).pack(side="right", padx=6)


def ftp_users_window(parent, app):
    win = tk.Toplevel(parent)
    win.title("FTP users")
    win.geometry("640x340")
    win.transient(parent)
    users = [dict(u) for u in app.cfg.get("ftp_users", [])]
    ttk.Label(win, wraplength=600, justify="left", foreground="#6e7681",
              text="Extra FTP accounts. Each one is locked to its own folder and can be read-only. "
                   "The main account from the Accounts tab always has full access to www.").pack(anchor="w", padx=12, pady=(12, 6))
    tree = ttk.Treeview(win, columns=("user", "folder", "access"), show="headings", height=8)
    for c, w, label in (("user", 130, "User"), ("folder", 380, "Folder"), ("access", 80, "Access")):
        tree.heading(c, text=label)
        tree.column(c, width=w, anchor="w")
    tree.pack(fill="both", expand=True, padx=12)

    def refresh():
        for item in tree.get_children():
            tree.delete(item)
        for u in users:
            tree.insert("", "end", values=(u["user"], u["folder"], "read-only" if u.get("readonly") else "read/write"))

    def dialog(existing=None):
        dlg = tk.Toplevel(win)
        dlg.title("FTP user")
        dlg.transient(win)
        dlg.resizable(False, False)
        user_var = tk.StringVar(value=existing["user"] if existing else "")
        pass_var = tk.StringVar(value=existing["password"] if existing else "")
        folder_var = tk.StringVar(value=existing["folder"] if existing else "")
        ro_var = tk.BooleanVar(value=bool(existing and existing.get("readonly")))
        frame = ttk.Frame(dlg, padding=14)
        frame.pack()
        for r, (label, var, secret) in enumerate((("User", user_var, False), ("Password", pass_var, True))):
            ttk.Label(frame, text=label).grid(row=r, column=0, sticky="w", pady=3)
            ttk.Entry(frame, textvariable=var, width=30, show="*" if secret else "").grid(row=r, column=1, columnspan=2, pady=3, padx=(8, 0))
        ttk.Label(frame, text="Folder").grid(row=2, column=0, sticky="w", pady=3)
        ttk.Entry(frame, textvariable=folder_var, width=22).grid(row=2, column=1, pady=3, padx=(8, 0))
        ttk.Button(frame, text="Browse...", command=lambda: folder_var.set(filedialog.askdirectory(parent=dlg) or folder_var.get())).grid(row=2, column=2, padx=(6, 0))
        ttk.Checkbutton(frame, text="Read-only", variable=ro_var).grid(row=3, column=0, columnspan=3, sticky="w")
        result = {"value": None}

        def ok():
            user, password, folder = user_var.get().strip(), pass_var.get(), folder_var.get().strip()
            if not user or not password or not folder:
                messagebox.showerror(APP, "Fill in the user, password and folder.", parent=dlg)
                return
            if user == app.cfg["ftp_user"] or any(u["user"] == user and u is not existing for u in users):
                messagebox.showerror(APP, "That user name is already used.", parent=dlg)
                return
            result["value"] = {"user": user, "password": password, "folder": folder, "readonly": bool(ro_var.get())}
            dlg.destroy()

        bar = ttk.Frame(frame)
        bar.grid(row=4, column=0, columnspan=3, sticky="e", pady=(12, 0))
        ttk.Button(bar, text="Cancel", command=dlg.destroy).pack(side="left", padx=6)
        ttk.Button(bar, text="OK", command=ok).pack(side="left")
        dlg.wait_window()
        return result["value"]

    def selected():
        sel = tree.selection()
        return users[tree.index(sel[0])] if sel else None

    def add():
        value = dialog()
        if value:
            users.append(value)
            refresh()

    def edit():
        cur = selected()
        value = dialog(cur) if cur else None
        if value:
            users[users.index(cur)] = value
            refresh()

    def remove():
        cur = selected()
        if cur:
            users.remove(cur)
            refresh()

    def save():
        app.cfg["ftp_users"] = users
        save_cfg(app.cfg)
        app.log(f"FTP users saved ({len(users)}). Restart FTP to apply.")
        win.destroy()

    bar = ttk.Frame(win)
    bar.pack(fill="x", padx=12, pady=12)
    ttk.Button(bar, text="Add", command=add).pack(side="left")
    ttk.Button(bar, text="Edit", command=edit).pack(side="left", padx=6)
    ttk.Button(bar, text="Remove", command=remove).pack(side="left")
    ttk.Button(bar, text="Save", command=save).pack(side="right")
    ttk.Button(bar, text="Cancel", command=win.destroy).pack(side="right", padx=6)
    refresh()


def vhost_window(root, app, on_apply):
    win = tk.Toplevel(root)
    win.title(f"{APP} virtual hosts")
    win.geometry("760x420")
    win.transient(root)
    items = load_vhosts()
    ttk.Label(win, wraplength=720, justify="left", foreground="#6e7681",
              text="Give a project its own address. Names ending in .localhost work immediately. Other names (like myapp.test) "
                   "are added to the Windows hosts file for you after an administrator approval. Every folder inside www already "
                   "works as folder.localhost without being listed here.").pack(anchor="w", padx=12, pady=(12, 6))
    cols = ("name", "path", "https")
    tree = ttk.Treeview(win, columns=cols, show="headings", height=10)
    for c, w, label in (("name", 190, "Name"), ("path", 440, "Folder"), ("https", 70, "HTTPS")):
        tree.heading(c, text=label)
        tree.column(c, width=w, anchor="w")
    tree.pack(fill="both", expand=True, padx=12)

    def refresh():
        for item in tree.get_children():
            tree.delete(item)
        for v in items:
            tree.insert("", "end", values=(v["name"], v["path"], "yes" if v["ssl"] else "no"))

    def edit_dialog(existing=None):
        dlg = tk.Toplevel(win)
        dlg.title("Virtual host")
        dlg.transient(win)
        dlg.resizable(False, False)
        name_var = tk.StringVar(value=existing["name"] if existing else "")
        path_var = tk.StringVar(value=existing["path"] if existing else "")
        ssl_var = tk.BooleanVar(value=existing["ssl"] if existing else True)
        frame = ttk.Frame(dlg, padding=14)
        frame.pack()
        ttk.Label(frame, text="Name (for example shop.localhost or shop.test)").grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Entry(frame, textvariable=name_var, width=46).grid(row=1, column=0, columnspan=2, pady=(2, 10), sticky="w")
        ttk.Label(frame, text="Project folder").grid(row=2, column=0, columnspan=2, sticky="w")
        ttk.Entry(frame, textvariable=path_var, width=38).grid(row=3, column=0, pady=(2, 10), sticky="w")
        result = {"value": None}

        def browse():
            folder = filedialog.askdirectory(parent=dlg, title="Choose the project folder")
            if not folder:
                return
            public = Path(folder) / "public"
            if public.is_dir() and messagebox.askyesno(APP, "This folder has a 'public' subfolder (Laravel, Symfony and similar).\nServe the 'public' folder?", parent=dlg):
                folder = str(public)
            path_var.set(folder.replace("/", os.sep) if IS_WIN else folder)
            if not name_var.get().strip():
                project = Path(folder).parent.name if Path(folder).name == "public" else Path(folder).name
                slug = re.sub(r"[^a-z0-9-]+", "-", project.lower()).strip("-")
                if slug:
                    name_var.set(slug + ".localhost")

        ttk.Button(frame, text="Browse...", command=browse).grid(row=3, column=1, padx=(8, 0), pady=(2, 10))
        ttk.Checkbutton(frame, text="Also serve over HTTPS", variable=ssl_var).grid(row=4, column=0, columnspan=2, sticky="w")

        def ok():
            name = name_var.get().strip().lower()
            path = path_var.get().strip()
            if not VHOST_NAME.match(name):
                messagebox.showerror(APP, "Use letters, numbers, dots and dashes only (for example shop.localhost).", parent=dlg)
                return
            if not path or not Path(path).is_dir():
                messagebox.showerror(APP, "Choose an existing project folder.", parent=dlg)
                return
            if any(v["name"] == name and v is not existing for v in items):
                messagebox.showerror(APP, "That name is already used.", parent=dlg)
                return
            result["value"] = {"name": name, "path": path, "ssl": bool(ssl_var.get())}
            dlg.destroy()

        bar = ttk.Frame(frame)
        bar.grid(row=5, column=0, columnspan=2, sticky="e", pady=(14, 0))
        ttk.Button(bar, text="Cancel", command=dlg.destroy).pack(side="left", padx=6)
        ttk.Button(bar, text="OK", command=ok).pack(side="left")
        try:
            dlg.wait_visibility()
            dlg.grab_set()
        except Exception:
            pass
        dlg.wait_window()
        return result["value"]

    def selected():
        sel = tree.selection()
        if not sel:
            return None
        return items[tree.index(sel[0])]

    def add():
        value = edit_dialog()
        if value:
            items.append(value)
            refresh()

    def edit():
        current = selected()
        if current is None:
            return
        value = edit_dialog(current)
        if value:
            items[items.index(current)] = value
            refresh()

    def remove():
        current = selected()
        if current is not None:
            items.remove(current)
            refresh()

    def apply():
        save_vhosts(items)
        names = hosts_names(items)
        if names and not hosts_in_sync(names):
            try:
                sync_hosts(names)
            except OSError:
                if IS_WIN and relaunch_elevated(["hosts", "sync"]):
                    app.log("approve the Windows prompt so the hosts file can be updated")
                else:
                    messagebox.showwarning(APP, "The hosts file could not be updated. Run ReClaude as administrator and save again.", parent=win)
        elif not names and not hosts_in_sync([]):
            try:
                sync_hosts([])
            except OSError:
                if IS_WIN:
                    relaunch_elevated(["hosts", "sync"])
        app.log(f"virtual hosts saved ({len(items)})")
        win.destroy()
        on_apply()

    bar = ttk.Frame(win)
    bar.pack(fill="x", padx=12, pady=12)
    ttk.Button(bar, text="Add", command=add).pack(side="left")
    ttk.Button(bar, text="Edit", command=edit).pack(side="left", padx=6)
    ttk.Button(bar, text="Remove", command=remove).pack(side="left")
    ttk.Button(bar, text="Save and apply", command=apply).pack(side="right")
    ttk.Button(bar, text="Cancel", command=win.destroy).pack(side="right", padx=6)
    refresh()


def install_wizard(root, app, force=(), on_done=None):
    win = tk.Toplevel(root)
    win.title(f"{APP} - install components")
    win.geometry("620x420")
    win.transient(root)
    try:
        win.wait_visibility()
        win.grab_set()
    except Exception:
        pass
    ttk.Label(win, text="Installing Apache, PHP, MariaDB and phpMyAdmin", font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=14, pady=(14, 4))
    status = ttk.Label(win, text="Starting...")
    status.pack(anchor="w", padx=14)
    bar = ttk.Progressbar(win, maximum=100)
    bar.pack(fill="x", padx=14, pady=8)
    box = tk.Text(win, height=12, bg="#0d1117", fg="#c9d1d9", font=("Consolas", 9), wrap="word")
    box.pack(fill="both", expand=True, padx=14)
    foot = ttk.Frame(win)
    foot.pack(fill="x", padx=14, pady=10)
    close = ttk.Button(foot, text="Close", command=win.destroy)
    close.pack(side="right")
    import_btn = ttk.Button(foot, text="Import zip files...")
    import_btn.pack(side="left")
    q = queue.Queue()
    state = {"running": False, "force": tuple(force)}

    def progress(i, total, text, pct):
        q.put(("p", (i, total, text, pct)))

    def log(msg):
        app.log(msg)
        q.put(("l", msg))

    def work(force_now):
        ok = False
        try:
            ok = setup(app, progress, log, force_now)
        except Exception as e:
            log(f"[setup] crashed: {e}")
        q.put(("d", ok))

    def poll():
        try:
            while True:
                kind, payload = q.get_nowait()
                if kind == "p":
                    i, total, text, pct = payload
                    bar["value"] = min(100, (i + pct / 100) / total * 100)
                    status.configure(text=f"{text}  ({min(i + 1, total)}/{total})")
                elif kind == "l":
                    box.insert("end", payload + "\n")
                    box.see("end")
                else:
                    bar["value"] = 100
                    status.configure(text="All set." if payload else "Finished with problems. See the log above.")
                    state["running"] = False
                    close.configure(state="normal")
                    import_btn.configure(state="normal")
                    win.protocol("WM_DELETE_WINDOW", win.destroy)
                    if on_done:
                        on_done(payload)
                    return
        except queue.Empty:
            pass
        win.after(150, poll)

    def begin():
        if state["running"]:
            return
        state["running"] = True
        force_now, state["force"] = state["force"], ()
        close.configure(state="disabled")
        import_btn.configure(state="disabled")
        win.protocol("WM_DELETE_WINDOW", lambda: None)
        bar["value"] = 0
        threading.Thread(target=work, args=(force_now,), daemon=True).start()
        poll()

    def import_zips():
        files = filedialog.askopenfilenames(parent=win, title="Select the downloaded zip files", filetypes=[("Zip files", "*.zip")])
        for f in files:
            try:
                shutil.copy2(f, DL / Path(f).name)
                log(f"[setup] imported {Path(f).name}")
            except OSError as e:
                log(f"[setup] could not import {f}: {e}")
        if files:
            begin()

    import_btn.configure(command=import_zips)
    begin()


# ---------------------------------------------------------------- control panel

class Panel:
    def __init__(self, root, app):
        self.root = root
        self.app = app
        self.closing = False
        self.notified = False
        self.tick = 0
        self.cmd_q = queue.Queue()
        self.tray = None
        root.title(f"{APP} Control Panel v{VERSION}")
        root.geometry("940x840")
        root.minsize(860, 700)
        icon = resource("reclaude.ico")
        if IS_WIN and icon.exists():
            try:
                root.iconbitmap(str(icon))
            except Exception:
                pass
        style = ttk.Style()
        try:
            style.theme_use("vista" if IS_WIN else "clam")
        except Exception:
            pass
        root.report_callback_exception = lambda *a: app.log("UI error: " + str(a[1]))

        head = tk.Frame(root, bg="#10151c")
        head.pack(fill="x")
        self.head = head
        self.banner = tk.Frame(root, bg="#3d3213")
        self.banner_label = tk.Label(self.banner, bg="#3d3213", fg="#ffd479", font=("Segoe UI", 10), anchor="w")
        self.banner_label.pack(side="left", padx=14, pady=9)
        ttk.Button(self.banner, text="Install now", command=self.install).pack(side="right", padx=14, pady=6)
        tk.Label(head, text="ReClaude", bg="#10151c", fg="#ffffff", font=("Segoe UI", 20, "bold")).pack(side="left", padx=16, pady=10)
        tk.Label(head, text="Control Panel", bg="#10151c", fg="#8b98a9", font=("Segoe UI", 11)).pack(side="left", pady=(10, 0))
        tk.Label(head, text=f"v{VERSION}", bg="#10151c", fg="#8b98a9", font=("Segoe UI", 9)).pack(side="right", padx=16)

        body = ttk.Frame(root)
        body.pack(fill="x", padx=12, pady=(12, 6))
        grid = ttk.Frame(body)
        grid.pack(side="left", fill="x", expand=True, anchor="n")
        side = ttk.Frame(body)
        side.pack(side="right", padx=(14, 0), anchor="n")

        for c, text in enumerate(("Module", "PID", "Port(s)", "Actions")):
            ttk.Label(grid, text=text, font=("Segoe UI", 9, "bold"), anchor="center" if c in (1, 2) else "w").grid(row=0, column=c, sticky="ew" if c in (1, 2) else "w", padx=(14 if c == 3 else 4, 4), pady=(0, 4))
        grid.columnconfigure(0, weight=1)

        self.rows = {}
        for r, svc in enumerate(app.services, start=1):
            name = tk.Label(grid, text=svc.label, width=14, fg="#ffffff", bg=STATE_COLORS["stopped"], font=("Segoe UI", 10, "bold"), pady=7)
            name.grid(row=r, column=0, padx=3, pady=3, sticky="ew")
            pid = ttk.Label(grid, text="", width=8, anchor="center")
            pid.grid(row=r, column=1)
            port = ttk.Label(grid, text="", width=10, anchor="center")
            port.grid(row=r, column=2)
            acts = ttk.Frame(grid)
            acts.grid(row=r, column=3, sticky="w", padx=(10, 0))
            start = ttk.Button(acts, text="Start", width=8, command=lambda s=svc: self.toggle(s))
            start.pack(side="left", padx=2)
            ttk.Button(acts, text="Admin", width=8, command=lambda s=svc: self.admin(s)).pack(side="left", padx=2)
            cfgb = ttk.Button(acts, text="Config  \u25be", width=9)
            menu = tk.Menu(root, tearoff=0)
            for label, action in self.config_entries(svc):
                if label is None:
                    menu.add_separator()
                else:
                    menu.add_command(label=label, command=action)
            cfgb.configure(command=lambda b=cfgb, m=menu: m.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height()))
            cfgb.pack(side="left", padx=2)
            ttk.Button(acts, text="Logs", width=8, command=lambda s=svc: LogViewer(root, s.logfile)).pack(side="left", padx=2)
            self.rows[svc] = (name, pid, port, start)

        quick = ttk.Frame(grid)
        quick.grid(row=len(app.services) + 1, column=0, columnspan=4, sticky="w", pady=(10, 0))
        ttk.Button(quick, text="Start all", command=app.start_all).pack(side="left", padx=(3, 6))
        ttk.Button(quick, text="Stop all", command=lambda: threading.Thread(target=app.stop_all, daemon=True).start()).pack(side="left", padx=6)
        ttk.Button(quick, text="Open site", command=lambda: webbrowser.open(app.site_url())).pack(side="left", padx=6)
        ttk.Button(quick, text="phpMyAdmin", command=self.open_pma).pack(side="left", padx=6)
        ttk.Button(quick, text="Mail inbox", command=self.open_mail).pack(side="left", padx=6)

        for label, cmd in (
            ("Settings", lambda: settings_window(root, app, self.on_settings_saved)),
            ("Virtual hosts", self.open_vhosts),
            ("Netstat", lambda: netstat_window(root)),
            ("Shell", self.open_shell),
            ("Services", self.open_services),
            ("Explorer", lambda: open_folder(BASE)),
            ("www folder", lambda: open_folder(WWW)),
            ("Check updates", self.check_updates),
            ("Install / Repair", self.install),
            ("Help", self.help),
            ("Quit", self.quit),
        ):
            ttk.Button(side, text=label, width=16, command=cmd).pack(fill="x", pady=2)

        self.logbox = tk.Text(root, height=12, bg="#0d1117", fg="#c9d1d9", insertbackground="#c9d1d9", font=("Consolas", 9), wrap="word")
        sb = ttk.Scrollbar(root, command=self.logbox.yview)
        self.logbox.configure(yscrollcommand=sb.set, state="disabled")
        for tag, color in (("err", "#ff7b72"), ("warn", "#e3b341"), ("ok", "#56d364")):
            self.logbox.tag_configure(tag, foreground=color)
        status = ttk.Frame(root)
        status.pack(side="bottom", fill="x")
        self.status = ttk.Label(status, text=f"Folder: {BASE}")
        self.status.pack(side="left", padx=12, pady=4)
        sb.pack(side="right", fill="y")
        self.logbox.pack(fill="both", expand=True, padx=(12, 0), pady=(4, 0))

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        app.log(f"{APP} {VERSION} ready")
        self.setup_tray()
        self.sync_services()
        if IS_WIN:
            threading.Thread(target=self.sync_loop, daemon=True).start()
        self.first_run_check()
        self.update_banner()
        chosen = set(app.cfg.get("autostart_modules", []))
        if chosen and not components_missing():
            app.start_modules(chosen)
        if app.cfg.get("check_updates_on_start"):
            self.check_updates(silent=True)
        self.refresh()

    # ---- tray + window visibility
    def setup_tray(self):
        if pystray is None or Image is None:
            return
        try:
            image = Image.open(str(resource("reclaude.ico")))
            put = self.cmd_q.put
            menu = pystray.Menu(
                pystray.MenuItem("Show ReClaude", lambda: put("show"), default=True),
                pystray.MenuItem("Start all", lambda: put("start_all")),
                pystray.MenuItem("Stop all", lambda: put("stop_all")),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Open site", lambda: put("site")),
                pystray.MenuItem("phpMyAdmin", lambda: put("pma")),
                pystray.MenuItem("Mail inbox", lambda: put("mail")),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit", lambda: put("quit")),
            )
            self.tray = pystray.Icon(APP, image, APP, menu)
            self.tray.run_detached()
        except Exception as e:
            self.tray = None
            self.app.log(f"tray icon unavailable: {e}")

    def show(self):
        try:
            self.root.deiconify()
            self.root.state("normal")
            self.root.lift()
            self.root.focus_force()
        except Exception:
            pass

    def on_close(self):
        if self.tray and self.app.cfg["minimize_to_tray"]:
            self.root.withdraw()
            if not self.notified:
                self.notified = True
                try:
                    self.tray.notify("ReClaude keeps running in the tray. Right-click the icon to quit.", APP)
                except Exception:
                    pass
            return
        self.quit()

    def listen_for_show(self, lock):
        def loop():
            while True:
                try:
                    conn, _ = lock.accept()
                except OSError:
                    return
                try:
                    conn.close()
                except OSError:
                    pass
                self.cmd_q.put("show")

        threading.Thread(target=loop, daemon=True).start()

    def handle_commands(self):
        while True:
            try:
                cmd = self.cmd_q.get_nowait()
            except queue.Empty:
                return
            if isinstance(cmd, tuple):
                kind, payload = cmd
                if kind == "updates":
                    self.show_updates(*payload)
                else:
                    (messagebox.showerror if kind == "error" else messagebox.showinfo)(APP, payload)
            elif cmd == "show":
                self.show()
            elif cmd == "start_all":
                self.app.start_all()
            elif cmd == "stop_all":
                threading.Thread(target=self.app.stop_all, daemon=True).start()
            elif cmd == "site":
                webbrowser.open(self.app.site_url())
            elif cmd == "pma":
                self.open_pma()
            elif cmd == "mail":
                self.open_mail()
            elif cmd == "quit":
                self.quit()
            elif cmd == "destroy":
                self.root.destroy()
                return

    # ---- Windows services
    def sync_services(self):
        for svc in self.app.services:
            if not svc.service_name or not IS_WIN:
                continue
            st = sc_state(svc.service_name)
            svc.service_installed = st is not None
            if st == "RUNNING" and svc.state in ("stopped", "crashed"):
                svc.adopt()
            elif svc.via_service and st in ("STOPPED", None) and svc.state == "running":
                svc.state = "stopped"
                svc.via_service = False
                svc.log("the Windows service was stopped outside ReClaude")

    def sync_loop(self):
        while not self.closing:
            time.sleep(3)
            try:
                self.sync_services()
            except Exception:
                pass

    def service_action(self, svc, action):
        if not IS_WIN:
            messagebox.showinfo(APP, "Windows services are only available on Windows.")
            return
        if svc.state in ("running", "starting", "stopping"):
            messagebox.showinfo(APP, f"Stop {svc.label} first, then try again.")
            return
        if action == "install" and not messagebox.askyesno(
                APP, f"Install {svc.label} as a Windows service?\n\nIt will start with Windows, even when ReClaude is closed. "
                     "Windows will ask for administrator approval."):
            return
        if is_admin():
            def work():
                try:
                    msg = svc.install_service() if action == "install" else svc.remove_service()
                    self.app.log(f"[{svc.label}] {msg}")
                    self.cmd_q.put(("info", msg))
                except Exception as e:
                    self.app.log(f"[{svc.label}] service {action} failed: {e}")
                    self.cmd_q.put(("error", str(e)))
                self.sync_services()

            threading.Thread(target=work, daemon=True).start()
        elif relaunch_elevated(["service", action, svc.label.lower()]):
            self.app.log(f"[{svc.label}] waiting for the administrator step to finish...")
            self.root.after(10000, self.sync_services)
        else:
            messagebox.showerror(APP, "Administrator approval was not granted.")

    def config_entries(self, svc):
        service_items = [
            (None, None),
            ("Install as Windows service (starts with Windows)", lambda: self.service_action(svc, "install")),
            ("Remove Windows service", lambda: self.service_action(svc, "remove")),
        ]
        if svc.label == "Apache":
            return [
                ("Apache overrides (httpd.conf)", lambda: open_in_editor(USERCONF / "httpd.conf")),
                ("PHP overrides (php.ini)", lambda: open_in_editor(USERCONF / "php.ini")),
                (None, None),
                ("View generated httpd.conf", lambda: open_in_editor(CONF / "httpd.conf")),
                ("View generated php.ini", lambda: open_in_editor(CONF / "php.ini")),
                (None, None),
                ("Virtual hosts...", self.open_vhosts),
                ("Open access statistics", self.open_stats),
                ("Open cgi-bin folder (Perl and CGI scripts)", lambda: open_folder(CGI_DIR)),
                ("Trust HTTPS certificate (removes browser warning)", self.trust_cert),
            ] + service_items
        if svc.label == "MariaDB":
            return [
                ("MariaDB overrides (my.ini)", lambda: open_in_editor(USERCONF / "my.ini")),
                ("View generated my.ini", lambda: open_in_editor(CONF / "my.ini")),
                (None, None),
                ("Back up all databases now", self.db_backup),
                ("Restore a backup...", self.db_restore),
                ("Open backups folder", lambda: (BACKUPS.mkdir(parents=True, exist_ok=True), open_folder(BACKUPS))),
            ] + service_items
        if svc.label == "FTP":
            return [
                ("Show FTP login details", self.ftp_info),
                ("Open www folder", lambda: open_folder(WWW)),
            ]
        if svc.label == "Tomcat":
            return [
                ("Edit server.xml", lambda: open_in_editor(TOMCAT_BASE / "conf" / "server.xml")),
                ("Open webapps folder (drop .war files here)", lambda: (( TOMCAT_BASE / "webapps").mkdir(parents=True, exist_ok=True), open_folder(TOMCAT_BASE / "webapps"))),
                ("Open Tomcat logs folder", lambda: (( TOMCAT_BASE / "logs").mkdir(parents=True, exist_ok=True), open_folder(TOMCAT_BASE / "logs"))),
            ]
        return [("Open mail storage folder", lambda: open_folder(MAIL_DIR))]

    def trust_cert(self):
        cert = SSL_DIR / "localhost.crt"
        if not cert.exists():
            messagebox.showinfo(APP, "Start Apache once with HTTPS enabled first, then trust the certificate.")
            return
        if not IS_WIN:
            messagebox.showinfo(APP, f"Add {cert} to your system trust store.")
            return
        try:
            r = run(["certutil", "-user", "-addstore", "Root", cert], timeout=120)
            if r.returncode == 0:
                messagebox.showinfo(APP, "Certificate trusted. Restart your browser to remove the HTTPS warning.")
            else:
                messagebox.showerror(APP, ((r.stdout or "") + (r.stderr or "")).strip()[-400:] or "certutil failed")
        except Exception as e:
            messagebox.showerror(APP, str(e))

    def ftp_info(self):
        cfg = self.app.cfg
        port = self.app.ftp.port or int(cfg["ftp_port"])
        extra = len(cfg.get("ftp_users", []))
        secure = "Encrypted FTP (explicit FTPS) is available: choose 'Require explicit FTP over TLS' in your client." if cfg.get("ftp_tls") else "Plain FTP only."
        messagebox.showinfo(
            APP,
            f"FTP login\n\nHost: localhost\nPort: {port}\nUser: {cfg['ftp_user']}\nPassword: {cfg['ftp_password']}\n"
            f"Folder: {WWW}\n\n{secure}\n" + (f"{extra} extra account(s) are set up in Settings > Accounts.\n" if extra else "")
            + "\nUse FileZilla, WinSCP or any FTP client in passive mode.",
        )

    def open_stats(self):
        webbrowser.open(write_stats().as_uri())

    def open_vhosts(self):
        vhost_window(self.root, self.app, self.apply_vhosts)

    def apply_vhosts(self):
        apache = self.app.apache
        if apache.state != "running":
            return
        if apache.via_service:
            messagebox.showinfo(APP, "Restart the Apache service so the new virtual hosts take effect.")
        elif messagebox.askyesno(APP, "Restart Apache now so the new virtual hosts take effect?"):
            def work():
                apache.stop()
                apache.start()

            threading.Thread(target=work, daemon=True).start()

    def open_services(self):
        if IS_WIN:
            os.startfile("services.msc")
        else:
            messagebox.showinfo(APP, "The Windows Services list is only available on Windows.")

    def on_settings_saved(self, php_changed):
        if php_changed:
            self.on_php_change()
            return
        missing = optional_missing(self.app.cfg)
        if missing and messagebox.askyesno(APP, f"Download and install {', '.join(missing)} now?"):
            self.install()

    def check_updates(self, silent=False):
        def work():
            try:
                comps = component_updates(self.app, self.app.log)
                newer = app_update(self.app, self.app.log)
            except Exception as e:
                if silent:
                    self.app.log(f"update check failed: {e}")
                else:
                    self.cmd_q.put(("error", f"Could not check for updates: {e}"))
                return
            self.cmd_q.put(("updates", (comps, newer, silent)))

        if not silent:
            self.app.log("checking for updates...")
        threading.Thread(target=work, daemon=True).start()

    def show_updates(self, comps, newer, silent):
        if not comps and not newer:
            if not silent:
                messagebox.showinfo(APP, "Everything is up to date.")
            return
        if comps:
            lines = "\n".join(f"  {c['title']}: {c['installed']}  ->  {c['latest']}" for c in comps)
            if messagebox.askyesno(APP, f"Component updates are available:\n\n{lines}\n\nInstall them now? Your websites and databases are not touched. "
                                        "All modules must be stopped first."):
                self.install(force={c["key"] for c in comps})
        if newer and messagebox.askyesno(APP, f"ReClaude {newer['tag']} is available (you have {VERSION}).\nOpen the download page?"):
            webbrowser.open(newer["url"])

    def db_backup(self):
        db = self.app.mariadb
        if db.state != "running":
            messagebox.showinfo(APP, "Start MariaDB first, then back up.")
            return

        def work():
            try:
                path = db.backup()
                self.app.log(f"[MariaDB] backup saved: {path}")
                self.cmd_q.put(("info", f"Backup saved:\n{path}"))
            except Exception as e:
                self.cmd_q.put(("error", str(e)))

        self.app.log("[MariaDB] backing up all databases...")
        threading.Thread(target=work, daemon=True).start()

    def db_restore(self):
        db = self.app.mariadb
        if db.state != "running":
            messagebox.showinfo(APP, "Start MariaDB first, then restore.")
            return
        BACKUPS.mkdir(parents=True, exist_ok=True)
        path = filedialog.askopenfilename(parent=self.root, title="Choose a backup", initialdir=str(BACKUPS),
                                          filetypes=[("SQL backups", "*.sql *.sql.gz *.gz"), ("All files", "*.*")])
        if not path:
            return
        if not messagebox.askyesno(APP, f"Restore {Path(path).name}?\n\nDatabases in the backup will be overwritten with its contents."):
            return

        def work():
            try:
                db.restore(path)
                self.app.log(f"[MariaDB] restored {Path(path).name}")
                self.cmd_q.put(("info", "Restore finished."))
            except Exception as e:
                self.cmd_q.put(("error", str(e)))

        self.app.log("[MariaDB] restoring...")
        threading.Thread(target=work, daemon=True).start()

    def update_banner(self):
        missing = components_missing()
        if missing:
            self.banner_label.configure(text=f"Not downloaded yet: {', '.join(missing)}. One click sets everything up.")
            self.banner.pack(fill="x", after=self.head)
        else:
            self.banner.pack_forget()

    def first_run_check(self):
        missing = components_missing()
        if missing:
            self.app.log("First run: " + ", ".join(missing) + " still need to be downloaded.")
            if messagebox.askyesno(APP, f"Welcome to {APP}!\n\nMissing components: {', '.join(missing)}.\nDownload and install them now? (about 250 MB, one time)"):
                self.install()

    def install(self, force=()):
        if self.app.any_running():
            messagebox.showinfo(APP, "Stop the modules before installing or repairing components.")
            return
        install_wizard(self.root, self.app, force=force, on_done=lambda ok: self.update_banner())

    def on_php_change(self):
        if self.app.any_running():
            messagebox.showinfo(APP, "PHP version saved. Stop the modules, then click Install / Repair to switch.")
            return
        if messagebox.askyesno(APP, f"Download and switch to PHP {self.app.cfg['php_series']} now?"):
            self.install(force=("php",))

    def toggle(self, svc):
        if svc.state in ("running", "starting"):
            threading.Thread(target=svc.stop, daemon=True).start()
        elif svc.state in ("stopped", "crashed"):
            threading.Thread(target=svc.start, daemon=True).start()

    def admin(self, svc):
        if svc.label == "Apache":
            if svc.state == "running":
                webbrowser.open(self.app.site_url())
            else:
                messagebox.showinfo(APP, "Start Apache first.")
        elif svc.label == "MariaDB":
            self.open_pma()
        elif svc.label == "FTP":
            self.ftp_info()
        elif svc.label == "Tomcat":
            if svc.state == "running":
                webbrowser.open(f"http://localhost:{svc.port}/")
            else:
                messagebox.showinfo(APP, "Start Tomcat first.")
        else:
            self.open_mail()

    def open_pma(self):
        if self.app.apache.state != "running":
            messagebox.showinfo(APP, "phpMyAdmin runs on Apache. Start Apache (and MariaDB) first.")
            return
        webbrowser.open(self.app.site_url("phpmyadmin/"))

    def open_mail(self):
        if self.app.mail.state != "running":
            messagebox.showinfo(APP, "Start the Mail module first.")
            return
        webbrowser.open(self.app.mail_url())

    def open_shell(self):
        env = os.environ.copy()
        extra = [str(BIN / "php")]
        admin = find_exe(BIN / "mariadb", ["mariadb-admin.exe", "mysqladmin.exe"])
        if admin:
            extra.append(str(admin.parent))
        env["PATH"] = os.pathsep.join(extra) + os.pathsep + env.get("PATH", "")
        env["PHPRC"] = str(CONF)
        if IS_WIN:
            subprocess.Popen(["cmd.exe", "/k", f"title {APP} shell"], env=env, cwd=str(WWW), creationflags=NEWCONSOLE)
        else:
            messagebox.showinfo(APP, "Shell is only available on Windows.")

    def help(self):
        messagebox.showinfo(
            APP,
            f"{APP} {VERSION}\n\n"
            "Start: runs a module. Admin: opens the site, phpMyAdmin, the mail inbox, FTP login details or Tomcat.\n"
            "Config: your override files, virtual hosts, database backup and restore, HTTPS trust, Windows service install.\n"
            "Logs: live log viewer. Netstat: see who owns each port. Shell: prompt with php and mariadb on PATH.\n\n"
            "Projects go in www. A folder named shop is instantly at shop.localhost (http and https).\n"
            "Perl and CGI: turn on Perl in Settings, then put .pl files in www or cgi-bin.\n"
            "Tomcat: turn it on in Settings, then drop .war files into its webapps folder.\n"
            "PHP mail() lands in the Mail inbox, nothing leaves your PC.\n"
            "Closing the window keeps ReClaude in the system tray (change this in Settings).\n"
            "Default MariaDB login: root, no password.",
        )

    def quit(self):
        if self.closing:
            return
        self.show()
        if self.app.any_running(include_services=False) and not messagebox.askyesno(APP, "Stop all modules and quit?\n\n(Modules running as Windows services keep running.)"):
            return
        self.closing = True
        self.status.configure(text="Stopping modules...")

        def work():
            self.app.stop_all(keep_services=True)
            if self.tray:
                stopper = threading.Thread(target=self.tray.stop, daemon=True)
                stopper.start()
                stopper.join(3)
            self.cmd_q.put("destroy")

        threading.Thread(target=work, daemon=True).start()

    def refresh(self):
        self.handle_commands()
        if self.closing and not self.root.winfo_exists():
            return
        for svc, (name, pid, port, start) in self.rows.items():
            name.configure(bg=STATE_COLORS.get(svc.state, "#6e7681"), text=svc.label + (" (service)" if svc.service_installed else ""))
            pid.configure(text=str(svc.pid() or ""))
            port.configure(text=svc.port_text())
            start.configure(text="Stop" if svc.state in ("running", "starting") else "Start", state="disabled" if svc.state == "stopping" else "normal")
        self.tick += 1
        if self.tray and self.tick % 8 == 0:
            try:
                self.tray.title = f"{APP}: " + ", ".join(f"{s.label} {s.state}" for s in self.app.services)[:110]
            except Exception:
                pass
        drained = False
        while True:
            try:
                line = self.app.q.get_nowait()
            except queue.Empty:
                break
            if not drained:
                self.logbox.configure(state="normal")
                drained = True
            low = line.lower()
            tag = None
            if "failed" in low or "error" in low or "crashed" in low or "missing" in low or "disabled" in low or "denied" in low:
                tag = "err"
            elif any(w in low for w in ("busy", "taken", "killing", "forcing", "exited", "restart", "blocked", "held by", "waiting", "first run")):
                tag = "warn"
            elif any(w in low for w in ("running", "recovered", "done", "ready", "installed", "stopped", "received mail", "login ok", "attached")):
                tag = "ok"
            self.logbox.insert("end", line + "\n", tag)
        if drained:
            self.logbox.see("end")
            self.logbox.configure(state="disabled")
        self.root.after(400, self.refresh)


def acquire_lock():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if not IS_WIN:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("127.0.0.1", LOCK_PORT))
        s.listen(5)
        return s
    except OSError:
        return None


def signal_existing_instance():
    try:
        socket.create_connection(("127.0.0.1", LOCK_PORT), 1).close()
        return True
    except OSError:
        return False


def run_gui(app):
    if tk is None:
        print("tkinter is not available. Install Python with tcl/tk, or use: reclaude.py start")
        return
    if IS_WIN:
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    lock = acquire_lock()
    if lock is None:
        if signal_existing_instance():
            return
        root = tk.Tk()
        messagebox.showinfo(APP, f"{APP} is already running.")
        root.destroy()
        return
    root = tk.Tk()
    panel = Panel(root, app)
    panel.listen_for_show(lock)
    if panel.tray and app.cfg["start_minimized"]:
        root.withdraw()
    root.mainloop()
    os._exit(0)


def cli_service(action, which):
    """Runs with administrator rights (started by the panel through UAC) to install or remove a Windows service."""
    app = App()
    app.headless = True
    svc = {"apache": app.apache, "mariadb": app.mariadb}.get(which)
    ok = True
    try:
        if svc is None or action not in ("install", "remove"):
            raise RuntimeError("usage: service install|remove apache|mariadb")
        msg = svc.install_service() if action == "install" else svc.remove_service()
    except Exception as e:
        ok, msg = False, str(e)
    app.log(f"[service {action} {which}] {msg}")
    if tk is not None:
        try:
            root = tk.Tk()
            root.withdraw()
            (messagebox.showinfo if ok else messagebox.showerror)(APP, msg)
            root.destroy()
        except Exception:
            pass
    return 0 if ok else 1


def cli_hosts():
    """Runs with administrator rights (started through UAC) to write the hosts file entries for virtual hosts."""
    app = App()
    app.headless = True
    try:
        changed = sync_hosts(hosts_names(load_vhosts()))
        ok, msg = True, "The hosts file was updated." if changed else "The hosts file is already up to date."
    except Exception as e:
        ok, msg = False, f"Could not update the hosts file: {e}"
    app.log(f"[hosts sync] {msg}")
    if tk is not None:
        try:
            root = tk.Tk()
            root.withdraw()
            (messagebox.showinfo if ok else messagebox.showerror)(APP, msg)
            root.destroy()
        except Exception:
            pass
    return 0 if ok else 1


def run_headless(app):
    app.headless = True
    app.start_all()
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *a: stop.set())
    try:
        signal.signal(signal.SIGTERM, lambda *a: stop.set())
    except Exception:
        pass
    while not stop.is_set():
        time.sleep(0.5)
    app.stop_all()


def main():
    cmd = sys.argv[1].lower() if len(sys.argv) > 1 else "gui"
    app = App()
    if cmd == "setup":
        app.headless = True
        setup(app)
    elif cmd == "start":
        run_headless(app)
    elif cmd == "service" and len(sys.argv) >= 4:
        sys.exit(cli_service(sys.argv[2].lower(), sys.argv[3].lower()))
    elif cmd == "hosts" and len(sys.argv) >= 3 and sys.argv[2].lower() == "sync":
        sys.exit(cli_hosts())
    elif cmd == "ports":
        for port, addr, pid, name in listening_ports():
            print(f"{port:>6}  {addr:<16} pid {pid:<7} {name}")
    else:
        run_gui(app)


if __name__ == "__main__":
    main()
