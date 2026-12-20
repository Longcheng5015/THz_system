"""sys_com_core -- messages from the lab programs to people. E-mail for now; SMS and other channels belong here too.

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

The password store needs Windows (DPAPI); elsewhere list_mail_accounts() finds nothing. Standard library only.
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


def setup_command() -> str | None:
    """PowerShell command line that runs --setup-mail with this Python (None in a packaged single-file program)."""
    if getattr(sys, 'frozen', False):
        return None
    return f'& "{sys.executable}" "{Path(__file__).resolve()}" --setup-mail'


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


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    ap = argparse.ArgumentParser(prog='sys_com_core.py', description='E-mail accounts for the lab programs.')
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument('--setup-mail', action='store_true', help='write a sender account (asks; password hidden)')
    group.add_argument('--list', action='store_true', help='list the usable sender accounts on this PC')
    group.add_argument('--verify', metavar='ADDRESS', help='log in with one account, send nothing')
    group.add_argument('--selftest', action='store_true')
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.setup_mail:
        return setup_interactive()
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
    SMTP_SSL_FACTORY, SMTP_FACTORY = saved[0], saved[1]
    if saved[2] is None:
        os.environ.pop('SYS_COM_MAIL_DIR', None)
    else:
        os.environ['SYS_COM_MAIL_DIR'] = saved[2]
    print(f'selftest: {passed} passed, {failed} failed')
    return 0 if failed == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
