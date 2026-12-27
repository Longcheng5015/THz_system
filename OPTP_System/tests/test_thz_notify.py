"""The Notify tab (e-mail the ScanLog block of each scan when it ends): THz Emission ThorlabsStage v1.4 and the
systems it was ported to (THz Emission PIStage v2.3, OPTP v4.8, MO v3.4, OPTP Imaging v2.5).

Checks on the real GUI (native Qt platform with the window kept off screen, so sizes use the real fonts; no
hardware; settings and data in a temporary folder that is removed at the end). sys_com_core's account, login and
send functions are replaced by fakes: nothing goes to the network, no real account or password is read.
- the Notify tab is the last configuration tab, right after PM config; the tick box sits above the LED in one column (the
  Lock-in boxes' pattern), the Sender list on the tick box's line, the Recipient box on the LED's line, both with
  their label on the left and the same left and right edges; Config. Mail and Update below them, as wide as the tab's
  content; every control has a tooltip, Config. Mail's explains the Gmail app password;
- the Sender list holds the accounts sys_com_core finds; the saved sender is selected again;
- LED: off while unticked; ticked with a valid recipient the sender is checked (a login, nothing sent) and the LED
  comes on when it succeeds; off on a failed login, an invalid recipient (no login tried) or no account; a result
  that arrives after the settings changed is ignored;
- the settings (ticked, sender, recipient) are restored by a new window;
- Update lists the accounts again and checks again; Config. Mail puts the setup command on the clipboard and says
  what to do;
- scan end: the ScanLog block of that scan (test conditions, events, the end line with its duration) is mailed once
  to the recipient, the subject names the result (finished, stopped, error) and the mode; lines from before the scan
  and the previous mail note are not in it; the ScanLog notes 'Notification mail sent' or 'NOT sent'; nothing is
  sent while unticked; an invalid recipient at the scan end is noted, not sent.

    python OPTP_System/tests/test_thz_notify.py [path to the GUI .py, default ThorlabsStage v1.4]

The version in the file name (..._v4.8.py) must be in the window title, which starts the mail subject.
"""
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault('PYQTGRAPH_QT_LIB', 'PySide6')
ROOT = Path(__file__).resolve().parents[2]
SRC = (Path(sys.argv[1]).resolve() if len(sys.argv) > 1
       else ROOT / 'THz_emission_system/THz_emission_system_ThorlabsStage_v1.4.py')
VERSION = re.search(r'_v(\d+(?:\.\d+)+)\.py$', SRC.name).group(1)
os.chdir(SRC.parent)                # OPTP Imaging loads its .ui by a relative path
sys.path.insert(0, str(SRC.parent))
source = SRC.read_text(encoding='utf-8-sig')
ns = {'__file__': str(SRC), '__name__': 'thz_notify_test'}
exec(compile(source[:source.rindex('app = QApplication()')], str(SRC), 'exec'), ns)

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtWidgets import QApplication, QMessageBox

REAL = sys.__stdout__
TMP = Path(tempfile.mkdtemp(prefix='thz_notify_'))
ns['QSettings'] = lambda org, name: QSettings(str(TMP / f'{org}.{name}.ini'), QSettings.IniFormat)


def data_folder(self):
    self.dataSave_path = str(TMP)
    self.ui.dataSavePath.setText(str(TMP))
    return str(TMP)


ns['moSys'].setup_data_folder = data_folder
ns['print'] = lambda *args, **kwargs: None
messages = []
QMessageBox.warning = staticmethod(lambda *args: messages.append(('warning', args[2])))
QMessageBox.information = staticmethod(lambda *args: messages.append(('information', args[2])))

# ---- fakes for sys_com_core (the names the program imported) ----
Account = ns['list_mail_accounts'].__globals__['MailAccount']
fake = {'accounts': [Account('lab@gmail.com', TMP / 'lab.json', 'smtp.gmail.com', 465),
                     Account('me@gmail.com', TMP / 'me.json', 'smtp.gmail.com', 465)],
        'login_ok': True, 'logins': [], 'sent': [], 'delay': 0.0}


def fake_list(problems=None, folder=None):
    return list(fake['accounts'])


def fake_verify(account, timeout=20):
    time.sleep(fake['delay'])
    fake['logins'].append(account.address)
    return (True, f'login OK as {account.address}') if fake['login_ok'] else (False, f'{account.address}: SMTPAuthenticationError')


def fake_send(account, recipients, subject, body, attachments=(), timeout=60):
    fake['sent'].append({'from': account.address, 'to': list(recipients), 'subject': subject, 'body': body})
    return True, f"sent to {', '.join(recipients)}"


ns['list_mail_accounts'], ns['verify_mail_account'], ns['send_mail'] = fake_list, fake_verify, fake_send
ns['setup_command'] = lambda: '& "python.exe" "C:\\GUI_pyqt\\func_cores\\sys_com_core.py" --setup-mail'

app = QApplication.instance() or QApplication([])
results = []


def report(msg):
    REAL.write(msg + "\n")
    REAL.flush()


def check(label, condition, detail=''):
    results.append(bool(condition))
    report(('PASS ' if condition else 'FAIL ') + label + ('' if condition or not detail else f'  [{detail}]'))


def pump(until, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not until() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    return until()


def new_window():
    m = ns['moSys']()
    m.ui.setAttribute(Qt.WA_DontShowOnScreen, True)
    m.ui.show()
    app.processEvents()
    return m


m = new_window()
ui = m.ui


def rect(w):
    p = w.mapTo(ui, QPoint())
    return p.x(), p.y(), p.x() + w.width(), p.y() + w.height()


def mid_y(w):
    r = rect(w)
    return (r[1] + r[3]) / 2


# ---- tab and layout ----
tabs = ui.configTabs
names = [tabs.tabText(i) for i in range(tabs.count())]
check('Notify is the last configuration tab, right after PM config',
      names[-2:] == ['PM config', 'Notify'] and tabs.widget(tabs.count() - 1) is ui.configTab3, names)
page = tabs
while ui.tabWidget.indexOf(page) < 0:
    page = page.parentWidget()
ui.tabWidget.setCurrentWidget(page)
tabs.setCurrentWidget(ui.configTab3)
for _ in range(3):
    app.processEvents()
c, led, snd, to = rect(ui.activeNotify), rect(ui.notifyLed), rect(ui.notifySender), rect(ui.notifyRecipient)
lf, lt, new, upd = rect(ui.notifyLabel_from), rect(ui.notifyLabel_to), rect(ui.notifyConfigNew), rect(ui.notifyUpdate)
check(f'tick box above the LED in one column: box {c}, LED {led}',
      c[0] == led[0] and c[2] - c[0] == led[2] - led[0] == 25 and c[3] <= led[1])
check(f'Sender list on the tick box line ({mid_y(ui.notifySender) - mid_y(ui.activeNotify):+.1f} px), Recipient on '
      f'the LED line ({mid_y(ui.notifyRecipient) - mid_y(ui.notifyLed):+.1f} px), labels left of them',
      abs(mid_y(ui.notifySender) - mid_y(ui.activeNotify)) <= 1.5 and abs(mid_y(ui.notifyRecipient) - mid_y(ui.notifyLed)) <= 1.5
      and lf[2] <= snd[0] and lt[2] <= to[0] and snd[0] > c[2])
check(f'Sender and Recipient boxes share left and right edges: {snd[0]}-{snd[2]} / {to[0]}-{to[2]}',
      (snd[0], snd[2]) == (to[0], to[2]))
check(f'Config. Mail and Update below, side by side, spanning the content ({new[0]}-{upd[2]} vs {c[0]}-{snd[2]})',
      new[1] >= to[3] and new[1] == upd[1] and new[2] <= upd[0] and new[0] == c[0] and upd[2] == snd[2])
tips = {n: getattr(ui, n).toolTip() for n in ('activeNotify', 'notifyLed', 'notifySender', 'notifyRecipient',
                                              'notifyConfigNew', 'notifyUpdate')}
check('tooltips on every control; Config. Mail explains the Gmail app password',
      all(tips.values()) and 'apppasswords' in tips['notifyConfigNew'] and '2-Step Verification' in tips['notifyConfigNew'],
      [n for n, t in tips.items() if not t])
texts = (ui.notifyConfigNew.text(), ui.notifyUpdate.text(), ui.notifyLabel_from.text(), ui.notifyLabel_to.text())
check(f'button and label texts {texts}, all fit',
      texts == ('Config. Mail', 'Update', 'Sender', 'Recipient') and
      all(w.width() >= w.sizeHint().width() for w in (ui.notifyConfigNew, ui.notifyUpdate, ui.notifyLabel_from,
                                                      ui.notifyLabel_to)))

# ---- accounts and LED ----
items = [ui.notifySender.itemText(i) for i in range(ui.notifySender.count())]
check('Sender list holds the accounts found on this PC', items == ['lab@gmail.com', 'me@gmail.com'], items)
check('LED off while unticked', not ui.activeNotify.isChecked() and ui.notifyLed.status is False)
ui.notifySender.setCurrentText('me@gmail.com')
ui.notifyRecipient.setText('boss@example.org')
ui.notifyRecipient.editingFinished.emit()
fake['logins'].clear()
ui.activeNotify.setChecked(True)
pump(lambda: ui.notifyLed.status is True)
check('ticked with a valid recipient: the sender is checked once and the LED comes on',
      ui.notifyLed.status is True and fake['logins'] == ['me@gmail.com'], fake['logins'])
ui.notifyRecipient.editingFinished.emit()
app.processEvents()
check('editingFinished without a change does not log in again', fake['logins'] == ['me@gmail.com'], fake['logins'])
fake['login_ok'] = False
ui.notifyUpdate.click()
pump(lambda: len(fake['logins']) == 2)
pump(lambda: False, 0.2)
check('a failed login turns the LED off', ui.notifyLed.status is False and len(fake['logins']) == 2, fake['logins'])
fake['login_ok'] = True
ui.notifyRecipient.setText('not-an-address')
ui.notifyRecipient.editingFinished.emit()
pump(lambda: False, 0.2)
check('an invalid recipient: LED off, no login tried', ui.notifyLed.status is False and len(fake['logins']) == 2,
      fake['logins'])
fake['delay'] = 0.5                 # a slow login, then the recipient changes while it runs
ui.notifyRecipient.setText('boss@example.org')
ui.notifyRecipient.editingFinished.emit()
ui.notifyRecipient.setText('also bad')
ui.notifyRecipient.editingFinished.emit()
pump(lambda: len(fake['logins']) == 3, 3)
pump(lambda: False, 0.3)
check('a check that finishes after the settings changed is ignored (LED stays off)', ui.notifyLed.status is False,
      fake['logins'])
fake['delay'] = 0.0
ui.notifyRecipient.setText('boss@example.org')
ui.notifyRecipient.editingFinished.emit()
pump(lambda: ui.notifyLed.status is True)
check('LED on again after a valid recipient', ui.notifyLed.status is True)

# ---- Update and Config. Mail ----
fake['accounts'].append(Account('new@gmail.com', TMP / 'new.json', 'smtp.gmail.com', 465))
n_logins = len(fake['logins'])
ui.notifyUpdate.click()
pump(lambda: len(fake['logins']) > n_logins)
items = [ui.notifySender.itemText(i) for i in range(ui.notifySender.count())]
check('Update lists the new account, keeps the selection and checks again',
      items == ['lab@gmail.com', 'me@gmail.com', 'new@gmail.com'] and ui.notifySender.currentText() == 'me@gmail.com'
      and len(fake['logins']) == n_logins + 1, (items, ui.notifySender.currentText()))
messages.clear()
QApplication.clipboard().setText('')
ui.notifyConfigNew.click()
app.processEvents()
clip = QApplication.clipboard().text()
check('Config. Mail puts the setup command on the clipboard and says to paste it in a new PowerShell window',
      clip.endswith('--setup-mail') and messages and messages[-1][0] == 'information' and clip in messages[-1][1]
      and 'PowerShell' in messages[-1][1], (clip, messages[-1:]))

# ---- settings restored by a new window ----
m.stop_console_mirror()
m._exit_state = 'quitting'  # THz PIStage v3.0 asks the Exit question when its window closes; here it is only replaced
ui.close()
m2 = new_window()
check('a new window restores ticked, sender and recipient',
      (m2.ui.activeNotify.isChecked(), m2.ui.notifySender.currentText(), m2.ui.notifyRecipient.text())
      == (True, 'me@gmail.com', 'boss@example.org'),
      (m2.ui.activeNotify.isChecked(), m2.ui.notifySender.currentText(), m2.ui.notifyRecipient.text()))
pump(lambda: m2.ui.notifyLed.status is True)
check('and checks the sender at start (LED on)', m2.ui.notifyLed.status is True)
m = m2
ui = m.ui

# ---- scan end ----
m.append_scan_log('a line written before the scan')
fake['sent'].clear()
m.start_scan_log()
m.scan_log_event('Data file: 14h03m00s.h5')
m.end_scan_log('Scan finished')
pump(lambda: 'Notification mail sent' in ui.scanLogText.toPlainText())
mail = fake['sent'][0] if fake['sent'] else {}
body = mail.get('body', '')
check('scan finished: one mail to the recipient from the sender',
      len(fake['sent']) == 1 and mail['to'] == ['boss@example.org'] and mail['from'] == 'me@gmail.com', fake['sent'])
check(f"subject names the result and the mode: {mail.get('subject')!r}",
      'Scan finished' in mail.get('subject', '') and ui.scanMode.currentText() in mail.get('subject', '')
      and f'v{VERSION}' in mail.get('subject', ''))
check('body: the whole ScanLog block of this scan (conditions, events, end line with duration)',
      'Scan started' in body and 'Mode        :' in body and 'Data file: 14h03m00s.h5' in body
      and 'Scan finished (duration' in body)
check('body: nothing from before the scan', 'a line written before the scan' not in body)
check('the ScanLog notes that the mail was sent', 'Notification mail sent' in ui.scanLogText.toPlainText())
log_file = Path(m._scan_log_path)
check('and the day\'s ScanLog file too', log_file.is_file() and 'Notification mail sent' in log_file.read_text(encoding='utf-8'))
m.start_scan_log()
m.scan_log_event('[thread] Stage1 move failed')
m.end_scan_log('Scan error: Stage1 move failed')
m.end_scan_log('Scan finished')               # a second end of the same scan does nothing (the first one wins)
pump(lambda: len(fake['sent']) == 2)
pump(lambda: False, 0.2)
mail = fake['sent'][-1] if len(fake['sent']) == 2 else {}
check('scan error: mailed once, subject "Scan error", without the previous mail note',
      len(fake['sent']) == 2 and 'Scan error' in mail.get('subject', '')
      and 'Notification mail sent' not in mail.get('body', '') and 'Stage1 move failed' in mail.get('body', ''),
      [s['subject'] for s in fake['sent']])
m.stop_flag = True
m.start_scan_log()
m.end_scan_log('Scan stopped by user')
pump(lambda: len(fake['sent']) == 3)
check('scan stopped by the user: mailed, subject says so',
      len(fake['sent']) == 3 and 'Scan stopped by user' in fake['sent'][-1]['subject'])
ui.activeNotify.setChecked(False)
m.start_scan_log()
m.end_scan_log('Scan finished')
pump(lambda: False, 0.3)
check('unticked: nothing is sent', len(fake['sent']) == 3)
ui.notifyRecipient.setText('')
ui.activeNotify.setChecked(True)
m.start_scan_log()
m.end_scan_log('Scan finished')
pump(lambda: False, 0.3)
check('ticked without a valid recipient: not sent, the ScanLog says why',
      len(fake['sent']) == 3 and 'Notification mail NOT sent: recipient not valid' in ui.scanLogText.toPlainText())

m.stop_console_mirror()
ui.close()
shutil.rmtree(TMP, ignore_errors=True)
report(f'RESULT {SRC.name}: {sum(results)}/{len(results)} passed')
sys.exit(0 if all(results) else 1)
