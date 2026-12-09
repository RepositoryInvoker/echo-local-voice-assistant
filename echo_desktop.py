"""Small Windows tray companion; core runs in an isolated child process."""
import sys
from pathlib import Path
from PySide6.QtCore import Qt, QProcess, QSettings, QPoint
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QPen
from PySide6.QtWidgets import QApplication, QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QSystemTrayIcon, QMenu, QPlainTextEdit
ROOT=Path(__file__).resolve().parent
COLORS={'Standby':'#94a3b8','Listening':'#4ade80','Transcribing':'#38bdf8','Thinking':'#c4b5fd','Generating voice':'#fbbf24','Speaking':'#38bdf8','Paused':'#fb7185','Error':'#fb7185'}
def icon(color):
    p=QPixmap(64,64); p.fill(Qt.GlobalColor.transparent); q=QPainter(p); q.setRenderHint(QPainter.RenderHint.Antialiasing); q.setPen(QPen(QColor(color),3)); q.drawEllipse(5,5,54,54)
    q.setPen(QPen(QColor(color),4,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
    for i,h in enumerate([12,25,38,25,12]): q.drawLine(16+i*8,32-h//2,16+i*8,32+h//2)
    q.end(); return QIcon(p)
class Desktop(QWidget):
    def __init__(self):
        super().__init__(); self.settings=QSettings('AlitaCode','Echo'); self.exiting=False; self.pausing=False; self.buffer=''; self.drag=None
        self.setWindowFlags(Qt.WindowType.Tool|Qt.WindowType.FramelessWindowHint|Qt.WindowType.WindowStaysOnTopHint)
        self.setStyleSheet('QWidget {background:#151c29;color:#e2e8f0;font-family:Segoe UI;font-size:13px} QPushButton {background:#273449;border:0;padding:5px 10px;border-radius:5px} QPushButton:hover {background:#394962}')
        self.setFixedWidth(280); layout=QVBoxLayout(self); header=QHBoxLayout(); header.addWidget(QLabel('E C H O  •  LOCAL AI')); header.addStretch(); hide=QPushButton('×'); hide.clicked.connect(self.hide); header.addWidget(hide); layout.addLayout(header)
        row=QHBoxLayout(); self.orb=QLabel(); row.addWidget(self.orb); col=QVBoxLayout(); self.label=QLabel(); self.label.setWordWrap(True); col.addWidget(self.label); self.detail=QLabel('Waiting for wake word'); self.detail.setWordWrap(True); col.addWidget(self.detail); row.addLayout(col,1); layout.addLayout(row)
        self.log=QPlainTextEdit(); self.log.setReadOnly(True); self.log.document().setMaximumBlockCount(2000); self.log.setWindowTitle('Echo activity and responses'); self.log.resize(720,480)
        self.tray=QSystemTrayIcon(self); self.menu=QMenu(); self.menu.addAction('Show / hide widget',self.toggle); self.menu.addAction('Open activity and responses',self.show_log); self.pause_action=self.menu.addAction('Pause Echo',self.pause); self.top_action=self.menu.addAction('Always on top',self.top); self.top_action.setCheckable(True); self.top_action.setChecked(True); self.menu.addSeparator(); self.menu.addAction('Exit Echo',self.exit); self.tray.setContextMenu(self.menu); self.tray.activated.connect(self.tray_click); self.tray.show()
        self.proc=QProcess(self); self.proc.setWorkingDirectory(str(ROOT)); self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels); self.proc.readyReadStandardOutput.connect(self.read); self.proc.finished.connect(self.finished); self.proc.errorOccurred.connect(lambda _:self.state('Error','Could not launch Echo core'))
        from PySide6.QtCore import QProcessEnvironment
        env=QProcessEnvironment.systemEnvironment(); env.insert('ECHO_DESKTOP','1'); env.insert('PYTHONIOENCODING','utf-8'); self.proc.setProcessEnvironment(env)
        self.state('Starting','Loading wake-word detector'); self.adjustSize(); pos=self.settings.value('position',QPoint(40,40),type=QPoint)
        if not any(s.availableGeometry().contains(pos) for s in QApplication.screens()): pos=QPoint(40,40)
        self.move(pos); self.start()
    def start(self):
        self.pausing=False; self.pause_action.setText('Pause Echo'); self.state('Starting','Loading wake-word detector'); self.proc.start(str(Path(sys.executable).with_name('python.exe')) if sys.platform=='win32' else sys.executable,['-u',str(ROOT/'assistant.py')])
    def state(self,s,detail=None):
        color=COLORS.get(s,'#a78bfa'); self.label.setText(s); self.label.setStyleSheet(f'color:{color};font-size:16px;font-weight:600'); self.detail.setText(detail or {'Standby':'Waiting for Hey Echo','Listening':'Speak now','Speaking':'Delivering response','Thinking':'Processing your request','Paused':'Microphone stopped'}.get(s,'Working locally')); i=icon(color); self.orb.setPixmap(i.pixmap(56,56)); self.tray.setIcon(i); self.tray.setToolTip('Echo — '+s)
    def read(self):
        self.buffer+=bytes(self.proc.readAllStandardOutput()).decode('utf-8',errors='replace')
        while '\n' in self.buffer:
            line,self.buffer=self.buffer.split('\n',1); line=line.strip(); self.log.appendPlainText(line)
            if not (self.pausing or self.exiting):
                if line.startswith('[STATE] '): self.state(line[8:])
                elif line.startswith('[INTERRUPTED]'): self.state('Listening','Interruption detected')
    def toggle(self): self.hide() if self.isVisible() else self.show()
    def show_log(self): self.log.show(); self.log.raise_()
    def tray_click(self,reason):
        if reason==QSystemTrayIcon.ActivationReason.Trigger: self.toggle()
    def top(self): self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,self.top_action.isChecked()); self.show()
    def pause(self):
        if self.proc.state()==QProcess.ProcessState.NotRunning: self.start(); return
        if not self.pausing:
            self.pausing=True; self.state('Pausing','Finishing current operation'); self.proc.write(b'exit\n'); self.pause_action.setText('Pausing…'); self.pause_action.setEnabled(False)
    def finished(self,*_):
        self.pause_action.setEnabled(True)
        if self.exiting: QApplication.quit(); return
        self.state('Paused' if self.pausing else 'Error','Microphone stopped' if self.pausing else 'Core stopped; see activity log'); self.pause_action.setText('Resume Echo')
    def exit(self):
        self.exiting=True; self.settings.setValue('position',self.pos()); self.state('Stopping','Closing local services')
        if self.proc.state()==QProcess.ProcessState.NotRunning: QApplication.quit()
        else: self.proc.write(b'exit\n')
    def closeEvent(self,event): event.ignore(); self.hide()
    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton: self.drag=event.globalPosition().toPoint()-self.frameGeometry().topLeft()
    def mouseMoveEvent(self,event):
        if self.drag is not None and event.buttons() & Qt.MouseButton.LeftButton: self.move(event.globalPosition().toPoint()-self.drag)
    def mouseReleaseEvent(self,event): self.drag=None; self.settings.setValue('position',self.pos())
if __name__=='__main__':
    app=QApplication(sys.argv); app.setQuitOnLastWindowClosed(False)
    if not QSystemTrayIcon.isSystemTrayAvailable(): raise RuntimeError('Windows system tray unavailable')
    w=Desktop(); w.show(); sys.exit(app.exec())
