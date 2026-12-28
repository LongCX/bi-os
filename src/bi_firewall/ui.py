"""OpenSnitch's own window and tray icon, with our question and the three modes added."""
import runpy
import subprocess
import sys
import threading

from . import mode

REMIND = 60 * 60 * 1000  # milliseconds


def _add_modes(service_class) -> None:
    from PyQt5 import QtCore, QtGui, QtWidgets

    build_tray = service_class._setup_tray

    def setup_tray(self):
        build_tray(self)
        self._menu_enable_fw.setVisible(False)  # a pause without a warning; the open mode is the way to do that
        first = self._menu.actions()[0]
        group = QtWidgets.QActionGroup(self._menu)
        self._bi_modes = {}
        self._menu.insertSection(first, "Outgoing connections")
        for name, (about, _) in mode.MODES.items():
            action = QtWidgets.QAction(about, group, checkable=True)
            action.triggered.connect(lambda _checked, name=name: threading.Thread(target=change, args=(self, name), daemon=True).start())
            self._menu.insertAction(first, action)
            self._bi_modes[name] = action
        self._menu.insertSeparator(first)
        self._bi_calm = self.white_icon
        self._bi_reminder = QtCore.QTimer(self._app, interval=REMIND)
        self._bi_reminder.timeout.connect(lambda: remind(self))
        self._bi_watch = QtCore.QFileSystemWatcher([str(mode.RULES)], self._app)
        self._bi_watch.directoryChanged.connect(lambda _: show(self))
        self._menu.aboutToShow.connect(lambda: show(self))
        self._bi_mode = None
        QtCore.QTimer.singleShot(3000, lambda: show(self))

    def change(self, name):
        if name != mode.current():
            mode.request(name)

    def show(self):
        now = mode.current()
        for name, action in self._bi_modes.items():
            action.setChecked(name == now)
        if now == self._bi_mode:
            return
        self._bi_mode = now
        # The rest of OpenSnitch uses this icon for "all is well".
        self.white_icon = self.red_icon if now == "open" else self._bi_calm
        self._tray.setIcon(self.white_icon)
        self._tray.setToolTip(f"Firewall: {mode.MODES[now][0].lower()}")
        if now == "open":
            self._bi_reminder.start()
            remind(self)
        else:
            self._bi_reminder.stop()

    def remind(self):
        subprocess.Popen(["notify-send", "--app-name=Firewall", "--icon=security-low", "--urgency=critical", "Your firewall is open",
                          "Every program can connect to anything. Click the firewall icon to go back to being asked."])

    service_class._setup_tray = setup_tray


def dress(app) -> None:
    """OpenSnitch uses Qt 5, which has no part of Plasma here: give it the colours that the user has in KDE."""
    from PyQt5 import QtGui

    from bi_look import Look
    look, palette, role = Look(), QtGui.QPalette(), QtGui.QPalette
    for where, group, key in (
        (role.Window, "Window", "BackgroundNormal"), (role.WindowText, "Window", "ForegroundNormal"),
        (role.Base, "View", "BackgroundNormal"), (role.AlternateBase, "View", "BackgroundAlternate"), (role.Text, "View", "ForegroundNormal"),
        (role.Button, "Button", "BackgroundNormal"), (role.ButtonText, "Button", "ForegroundNormal"),
        (role.Highlight, "Selection", "BackgroundNormal"), (role.HighlightedText, "Selection", "ForegroundNormal"),
        (role.Link, "View", "ForegroundLink"), (role.PlaceholderText, "Window", "ForegroundInactive"),
        (role.ToolTipBase, "Tooltip", "BackgroundNormal"), (role.ToolTipText, "Tooltip", "ForegroundNormal"),
    ):
        palette.setColor(where, QtGui.QColor(*look.colour(group, key)))
    for where in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(role.Disabled, where, QtGui.QColor(*look.colour("Window", "ForegroundInactive")))
    app.setStyle("Fusion")
    app.setDesktopFileName("opensnitch_ui")  # for the icon in the title bar
    app.setPalette(palette)
    app.setFont(QtGui.QFont("Noto Sans", 10))  # as in KDE
    QtGui.QIcon.setThemeName(look.icons())


def main() -> None:
    import opensnitch.service
    from opensnitch.utils import Themes

    from .prompt import PromptDialog

    opensnitch.service.PromptDialog = PromptDialog
    _add_modes(opensnitch.service.UIService)
    Themes.load_theme = lambda self, app: dress(app)
    sys.argv[0] = "/usr/bin/opensnitch-ui"
    runpy.run_path(sys.argv[0], run_name="__main__")
