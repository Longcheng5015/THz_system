"""sys_com_core -- messages from the lab programs to people: e-mail, Telegram messages and Telegram calls.

E-mail goes out through an SMTP account of the user's (Gmail by default). Each sender account is one JSON file in
%USERPROFILE%\\mail\\ (the folder the mail-send skill uses as well, same format):

    {"from": "name@gmail.com", "password_dpapi": "<hex>", "smtp_host": "smtp.gmail.com", "smtp_port": 465}

The password is an app password, encrypted with Windows DPAPI for the current Windows user (it cannot be decrypted
under another account or on another PC), and the file's access list names that user only. smtp_host / smtp_port are
optional for Gmail. A person writes an account file in a terminal, never a program: `--setup-mail` asks for the
address and the password (typed hidden) and tests the login. setup_command() gives that command line, for a GUI to
put on the clipboard.

    list_mail_accounts(problems)             usable sender accounts on this PC (valid, private, password decrypts)
    verify_mail_account(account)             log in once, send nothing          -> (ok, message)
    send_mail(account, to, subject, body)    send one message; never raises     -> (ok, message)
    parse_recipients(text)                   'a@x.org; b@y.org' -> ([valid], [invalid])

    python sys_com_core.py --setup-mail | --list | --verify ADDRESS | --selftest

Telegram messages go out through the user's own bot (made with @BotFather). Each bot is one JSON file in
%USERPROFILE%\\telegram\\ ({"bot": "<name>", "token_dpapi": "<hex>"}), the token encrypted and the file private like
the mail accounts; `--setup-telegram` writes it. Recipients are chat ids: a person's, after they pressed Start in the
bot, or a group's that the bot was added to. Telegram calls go through CallMeBot, a free third-party service (not
Telegram's own API): it calls a Telegram user (@username or +phone) who allowed it once by logging in with Telegram
at https://api2.callmebot.com/txt/auth.php (a /start to @CallMeBot_txtbot alone was not enough), and reads a short
text aloud (256 characters at most; the text passes through CallMeBot). The call channel is kept but not used by
the GUIs: in a test on 2026-12-21 CallMeBot accepted the call ('call queued') and no call or message came.

`--setup-call` notes the user to call in %USERPROFILE%\\callmebot\\users.json (no secret; private all the same).
Each channel is set up by a person in a terminal, as for mail: setup_command(channel) gives the command line and
setup_message(channel) the text for a GUI's Config. button ('mail', 'telegram' or 'call').

    list_telegram_bots(problems)             usable bots on this PC (valid, private, token decrypts)
    verify_telegram_bot(bot)                 ask Telegram who the bot is; nothing sent -> (ok, message)
    telegram_chats(bot)                      chats that wrote to the bot in the last 24 h -> (ok, [(id, name)])
    send_telegram(bot, chat_ids, text)       send; split past 4096 characters; never raises -> (ok, message)
    list_call_users()                        Telegram users set up for calls on this PC
    telegram_call(user, text)                CallMeBot call that speaks the text; never raises -> (ok, message)
    parse_chat_ids(text), parse_call_users(text)

    python sys_com_core.py --setup-telegram | --setup-call | --list-telegram | --telegram-chats BOT
                           | --test-telegram BOT CHAT_ID | --test-call USER

The password and token store needs Windows (DPAPI); elsewhere the list functions find nothing. Standard library only.
"""
from __future__ import annotations

import argparse
import ctypes
import getpass
import json
import mimetypes
import os
import re
import smtplib
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path

MAX_ATTACH_BYTES = 25 * 1024 * 1024      # Gmail's limit for all attachments together
KNOWN_SMTP = {'gmail.com': ('smtp.gmail.com', 465), 'googlemail.com': ('smtp.gmail.com', 465)}
SMTP_SSL_FACTORY = smtplib.SMTP_SSL      # port 465 (TLS from the start); replaced by fakes in the selftest
SMTP_FACTORY = smtplib.SMTP              # other ports: STARTTLS
_ADDRESS = re.compile(r'^[^@\s,;<>"]+@[^@\s,;<>"]+\.[^@\s,;<>"]+$')


@dataclass(frozen=True)
class MailAccount:
    address: str
    path: Path
    host: str
    port: int


def mail_dir() -> Path:
    """Folder of the account files; SYS_COM_MAIL_DIR overrides (tests)."""
    override = os.environ.get('SYS_COM_MAIL_DIR')
    return Path(override) if override else Path(os.environ.get('USERPROFILE') or Path.home()) / 'mail'


def is_valid_address(text: str) -> bool:
    return bool(_ADDRESS.match(text.strip()))


def parse_recipients(text: str) -> tuple[list[str], list[str]]:
    """Split on ; , or spaces; return (valid addresses, invalid entries)."""
    parts = [p for p in re.split(r'[;,\s]+', text or '') if p]
    return [p for p in parts if is_valid_address(p)], [p for p in parts if not is_valid_address(p)]


# ---- Windows DPAPI, the encryption PowerShell's ConvertFrom-SecureString uses without -Key ----
class _Blob(ctypes.Structure):
    _fields_ = [('cbData', ctypes.c_uint32), ('pbData', ctypes.c_void_p)]


def _dpapi(data: bytes, protect: bool) -> bytes:
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    buf = ctypes.create_string_buffer(data, len(data))
    inp, out = _Blob(len(data), ctypes.cast(buf, ctypes.c_void_p)), _Blob()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    fn.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                   ctypes.c_uint32, ctypes.POINTER(_Blob)]
    if not fn(ctypes.byref(inp), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError(ctypes.GetLastError(), 'DPAPI ' + ('encryption' if protect else 'decryption') + ' failed')
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def encrypt_password(password: str) -> str:
    """Hex of a DPAPI blob of the UTF-16LE text: the same as PowerShell's ConvertFrom-SecureString output."""
    return _dpapi(password.encode('utf-16-le'), protect=True).hex()


def decrypt_password(hex_text: str) -> str:
    text = _dpapi(bytes.fromhex(hex_text.strip()), protect=False).decode('utf-16-le')
    return ''.join(text.split())         # Google shows app passwords in groups of four


# ---- the access list: the Windows counterpart of mode 600 ----
def current_user() -> str:
    return f"{os.environ.get('USERDOMAIN', '')}\\{os.environ.get('USERNAME', '')}"


def _allowed_principals(paths: list[Path]) -> dict[str, list[str]]:
    """Principals of the 'Allow' entries of each file's access list, in one PowerShell call."""
    if not paths:
        return {}
    script = ("$env:SYS_COM_ACL_PATHS -split '\\|' | ForEach-Object { $f = $_; "
              "(Get-Acl -LiteralPath $f).Access | Where-Object { $_.AccessControlType -eq 'Allow' } | "
              "ForEach-Object { $f + [char]9 + $_.IdentityReference.Value } }")
    env = dict(os.environ, SYS_COM_ACL_PATHS='|'.join(str(p) for p in paths))
    res = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', script], capture_output=True,
                         text=True, env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    owners: dict[str, list[str]] = {str(p): [] for p in paths}
    for line in res.stdout.splitlines():
        path, _, who = line.partition('\t')
        if path in owners and who.strip():
            owners[path].append(who.strip())
    return owners


def make_private(path: Path, folder: bool = False) -> None:
    """Remove the inherited entries; the current user alone gets full access."""
    grant = f"{current_user()}:(OI)(CI)F" if folder else f"{current_user()}:(F)"
    subprocess.run(['icacls', str(path), '/inheritance:r', '/grant:r', grant], capture_output=True, check=True,
                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


# ---- accounts ----
def list_mail_accounts(problems: list | None = None, folder: Path | None = None) -> list[MailAccount]:
    """Usable sender accounts, sorted by address. Skipped files go to problems as (path, reason)."""
    folder = folder or mail_dir()
    if os.name != 'nt' or not folder.is_dir():
        return []
    files = sorted(folder.glob('*.json'))
    owners = _allowed_principals(files)
    found: dict[str, tuple[float, MailAccount]] = {}
    for f in files:
        try:
            cfg = json.loads(f.read_text(encoding='utf-8-sig'))
            address, hex_text = cfg['from'].strip(), cfg['password_dpapi']
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            _note(problems, f, 'not a mail account file')
            continue
        others = [o for o in owners.get(str(f), []) if o.lower() != current_user().lower()]
        if others or not owners.get(str(f)):
            _note(problems, f, f"readable by {', '.join(others) or 'nobody'}; write it again (--setup-mail)")
            continue
        try:
            if not decrypt_password(hex_text):
                raise ValueError('empty')
        except (OSError, ValueError, UnicodeDecodeError):
            _note(problems, f, 'the password does not decrypt (written under another Windows account or PC)')
            continue
        host = cfg.get('smtp_host') or KNOWN_SMTP.get(address.rpartition('@')[2].lower(), (None, None))[0]
        port = int(cfg.get('smtp_port') or KNOWN_SMTP.get(address.rpartition('@')[2].lower(), (None, 465))[1])
        if not host or not is_valid_address(address):
            _note(problems, f, 'no SMTP server for this address')
            continue
        account = MailAccount(address, f, host, port)
        key, mtime = address.lower(), f.stat().st_mtime
        if key not in found or mtime > found[key][0]:     # the same address twice: the newest file wins
            found[key] = (mtime, account)
    return sorted((a for _, a in found.values()), key=lambda a: a.address.lower())


def _note(problems, path, reason):
    if problems is not None:
        problems.append((path, reason))


def write_mail_account(address: str, password: str, host: str | None = None, port: int | None = None,
                       folder: Path | None = None) -> Path:
    """Write <address>.json with the password DPAPI-encrypted, in a folder and file only this user can read."""
    folder = folder or mail_dir()
    folder.mkdir(parents=True, exist_ok=True)
    make_private(folder, folder=True)
    cfg = {'from': address.strip(), 'password_dpapi': encrypt_password(''.join(password.split()))}
    if host:
        cfg['smtp_host'], cfg['smtp_port'] = host, int(port or 465)
    path = folder / f"{address.strip()}.json"
    path.write_text(json.dumps(cfg, indent=2), encoding='utf-8')
    make_private(path)
    return path


def _read_password(account: MailAccount) -> str:
    cfg = json.loads(account.path.read_text(encoding='utf-8-sig'))
    return decrypt_password(cfg['password_dpapi'])


def _connect(account: MailAccount, timeout: float):
    context = ssl.create_default_context()
    if account.port == 465:
        return SMTP_SSL_FACTORY(account.host, account.port, context=context, timeout=timeout)
    smtp = SMTP_FACTORY(account.host, account.port, timeout=timeout)
    smtp.starttls(context=context)
    return smtp


def verify_mail_account(account: MailAccount, timeout: float = 20) -> tuple[bool, str]:
    """Log in once and log out; nothing is sent. The password is read from the file and not kept."""
    try:
        password = _read_password(account)
        with _connect(account, timeout) as smtp:
            smtp.login(account.address, password)
        return True, f"login OK as {account.address} ({account.host}:{account.port})"
    except (smtplib.SMTPException, OSError, ValueError, KeyError) as e:
        return False, f"{account.address}: {type(e).__name__}: {e}"


def build_mail(sender: str, recipients: list[str], subject: str, body: str, attachments=()) -> EmailMessage:
    msg = EmailMessage()
    msg['From'], msg['To'], msg['Subject'] = sender, ', '.join(recipients), subject
    msg.set_content(body)
    for f in map(Path, attachments):
        ctype, enc = mimetypes.guess_type(f.name)
        if ctype is None or enc is not None:
            ctype = 'application/octet-stream'
        main_type, sub_type = ctype.split('/', 1)
        msg.add_attachment(f.read_bytes(), maintype=main_type, subtype=sub_type, filename=f.name)
    return msg


def send_mail(account: MailAccount, recipients: list[str], subject: str, body: str, attachments=(),
              timeout: float = 60) -> tuple[bool, str]:
    """Send one message. Returns (ok, message) and never raises for a mail problem; the password is never shown."""
    if not recipients:
        return False, 'no recipient'
    bad = [r for r in recipients if not is_valid_address(r)]
    if bad:
        return False, f"invalid recipient: {', '.join(bad)}"
    files = [Path(a) for a in attachments]
    missing = [str(f) for f in files if not f.is_file()]
    if missing:
        return False, f"attachment not found: {', '.join(missing)}"
    total = sum(f.stat().st_size for f in files)
    if total > MAX_ATTACH_BYTES:
        return False, f"attachments total {total} bytes > 25 MB"
    try:
        password = _read_password(account)
        msg = build_mail(account.address, recipients, subject, body, files)
        with _connect(account, timeout) as smtp:
            smtp.login(account.address, password)
            refused = smtp.send_message(msg, from_addr=account.address, to_addrs=recipients)
    except (smtplib.SMTPException, OSError, ValueError, KeyError) as e:
        return False, f"{type(e).__name__}: {e}"
    if refused:
        return False, f"refused by the server: {', '.join(refused)}"
    return True, f"sent to {', '.join(recipients)} from {account.address}"


SETUP_OPTIONS = {'mail': '--setup-mail', 'telegram': '--setup-telegram', 'call': '--setup-call'}
SETUP_STEPS = {    # step 3 and step 4 of setup_message()
    'mail': ('Enter the e-mail address and the app password (typed hidden). The password is stored encrypted for '
             'this Windows user, and the login is tested without sending anything.', 'list the account'),
    'telegram': ('Paste the token of your bot (typed hidden; a new bot: send /newbot to @BotFather in Telegram). '
                 'The token is stored encrypted for this Windows user and checked with Telegram. Then press Start in '
                 'the bot in Telegram: the command shows your chat id, which goes in the recipient box here.',
                 'list the bot'),
    'call': ('First allow CallMeBot to call you: in a browser, log in with Telegram at '
             'https://api2.callmebot.com/txt/auth.php (/start to @CallMeBot_txtbot alone is not enough). Then enter your '
             'Telegram @username or +<country code><number>; a test call is offered. CallMeBot is a free '
             'third-party service; the spoken text passes through it.', 'list it'),
}


def setup_command(channel: str = 'mail') -> str | None:
    """PowerShell command line that runs the setup of a channel ('mail', 'telegram', 'call') with this Python, for a
    GUI's Config. button to put on the clipboard (None in a packaged single-file program)."""
    if getattr(sys, 'frozen', False):
        return None
    return f'{_cli_prefix()} {SETUP_OPTIONS[channel]}'


def _cli_prefix() -> str:
    """The start of a PowerShell command line that runs this file with this Python."""
    return f'& "{sys.executable}" "{Path(__file__).resolve()}"'


def setup_message(channel: str = 'mail') -> str:
    """The text a GUI shows after putting setup_command(channel) on the clipboard."""
    command = setup_command(channel)
    if command is None:
        return ("The packaged program cannot run the setup. Run 'python func_cores/sys_com_core.py "
                f"{SETUP_OPTIONS[channel]}' from the source folder instead.")
    step3, step4 = SETUP_STEPS[channel]
    return (f'The setup command is on the clipboard:\n\n{command}\n\n1. Open a new PowerShell window.\n'
            f'2. Paste the command (right-click) and press Enter.\n3. {step3}\n4. Press Update here to {step4}.')


# ---- Telegram: messages through the user's own bot, calls through CallMeBot ----
TELEGRAM_API = 'https://api.telegram.org'             # replaced by a local fake server in the selftest
CALLMEBOT_CALL_URL = 'https://api.callmebot.com/start.php'
CALLMEBOT_LOGIN_URL = 'https://api2.callmebot.com/txt/auth.php'   # the call API's own link (login.php, in its docs, is not)
MAX_TELEGRAM_TEXT = 4096                              # Telegram's limit per message (UTF-16 units)
MAX_CALL_TEXT = 256                                   # CallMeBot cuts the spoken text there
_BOT_TOKEN = re.compile(r'^\d{5,}:[A-Za-z0-9_-]{30,}$')
_CHAT_ID = re.compile(r'^(-?\d{1,20}|@[A-Za-z][A-Za-z0-9_]{4,31})$')
_CALL_USER = re.compile(r'^(@[A-Za-z][A-Za-z0-9_]{4,31}|\+\d{6,15})$')


@dataclass(frozen=True)
class TelegramBot:
    name: str          # the bot's username, without '@'
    path: Path


def telegram_dir() -> Path:
    """Folder of the bot files; SYS_COM_TELEGRAM_DIR overrides (tests)."""
    override = os.environ.get('SYS_COM_TELEGRAM_DIR')
    return Path(override) if override else Path(os.environ.get('USERPROFILE') or Path.home()) / 'telegram'


def is_valid_bot_token(token: str) -> bool:
    return bool(_BOT_TOKEN.match(token.strip()))


def parse_chat_ids(text: str) -> tuple[list[str], list[str]]:
    """'123456789; -1001234567890' -> ([valid chat ids], [invalid entries]); a channel may be given as @name."""
    parts = [p for p in re.split(r'[;,\s]+', text or '') if p]
    return [p for p in parts if _CHAT_ID.match(p)], [p for p in parts if not _CHAT_ID.match(p)]


def parse_call_users(text: str) -> tuple[list[str], list[str]]:
    """'@user; +4512345678' -> ([valid], [invalid]): Telegram usernames with '@', phone numbers with '+' and country code."""
    parts = [p for p in re.split(r'[;,\s]+', text or '') if p]
    return [p for p in parts if _CALL_USER.match(p)], [p for p in parts if not _CALL_USER.match(p)]


def list_telegram_bots(problems: list | None = None, folder: Path | None = None) -> list[TelegramBot]:
    """Usable bots, sorted by name. Skipped files go to problems as (path, reason)."""
    folder = folder or telegram_dir()
    if os.name != 'nt' or not folder.is_dir():
        return []
    files = sorted(folder.glob('*.json'))
    owners = _allowed_principals(files)
    found: dict[str, tuple[float, TelegramBot]] = {}
    for f in files:
        try:
            cfg = json.loads(f.read_text(encoding='utf-8-sig'))
            name, hex_text = cfg['bot'].strip().lstrip('@'), cfg['token_dpapi']
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            _note(problems, f, 'not a Telegram bot file')
            continue
        others = [o for o in owners.get(str(f), []) if o.lower() != current_user().lower()]
        if others or not owners.get(str(f)):
            _note(problems, f, f"readable by {', '.join(others) or 'nobody'}; write it again (--setup-telegram)")
            continue
        try:
            if not is_valid_bot_token(decrypt_password(hex_text)):
                raise ValueError('not a bot token')
        except (OSError, ValueError, UnicodeDecodeError):
            _note(problems, f, 'the token does not decrypt (written under another Windows account or PC)')
            continue
        key, mtime = name.lower(), f.stat().st_mtime
        if key not in found or mtime > found[key][0]:     # the same bot twice: the newest file wins
            found[key] = (mtime, TelegramBot(name, f))
    return sorted((b for _, b in found.values()), key=lambda b: b.name.lower())


def write_telegram_bot(name: str, token: str, folder: Path | None = None) -> Path:
    """Write <bot name>.json with the token DPAPI-encrypted, in a folder and file only this user can read."""
    folder = folder or telegram_dir()
    folder.mkdir(parents=True, exist_ok=True)
    make_private(folder, folder=True)
    name = name.strip().lstrip('@')
    path = folder / f'{name}.json'
    path.write_text(json.dumps({'bot': name, 'token_dpapi': encrypt_password(token.strip())}, indent=2),
                    encoding='utf-8')
    make_private(path)
    return path


def _read_token(bot: TelegramBot) -> str:
    return decrypt_password(json.loads(bot.path.read_text(encoding='utf-8-sig'))['token_dpapi'])


def _telegram(token: str, method: str, params: dict | None = None, timeout: float = 20):
    """One Bot API call; returns its 'result'. Raises RuntimeError with Telegram's description, never the token."""
    request = urllib.request.Request(f'{TELEGRAM_API}/bot{token}/{method}',
                                     data=json.dumps(params or {}).encode('utf-8'),
                                     headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            reply = json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as e:            # Telegram answers errors with a JSON body too
        try:
            reply = json.loads(e.read().decode('utf-8'))
        except (OSError, ValueError):
            raise RuntimeError(f'HTTP {e.code}') from None
    except (OSError, ValueError) as e:             # no connection, timeout, not JSON
        raise RuntimeError(f'{type(e).__name__}: {e}'.replace(token, '<token>')) from None
    if not isinstance(reply, dict) or not reply.get('ok'):
        reply = reply if isinstance(reply, dict) else {}
        raise RuntimeError(f"{reply.get('error_code', '?')} {reply.get('description', 'no description')}")
    return reply.get('result')


def verify_telegram_bot(bot: TelegramBot, timeout: float = 20) -> tuple[bool, str]:
    """Ask Telegram who the bot is (getMe); nothing is sent to anybody."""
    try:
        me = _telegram(_read_token(bot), 'getMe', timeout=timeout)
        return True, f"bot @{me.get('username')} answers"
    except (RuntimeError, OSError, ValueError, KeyError, AttributeError) as e:
        return False, f'@{bot.name}: {e}'


def telegram_chats(bot: TelegramBot, timeout: float = 20):
    """Chats that wrote to the bot in the last 24 h (Telegram keeps updates that long) -> (ok, [(chat id, name)])."""
    try:
        updates = _telegram(_read_token(bot), 'getUpdates', {'timeout': 0}, timeout=timeout)
    except (RuntimeError, OSError, ValueError, KeyError) as e:
        return False, f'@{bot.name}: {e}'
    chats = {}
    for update in updates or []:
        for key in ('message', 'edited_message', 'channel_post', 'my_chat_member'):
            chat = (update.get(key) or {}).get('chat')
            if chat:
                name = (chat.get('title') or ' '.join(filter(None, (chat.get('first_name'), chat.get('last_name'))))
                        or chat.get('username') or '')
                chats[str(chat['id'])] = f"{name} ({chat.get('type')})"
    return True, sorted(chats.items())


def _split_text(text: str, limit: int = MAX_TELEGRAM_TEXT) -> list[str]:
    """Pieces of at most `limit` UTF-16 units, cut at line ends where possible."""
    def units(s):
        return len(s.encode('utf-16-le')) // 2
    pieces, current = [], ''
    for line in text.splitlines(keepends=True):
        while units(line) > limit:                     # one line longer than a message: cut it
            n = limit
            while units(line[:n]) > limit:
                n -= 1
            if current:
                pieces.append(current)
                current = ''
            pieces.append(line[:n])
            line = line[n:]
        if current and units(current + line) > limit:
            pieces.append(current)
            current = ''
        current += line
    if current:
        pieces.append(current)
    return [p.rstrip('\n') for p in pieces if p.strip()]


def send_telegram(bot: TelegramBot, chat_ids: list[str], text: str, timeout: float = 60) -> tuple[bool, str]:
    """Send text to each chat, as several messages past 4096 characters. Never raises; the token is never shown."""
    chat_ids = [str(c).strip() for c in chat_ids]
    if not chat_ids:
        return False, 'no chat id'
    bad = [c for c in chat_ids if not _CHAT_ID.match(c)]
    if bad:
        return False, f"invalid chat id: {', '.join(bad)}"
    if not text.strip():
        return False, 'empty message'
    try:
        token = _read_token(bot)
    except (OSError, ValueError, KeyError) as e:
        return False, f'@{bot.name}: {type(e).__name__}: {e}'
    pieces, sent, failed = _split_text(text), [], []
    for chat in chat_ids:
        try:
            for piece in pieces:
                _telegram(token, 'sendMessage', {'chat_id': chat, 'text': piece}, timeout=timeout)
            sent.append(chat)
        except RuntimeError as e:
            failed.append(f'{chat}: {e}')
    parts = f' in {len(pieces)} messages' if len(pieces) > 1 else ''
    if failed:
        return False, f"NOT sent to {'; '.join(failed)}" + (f"; sent to {', '.join(sent)}" if sent else '')
    return True, f"sent to {', '.join(sent)} by @{bot.name}{parts}"


def telegram_call(user: str, text: str, lang: str | None = None, repeat: int | None = None,
                  timeout: float = 90) -> tuple[bool, str]:
    """Have CallMeBot call a Telegram user and read `text` aloud (cut at 256 characters). Never raises.

    `user` is '@username' or '+<country code><number>'; that user must have allowed CallMeBot once (logged in with
    Telegram at CALLMEBOT_LOGIN_URL). `lang` is a Google 'Standard' voice such as 'en-GB-Standard-B' (default English); `repeat`
    how often the text is spoken (CallMeBot's default 2). CallMeBot also sends the text as a Telegram message. Its
    replies are not documented: one starting with 'ERROR' (e.g. 'ERROR: User ... has wrong format') or saying
    'not authorized' (e.g. '... Phone number converted to UserID:-1 ... Warning! User not authorized.') is a
    failure; any other reply means that CallMeBot accepted the request, and its text is returned."""
    user = (user or '').strip()
    if not _CALL_USER.match(user):
        return False, f"invalid Telegram user for a call: {user or '(empty)'} (use @username or +<country code><number>)"
    if not (text or '').strip():
        return False, 'empty call text'
    params = {'text': text.strip()[:MAX_CALL_TEXT]}
    if lang:
        params['lang'] = lang
    if repeat:
        params['rpt'] = int(repeat)
    # CallMeBot reads the user as written: '+' and '@' must stay literal ('%2B45...' is refused as a wrong format)
    query = f"user={urllib.parse.quote(user, safe='@+')}&{urllib.parse.urlencode(params)}"
    try:
        with urllib.request.urlopen(f'{CALLMEBOT_CALL_URL}?{query}', timeout=timeout) as resp:
            body = resp.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return False, f'CallMeBot: HTTP {e.code} {e.reason}'
    except OSError as e:
        return False, f'CallMeBot: {type(e).__name__}: {e}'
    body = re.sub(r'(?is)<(script|style)\b.*?</\1>', ' ', body)
    links = [urllib.parse.urljoin(CALLMEBOT_CALL_URL, h) for h in re.findall(r'(?i)<a\b[^>]*\bhref=["\']([^"\']+)', body)]
    reply = ' '.join(re.sub(r'<[^>]+>', ' ', body).split())[:600]
    if reply.upper().startswith('ERROR'):
        return False, f'CallMeBot: {reply}'
    if re.search(r'not authori[sz]ed', reply, re.I):
        hint = (f' | Allow CallMeBot to call you: open {links[0] if links else CALLMEBOT_LOGIN_URL} in a browser and '
                f'log in with Telegram (a /start to @CallMeBot_txtbot alone is not enough).')
        if user.startswith('+'):
            hint += ' With a phone number CallMeBot must also find your Telegram account by it; else use your @username.'
        return False, f'CallMeBot: {reply}{hint}'
    return True, f'call to {user} requested; CallMeBot: {reply or "(empty reply)"}'


def callmebot_dir() -> Path:
    """Folder of users.json; SYS_COM_CALLMEBOT_DIR overrides (tests)."""
    override = os.environ.get('SYS_COM_CALLMEBOT_DIR')
    return Path(override) if override else Path(os.environ.get('USERPROFILE') or Path.home()) / 'callmebot'


def list_call_users(folder: Path | None = None) -> list[str]:
    """Telegram users set up for calls on this PC (--setup-call), oldest first."""
    try:
        users = json.loads(((folder or callmebot_dir()) / 'users.json').read_text(encoding='utf-8-sig'))['users']
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return [u for u in users if isinstance(u, str) and _CALL_USER.match(u)]


def write_call_user(user: str, folder: Path | None = None) -> Path:
    """Add a user to users.json (once; Telegram usernames ignore case), in a folder and file only this user can read."""
    folder = folder or callmebot_dir()
    folder.mkdir(parents=True, exist_ok=True)
    make_private(folder, folder=True)
    user = user.strip()
    users = [u for u in list_call_users(folder) if u.lower() != user.lower()] + [user]
    path = folder / 'users.json'
    path.write_text(json.dumps({'users': users}, indent=2), encoding='utf-8')
    make_private(path)
    return path


# ---- command line ----
def setup_interactive() -> int:
    print('Set up an e-mail account for the notifications of the lab programs.')
    print('Gmail: turn on 2-Step Verification for the Google account, then create an app password at')
    print('https://myaccount.google.com/apppasswords and copy its 16 letters (not the Google password).')
    print(f'The account file goes to {mail_dir()}; only this Windows account on this PC can read it.\n')
    address = input('E-mail address: ').strip()
    if not is_valid_address(address):
        print('Not an e-mail address; nothing written.')
        return 1
    host, port = KNOWN_SMTP.get(address.rpartition('@')[2].lower(), (None, None))
    if host is None:
        host = input('SMTP server of this provider (for example smtp.example.com): ').strip()
        port = int(input('SMTP port [465]: ').strip() or 465)
        if not host:
            print('No SMTP server; nothing written.')
            return 1
    password = getpass.getpass('App password (typed hidden; spaces are fine): ')
    if not ''.join(password.split()):
        print('No password; nothing written.')
        return 1
    path = write_mail_account(address, password, None if address.rpartition('@')[2].lower() in KNOWN_SMTP else host,
                              port)
    del password
    print(f'Written: {path}')
    account = MailAccount(address, path, host, int(port))
    ok, message = verify_mail_account(account)
    print(('Login test (nothing sent): ' + message) if ok else ('Login test FAILED: ' + message))
    print('In the program, press Update to list the account.' if ok else
          'Check the address and the app password, then run this command again.')
    return 0 if ok else 1


def _print_chats(bot: TelegramBot, ok: bool, chats) -> None:
    if not ok:
        print(f'Could not read the chats: {chats}')
    elif not chats:
        print(f'No chat found. In Telegram, send /start to @{bot.name} (for a group: add the bot to it and send '
              f'/start@{bot.name} there), then within 24 hours run:\n  {_cli_prefix()} --telegram-chats {bot.name}')
    else:
        print('Chats that wrote to the bot (chat id, name):')
        for chat_id, name in chats:
            print(f'  {chat_id}  {name}')


def setup_telegram_interactive() -> int:
    print('Set up a Telegram bot for the notifications of the lab programs.')
    print('Create the bot in Telegram with @BotFather (/newbot) and copy the token it gives (123456789:AA...).')
    print(f'The bot file goes to {telegram_dir()}; only this Windows account on this PC can read it.\n')
    token = getpass.getpass('Bot token (typed hidden): ').strip()
    if not is_valid_bot_token(token):
        print('Not a bot token (digits, a colon, then about 35 letters, digits, - or _); nothing written.')
        return 1
    try:
        me = _telegram(token, 'getMe')
    except RuntimeError as e:
        print(f'Telegram did not accept the token ({e}); nothing written.')
        return 1
    path = write_telegram_bot(me['username'], token)
    del token
    bot = TelegramBot(me['username'], path)
    print(f'Written: {path} (bot @{bot.name})')
    input(f'\nIn Telegram, open @{bot.name} and press Start (or send it any message), then press Enter here... ')
    ok, chats = telegram_chats(bot)
    _print_chats(bot, ok, chats)
    if ok and chats:
        print('Enter a chat id in the program to send notifications there. To send a test message, run:')
        print(f'  {_cli_prefix()} --test-telegram {bot.name} {chats[0][0]}')
    return 0


def setup_call_interactive() -> int:
    print('Set up Telegram calls for the notifications of the lab programs.')
    print('The calls come from CallMeBot, a free third-party service (not Telegram itself). The text it speaks passes')
    print('through it, so the programs give it only a short status line.')
    print(f'1. In a browser, open {CALLMEBOT_LOGIN_URL} and log in with Telegram (confirm the login in the')
    print("   chat 'Telegram' in the app) to allow it to call you; /start to @CallMeBot_txtbot alone is not enough.")
    print('   It calls only that account.')
    print('2. Telegram > Settings > Privacy and Security > Calls: Everybody, or My Contacts with @CallMeBot_API')
    print('   added to your contacts.')
    print('3. Below, give your Telegram username (Settings > Username; best) or your phone number with the country')
    print('   code. A phone number works only if CallMeBot finds your Telegram account by it.')
    print('Note from CallMeBot: the Telegram app on iPhone may not play the voice of these calls.\n')
    user = input('Telegram @username or +<country code><number>: ').strip()
    if user[:1].isalpha():
        user = '@' + user
    if not _CALL_USER.match(user):
        print('Neither a Telegram username (@ and 5-32 letters, digits or _) nor a phone number (+ and 6-15 digits); '
              'nothing written.')
        return 1
    path = write_call_user(user)
    print(f'Written: {path} ({user})')
    if input('Make a test call now? [y/N]: ').strip().lower() in ('y', 'yes'):
        ok, message = telegram_call(user, 'This is a test call from the lab programs. Nothing is wrong.')
        print(('Test call: ' if ok else 'Test call FAILED: ') + message)
        if ok:
            print('If the phone did not ring, check steps 1 and 2 above.')
    print('In the program, press Update to list it.')
    return 0


def _telegram_cli(args) -> int:
    problems: list = []
    bots = list_telegram_bots(problems)
    if args.list_telegram:
        for b in bots:
            print(f'@{b.name}  ({b.path.name})')
        for path, reason in problems:
            print(f'skipped {path.name}: {reason}')
        if not bots:
            print(f'no usable bot in {telegram_dir()}')
        users = list_call_users()
        print('call users (CallMeBot): ' + (', '.join(users) if users else f'none in {callmebot_dir()}'))
        return 0
    name = (args.telegram_chats or args.test_telegram[0]).strip().lstrip('@')
    match = [b for b in bots if b.name.lower() == name.lower()]
    if not match:
        print(f'no usable bot @{name} in {telegram_dir()}')
        return 2
    if args.telegram_chats:
        ok, chats = telegram_chats(match[0])
        _print_chats(match[0], ok, chats)
        return 0 if ok else 4
    ok, message = send_telegram(match[0], [args.test_telegram[1]], 'Test message from the lab programs (sys_com_core).')
    print(message)
    return 0 if ok else 4


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    ap = argparse.ArgumentParser(prog='sys_com_core.py', description='E-mail accounts and Telegram bots for the lab programs.')
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument('--setup-mail', action='store_true', help='write a sender account (asks; password hidden)')
    group.add_argument('--list', action='store_true', help='list the usable sender accounts on this PC')
    group.add_argument('--verify', metavar='ADDRESS', help='log in with one account, send nothing')
    group.add_argument('--setup-telegram', action='store_true', help='write a Telegram bot (asks; token hidden)')
    group.add_argument('--setup-call', action='store_true', help='note the Telegram user to call (CallMeBot)')
    group.add_argument('--list-telegram', action='store_true', help='list the usable Telegram bots on this PC')
    group.add_argument('--telegram-chats', metavar='BOT', help='chats that wrote to the bot in the last 24 h (chat ids)')
    group.add_argument('--test-telegram', nargs=2, metavar=('BOT', 'CHAT_ID'), help='send one test message')
    group.add_argument('--test-call', metavar='USER', help='CallMeBot test call to a Telegram username (the @ may be left '
                       "out; PowerShell needs '@name' in quotes) or +<country code><number>")
    group.add_argument('--selftest', action='store_true')
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.setup_mail:
        return setup_interactive()
    if args.setup_telegram:
        return setup_telegram_interactive()
    if args.setup_call:
        return setup_call_interactive()
    if args.list_telegram or args.telegram_chats or args.test_telegram:
        return _telegram_cli(args)
    if args.test_call:
        user = args.test_call.strip()
        if user[:1].isalpha():
            user = '@' + user
        ok, message = telegram_call(user, 'This is a test call from the lab programs. Nothing is wrong.')
        print(message)
        return 0 if ok else 4
    problems: list = []
    accounts = list_mail_accounts(problems)
    if args.list:
        for a in accounts:
            print(f'{a.address}  ({a.host}:{a.port}, {a.path.name})')
        for path, reason in problems:
            print(f'skipped {path.name}: {reason}')
        if not accounts:
            print(f'no usable account in {mail_dir()}')
        return 0
    match = [a for a in accounts if a.address.lower() == args.verify.strip().lower()]
    if not match:
        print(f'no usable account {args.verify} in {mail_dir()}')
        return 2
    ok, message = verify_mail_account(match[0])
    print(message)
    return 0 if ok else 4


# ---- selftest: no network, no real account ----
def selftest() -> int:
    global SMTP_SSL_FACTORY, SMTP_FACTORY
    import time
    passed = failed = 0
    secret = 'abcd efgh ijkl mnop'
    log = []

    def ck(name, got, want):
        nonlocal passed, failed
        if got == want:
            passed += 1
        else:
            failed += 1
            print(f'FAIL: {name} (got {got!r}, want {want!r})')

    class FakeSMTP:
        bad_login = False
        refuse = False

        def __init__(self, host, port, context=None, timeout=None):
            self.host, self.port, self.tls = host, port, context is not None

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def starttls(self, context=None):
            self.tls = True

        def login(self, user, password):
            if FakeSMTP.bad_login:
                raise smtplib.SMTPAuthenticationError(535, b'5.7.8 Username and Password not accepted')
            log.append(('login', self.host, self.port, self.tls, user, password))

        def send_message(self, msg, from_addr=None, to_addrs=None):
            log.append(('send', msg, list(to_addrs)))
            return {to_addrs[0]: (550, b'no such user')} if FakeSMTP.refuse else {}

    saved = SMTP_SSL_FACTORY, SMTP_FACTORY, os.environ.get('SYS_COM_MAIL_DIR')
    SMTP_SSL_FACTORY = SMTP_FACTORY = FakeSMTP
    with tempfile.TemporaryDirectory(prefix='sys_com_st_') as tmp:
        folder = Path(tmp) / 'mail'
        os.environ['SYS_COM_MAIL_DIR'] = str(folder)
        p_gmail = write_mail_account('me@gmail.com', secret)
        p_other = write_mail_account('lab@example.org', 'pw 1', host='smtp.example.org', port=587)
        old = folder / 'old_copy.json'                     # an older file for the same address: the newer one wins
        old.write_text(p_gmail.read_text(encoding='utf-8'), encoding='utf-8')
        make_private(old)
        os.utime(old, (time.time() - 3600, time.time() - 3600))
        (folder / 'open.json').write_text(json.dumps({'from': 'open@gmail.com', 'password_dpapi':
                                                     encrypt_password('x')}), encoding='utf-8')
        subprocess.run(['icacls', str(folder / 'open.json'), '/grant', '*S-1-5-32-545:(R)'], capture_output=True)
        (folder / 'broken.json').write_text('{not json', encoding='utf-8')
        make_private(folder / 'broken.json')
        (folder / 'foreign.json').write_text(json.dumps({'from': 'x@gmail.com', 'password_dpapi': '00' * 40}),
                                             encoding='utf-8')
        make_private(folder / 'foreign.json')
        problems = []
        accounts = list_mail_accounts(problems)
        ck('accounts listed, sorted, one per address', [a.address for a in accounts], ['lab@example.org', 'me@gmail.com'])
        ck('the newest file of an address wins', [a.path.name for a in accounts if a.address == 'me@gmail.com'],
           ['me@gmail.com.json'])
        reasons = {p.name: r for p, r in problems}
        ck('a file others can read is skipped', 'readable by' in reasons.get('open.json', ''), True)
        ck('a broken file is skipped', reasons.get('broken.json'), 'not a mail account file')
        ck('a password from another account or PC is skipped', 'does not decrypt' in reasons.get('foreign.json', ''), True)
        gmail = [a for a in accounts if a.address == 'me@gmail.com'][0]
        other = [a for a in accounts if a.address == 'lab@example.org'][0]
        ck('Gmail server from the address', (gmail.host, gmail.port), ('smtp.gmail.com', 465))
        ck('own server from the file', (other.host, other.port), ('smtp.example.org', 587))
        ok, msg = verify_mail_account(gmail)
        ck('verify logs in with the decrypted password, spaces removed', (ok, log[-1][4:]), (True, ('me@gmail.com', 'abcdefghijklmnop')))
        ck('verify sends nothing', [e for e in log if e[0] == 'send'], [])
        verify_mail_account(other)
        ck('port 587: STARTTLS before the login', log[-1][1:4], ('smtp.example.org', 587, True))
        FakeSMTP.bad_login = True
        ok, msg = verify_mail_account(gmail)
        ck('a refused login is reported, not raised', (ok, 'SMTPAuthenticationError' in msg), (False, True))
        FakeSMTP.bad_login = False
        att = Path(tmp) / 'scanlog.txt'
        att.write_text('log', encoding='utf-8')
        ok, msg = send_mail(gmail, ['to@example.com'], 'Scan finished 報告', 'Mode : THz_Scan\n第一行\n', [att])
        sent = log[-1]
        ck('send: ok', ok, True)
        ck('send: recipients, subject, body, attachment',
           (sent[2], sent[1]['Subject'], '第一行' in sent[1].get_body().get_content(),
            [p.get_filename() for p in sent[1].iter_attachments()]),
           (['to@example.com'], 'Scan finished 報告', True, ['scanlog.txt']))
        n = len(log)
        ck('invalid recipient refused before connecting', (send_mail(gmail, ['nobody'], 's', 'b')[0], len(log)), (False, n))
        ck('missing attachment refused', send_mail(gmail, ['to@example.com'], 's', 'b', [Path(tmp) / 'no.pdf'])[0], False)
        big = Path(tmp) / 'big.bin'
        with open(big, 'wb') as fh:
            fh.truncate(MAX_ATTACH_BYTES + 1)
        ck('over 25 MB refused', send_mail(gmail, ['to@example.com'], 's', 'b', [big])[0], False)
        FakeSMTP.refuse = True
        ck('a recipient refused by the server is reported', send_mail(gmail, ['to@example.com'], 's', 'b')[0], False)
        FakeSMTP.refuse = False
        ck('recipients parsed', parse_recipients('a@x.org; b@y.org, bad  c@z.de'), (['a@x.org', 'b@y.org', 'c@z.de'], ['bad']))
        cmd = setup_command() or ''
        ck('setup command runs this file with --setup-mail', (cmd.startswith('& "'), cmd.endswith('sys_com_core.py" --setup-mail')),
           (True, True))
        ps = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command',
                             "ConvertTo-SecureString 'p q r' -AsPlainText -Force | ConvertFrom-SecureString"],
                            capture_output=True, text=True)
        ck('the mail-send skill format (PowerShell DPAPI) decrypts', decrypt_password(ps.stdout) if ps.returncode == 0 else ps.stderr, 'pqr')
        text = ''.join(p.read_text(encoding='utf-8') for p in (p_gmail, p_other))
        ck('passwords not in the files in clear', any(s in text for s in (secret, secret.replace(' ', ''), 'pw 1')), False)
        _selftest_telegram(ck, Path(tmp))
    SMTP_SSL_FACTORY, SMTP_FACTORY = saved[0], saved[1]
    if saved[2] is None:
        os.environ.pop('SYS_COM_MAIL_DIR', None)
    else:
        os.environ['SYS_COM_MAIL_DIR'] = saved[2]
    print(f'selftest: {passed} passed, {failed} failed')
    return 0 if failed == 0 else 1


def _selftest_telegram(ck, tmp: Path) -> None:
    """Telegram and CallMeBot against a local fake server (127.0.0.1): no network, no real bot or user."""
    global TELEGRAM_API, CALLMEBOT_CALL_URL
    import contextlib
    import http.server
    import io
    import threading
    token = '123456789:' + 'A' * 35
    calls = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _reply(self, code, obj=None, html=None):
            body = (json.dumps(obj) if obj is not None else html).encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', 'application/json' if obj is not None else 'text/html')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):                                   # CallMeBot: reads the user as written, not decoded
            query = urllib.parse.urlsplit(self.path).query
            params = dict(urllib.parse.parse_qsl(query))
            params['user'] = dict(p.partition('=')[::2] for p in query.split('&')).get('user', '')
            calls.append(('call', params))
            if not re.match(r'^(@\w+|\+\d+)$', params['user']):
                return self._reply(200, html=f"ERROR: User {params['user']} has wrong format. How to use CallMeBot API")
            if params['user'] == '+4599999999':             # as CallMeBot answered a number not allowed (2026-12-21)
                return self._reply(200, html='<p>Checking Authorization for +4599999999...</p><p>Using bot: '
                                   '@CallMeBot_API</p><p>Phone number converted to UserID:-1</p><p>Authorization '
                                   'for phone +4599999999 not found.</p><p>Warning! User not authorized. <a href='
                                   '"https://api2.callmebot.com/txt/auth.php">Click here to authorize</a></p>')
            if params['user'] == '@new_user':               # as CallMeBot answered a username not allowed (2026-12-21)
                return self._reply(200, html='<p>Checking Authorization for @new_user...</p><p>Using bot: @CallMeBot_API'
                                   '</p><p>Authorization for user @new_user is not received.</p><p>Warning! User not '
                                   'authorized. <a href="/authorize.php?user=new_user">Click here to authorize '
                                   'CallMeBot to contact you.</a></p>')    # the link: a stand-in (not seen yet)
            if params['user'] == '@error_user':
                return self._reply(200, html='ERROR: Telegram call failed')
            self._reply(200, html='<html><head><style>p {}</style></head><body><p>Call queued</p></body></html>')

        def do_POST(self):                                  # Bot API
            params = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))) or b'{}')
            tok, _, method = self.path.lstrip('/').partition('/')
            if tok != 'bot' + token:
                return self._reply(401, {'ok': False, 'error_code': 401, 'description': 'Unauthorized'})
            calls.append((method, params))
            if method == 'getMe':
                return self._reply(200, {'ok': True, 'result': {'id': 1, 'is_bot': True, 'username': 'lab_notify_bot'}})
            if method == 'getUpdates':
                return self._reply(200, {'ok': True, 'result': [
                    {'update_id': 1, 'message': {'chat': {'id': 111, 'type': 'private', 'first_name': 'Lab'}}},
                    {'update_id': 2, 'my_chat_member': {'chat': {'id': -1001234567890, 'type': 'supergroup',
                                                                 'title': 'Group'}}}]})
            if method == 'sendMessage' and params.get('chat_id') == '222':
                return self._reply(403, {'ok': False, 'error_code': 403, 'description': 'Forbidden: bot was blocked by the user'})
            if method == 'sendMessage':
                return self._reply(200, {'ok': True, 'result': {'message_id': len(calls)}})
            return self._reply(404, {'ok': False, 'error_code': 404, 'description': 'Not Found'})

    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    saved = (TELEGRAM_API, CALLMEBOT_CALL_URL, os.environ.get('SYS_COM_TELEGRAM_DIR'),
             os.environ.get('SYS_COM_CALLMEBOT_DIR'))
    TELEGRAM_API = f'http://127.0.0.1:{server.server_port}'
    CALLMEBOT_CALL_URL = TELEGRAM_API + '/start.php'
    folder = tmp / 'telegram'
    os.environ['SYS_COM_TELEGRAM_DIR'] = str(folder)
    os.environ['SYS_COM_CALLMEBOT_DIR'] = str(tmp / 'callmebot')
    try:
        ck('bot tokens recognised', [is_valid_bot_token(t) for t in (token, '12345:short', 'no token')], [True, False, False])
        path = write_telegram_bot('@lab_notify_bot', token)
        (folder / 'broken.json').write_text('{not json', encoding='utf-8')
        make_private(folder / 'broken.json')
        (folder / 'foreign.json').write_text(json.dumps({'bot': 'x_bot', 'token_dpapi': '00' * 40}), encoding='utf-8')
        make_private(folder / 'foreign.json')
        (folder / 'open.json').write_text(json.dumps({'bot': 'open_bot', 'token_dpapi': encrypt_password(token)}),
                                          encoding='utf-8')
        subprocess.run(['icacls', str(folder / 'open.json'), '/grant', '*S-1-5-32-545:(R)'], capture_output=True)
        problems = []
        bots = list_telegram_bots(problems)
        reasons = {p.name: r for p, r in problems}
        ck('telegram: the bot is listed, without its @', [b.name for b in bots], ['lab_notify_bot'])
        ck('telegram: broken, foreign and readable files are skipped',
           (reasons.get('broken.json'), 'does not decrypt' in reasons.get('foreign.json', ''),
            'readable by' in reasons.get('open.json', '')), ('not a Telegram bot file', True, True))
        ck('telegram: the token is not in the file in clear', token.split(':')[1] in path.read_text(encoding='utf-8'), False)
        bot = bots[0]
        ck('telegram: verify asks getMe and sends nothing', (verify_telegram_bot(bot)[0], [c[0] for c in calls]),
           (True, ['getMe']))
        wrong = TelegramBot('wrong_bot', write_telegram_bot('wrong_bot', '987654321:' + 'B' * 35))
        ok, msg = verify_telegram_bot(wrong)
        ck('telegram: a refused token is reported, the token not shown', (ok, '401' in msg, 'B' * 35 in msg),
           (False, True, False))
        ck('telegram: chats that wrote to the bot', telegram_chats(bot),
           (True, [('-1001234567890', 'Group (supergroup)'), ('111', 'Lab (private)')]))
        n = len(calls)
        ok, msg = send_telegram(bot, ['111', '-1001234567890'], 'Scan finished 掃描完成\nMode        : THz_Scan\n')
        sent = [p for m, p in calls[n:] if m == 'sendMessage']
        ck('telegram: one message to each chat, the text unchanged',
           (ok, [s['chat_id'] for s in sent], sent[0]['text'] if sent else None),
           (True, ['111', '-1001234567890'], 'Scan finished 掃描完成\nMode        : THz_Scan'))
        n = len(calls)
        long_text = '\n'.join(f'[{i:05d}] ' + 'x' * 90 for i in range(200))
        ok, msg = send_telegram(bot, ['111'], long_text)
        parts = [p['text'] for m, p in calls[n:] if m == 'sendMessage']
        ck('telegram: a long text goes as several messages within the limit, cut at line ends, nothing lost',
           (ok, len(parts) > 1, all(len(p) <= MAX_TELEGRAM_TEXT for p in parts), '\n'.join(parts) == long_text),
           (True, True, True, True))
        ck('telegram: one overlong line is cut too (UTF-16 units)', [len(p) for p in _split_text('y' * 9000)],
           [4096, 4096, 808])
        n = len(calls)
        ck('telegram: an invalid chat id is refused before sending', (send_telegram(bot, ['abc'], 't')[0], len(calls)),
           (False, n))
        ok, msg = send_telegram(bot, ['222', '111'], 'x')
        ck('telegram: a refused chat is reported, the others still get it',
           (ok, 'blocked' in msg, 'sent to 111' in msg), (False, True, True))
        ck('telegram: an empty text is refused', send_telegram(bot, ['111'], '  ')[0], False)
        ck('telegram: chat ids parsed', parse_chat_ids('111; -1001234567890, @lab_channel bad'),
           (['111', '-1001234567890', '@lab_channel'], ['bad']))
        ck('call: users parsed', parse_call_users('@me_user +4512345678 me 12345'),
           (['@me_user', '+4512345678'], ['me', '12345']))
        n = len(calls)
        ok, msg = telegram_call('+4512345678', 'OPTP v4.8: scan error. ' + 'z' * 400, lang='en-GB-Standard-B', repeat=3)
        query = calls[-1][1] if len(calls) > n and calls[-1][0] == 'call' else {}
        ck('call: the phone number keeps its +, the text is cut at 256, voice and repeats passed',
           (ok, query.get('user'), len(query.get('text', '')), query.get('lang'), query.get('rpt')),
           (True, '+4512345678', 256, 'en-GB-Standard-B', '3'))
        ck("call: CallMeBot's reply is reported as text", msg.endswith('CallMeBot: Call queued'), True)
        ok, msg = telegram_call('@me_user', 'x')
        ck('call: a username keeps its @', (ok, calls[-1][1].get('user')), (True, '@me_user'))
        with contextlib.redirect_stdout(io.StringIO()):
            code = main(['--test-call', 'me_user'])
        ck('--test-call: the @ may be left out', (code, calls[-1][1].get('user')), (0, '@me_user'))
        ok, msg = telegram_call('@error_user', 'x')
        ck('call: an ERROR reply is a failure, with its text', (ok, msg), (False, 'CallMeBot: ERROR: Telegram call failed'))
        ok, msg = telegram_call('+4599999999', 'x')
        ck("call: 'User not authorized' is a failure, with how to allow CallMeBot",
           (ok, 'UserID:-1' in msg, '@CallMeBot_txtbot' in msg, CALLMEBOT_LOGIN_URL in msg, '@username' in msg),
           (False, True, True, True, True))
        ok, msg = telegram_call('@new_user', 'x')
        ck("call: 'not authorized' for a username: the reply's own link, no phone number hint",
           (ok, 'is not received' in msg, f'open {TELEGRAM_API}/authorize.php?user=new_user in a browser' in msg,
            'phone number' in msg), (False, True, True, False))
        n = len(calls)
        ck('call: an invalid user is refused before calling', (telegram_call('me', 'x')[0], len(calls)), (False, n))
        for user in ('@me_user', '+4512345678', '@ME_USER'):
            users_file = write_call_user(user)
        ck('call users: kept once (usernames ignore case), newest spelling last', list_call_users(),
           ['+4512345678', '@ME_USER'])
        ck('call users: the file is private',
           [o.lower() for o in _allowed_principals([users_file])[str(users_file)]], [current_user().lower()])
        ck('setup commands for telegram and call',
           [(setup_command(c) or '').endswith(f'sys_com_core.py" --setup-{c}') for c in ('telegram', 'call')], [True, True])
        ck('setup messages name the command, PowerShell and the next steps',
           [(setup_command(c) in setup_message(c), 'PowerShell' in setup_message(c), key in setup_message(c))
            for c, key in (('mail', 'app password'), ('telegram', '@BotFather'), ('call', '@CallMeBot_txtbot'))],
           [(True, True, True)] * 3)
    finally:
        server.shutdown()
        server.server_close()
        TELEGRAM_API, CALLMEBOT_CALL_URL = saved[0], saved[1]
        for key, value in (('SYS_COM_TELEGRAM_DIR', saved[2]), ('SYS_COM_CALLMEBOT_DIR', saved[3])):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


if __name__ == '__main__':
    sys.exit(main())
