# ReClaude

A complete XAMPP-style control panel for Windows: Apache, PHP, MariaDB, phpMyAdmin, Mail, FTP, plus optional Tomcat and Perl. One panel, no setup headaches.

## Get it running
**Build the exe:** run `build.bat` once (needs Python 3.9+), then double-click `dist\ReClaude.exe`.
**Or without building:** `pip install pystray pillow` (optional, for the tray icon), then double-click `ReClaude.pyw`.
**Installer:** after `build.bat`, compile `installer.iss` with Inno Setup for `ReClaude-Setup.exe`.

First launch offers to download everything (about 250 MB, one time), always picking the newest Apache and phpMyAdmin and the newest patch of your chosen PHP version. Click **Start** on a module, or **Start all**.

## Modules
| Module | What you get |
|---|---|
| Apache | http on 80, https on 443 (self-signed cert), PHP, phpMyAdmin at `/phpmyadmin/` |
| MariaDB | root with no password by default, auto-initialised on first run |
| Mail | SMTP catcher on 1025, POP3 on 1110 (read it from Thunderbird or Outlook with any login) and a web inbox at http://localhost:8025. PHP `mail()` lands here, nothing leaves your PC unless you choose |
| FTP | Built-in FTP and encrypted FTPS server on port 21. Main account has full access to `www`; add more accounts, each locked to its own folder and optionally read-only (Settings > Accounts). Login details: Admin button on the FTP row |
| Tomcat | Optional (Settings > Modules). Downloads Tomcat and Java. Drop `.war` files in its webapps folder |
| Perl | Optional (Settings > Modules). `.pl` and `.cgi` files in `www` or `cgi-bin` just run |

## Dashboard
The first-run home page (`http://localhost/`) lists your projects, tools (phpMyAdmin, mail inbox, Tomcat), PHP version and loaded extensions.

## Projects and sites
- **Automatic sites:** a folder `www\shop` is instantly `http://shop.localhost` and `https://shop.localhost`. No setup.
- **Virtual hosts manager:** the side button gives any folder its own name (for example `shop.test`), HTTPS included. It detects Laravel-style `public` folders and updates the Windows hosts file for you after one administrator approval.

## Mail you can really send
Mail is caught, never delivered, by default. Enter your own SMTP account in Settings > Mail relay and every message gets a **Send for real** button in the inbox, or tick auto-forward to deliver everything.

## Access statistics
Config on Apache > **Open access statistics** builds a Webalizer-style report from the access log: requests, visitors, traffic, top pages, 404s, status codes, hourly and daily charts.

## Databases
Config menu on MariaDB: **Back up all databases now**, **Restore a backup...**, and **Open backups folder**. Backups are compressed `.sql.gz` files and include views, routines and events. Settings can back up automatically every time MariaDB stops, and keeps the newest N.

## Updates
**Check updates** compares your Apache, PHP, phpMyAdmin, Tomcat and Perl with the newest builds and updates them in one click. Websites and databases are never touched. It also checks for a new ReClaude release (set the GitHub repo in Settings > Behavior).

## Windows services and tray
- **Windows services:** Apache and MariaDB can run as real services that start with Windows (Config > Install as Windows service). Quitting the panel leaves them running and the panel re-attaches next time.
- **System tray:** closing the window keeps ReClaude in the tray (Start all, Stop all, Open site, phpMyAdmin, Mail inbox, Quit). Launching ReClaude again brings the window forward.
- **Autostart per module** and optional start with Windows are in Settings.

## Better than XAMPP
Port clashes are detected and auto-resolved (IIS and Windows-reserved ports are explained), stale pid files are cleaned, MariaDB shuts down gracefully, configs regenerate on every start so moving the folder never breaks anything, real error-log lines appear in the panel, a missing Visual C++ runtime is detected, crashed modules auto-restart, and everything listens on localhost only unless you enable LAN access. FTP cannot leave the `www` folder.

## Panel buttons
Start/Stop, Admin, Config, Logs on every row. Side buttons: Settings, Virtual hosts, Netstat (who owns each port, end process), Shell (php, mariadb and perl on PATH), Services, Explorer, www folder, Check updates, Install / Repair, Help, Quit.

## Your own config
Generated files are rebuilt every start. Edit the override files in `conf\user\` via the Config menu: `httpd.conf`, `php.ini`, `my.ini`. Settings also has PHP extensions and extra Apache modules (proxy, http2, ...).

## Notes
- MariaDB root has no password by default. If you set one (Shell: `mariadb-admin -uroot password NEW`), enter the same password in Settings > Accounts.
- Apache needs the Visual C++ runtime: https://aka.ms/vs/17/release/vc_redist.x64.exe
- If a download is blocked, drop the zips in `downloads\` or use **Import zip files...** in the install window.
- FTPS is explicit FTP over TLS (choose it in FileZilla or WinSCP). You can refuse plain FTP in Settings > Accounts.
- Command line: `ReClaude.exe service install|remove apache|mariadb` and `ReClaude.exe hosts sync` (administrator), `ReClaude.exe ports`, `ReClaude.exe setup`.
