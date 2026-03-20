import os
import sys
from pathlib import Path

from PySide6.QtCore import QUrl, Qt, QSize
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QStatusBar,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtWebEngineCore import (
    QWebEngineDownloadRequest,
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
)
from PySide6.QtWebEngineWidgets import QWebEngineView


HOME_URL = "https://www.google.com"
SEARCH_ENGINE = "https://www.google.com/search?q={}"
DEFAULT_DOWNLOAD_DIR = str(Path.home() / "Downloads")
APP_NAME = "David Browser X"


class BrowserPage(QWebEnginePage):
    def javaScriptConsoleMessage(self, level, message, line_number, source_id):
        print(f"[js:{level.name}] {source_id}:{line_number} - {message}")


class BrowserView(QWebEngineView):
    def __init__(self, profile, parent=None):
        super().__init__(parent)
        self.setPage(BrowserPage(profile, self))


class FindBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setVisible(False)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)

        self.label = QLabel("Find:")
        self.input = QLineEdit()
        self.input.setPlaceholderText("Search in page")
        self.status = QLabel("")

        layout.addWidget(self.label)
        layout.addWidget(self.input, 1)
        layout.addWidget(self.status)


class DownloadItemWidget(QWidget):
    def __init__(self, download: QWebEngineDownloadRequest, parent=None):
        super().__init__(parent)
        self.download = download

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)

        self.label = QLabel(f"{download.downloadFileName()}\n{download.downloadDirectory()}")
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.state = QLabel("Starting...")

        layout.addWidget(self.label)
        layout.addWidget(self.progress)
        layout.addWidget(self.state)

        download.receivedBytesChanged.connect(self.update_progress)
        download.totalBytesChanged.connect(self.update_progress)
        download.stateChanged.connect(self.update_state)
        self.update_state()

    def update_progress(self):
        total = self.download.totalBytes()
        received = self.download.receivedBytes()

        if total > 0:
            self.progress.setValue(int((received / total) * 100))
            self.state.setText(f"Downloading... {received // 1024} KB / {total // 1024} KB")
        else:
            self.progress.setValue(0)
            self.state.setText(f"Downloading... {received // 1024} KB")

    def update_state(self):
        state = self.download.state()

        if state == QWebEngineDownloadRequest.DownloadState.DownloadRequested:
            self.state.setText("Requested")
        elif state == QWebEngineDownloadRequest.DownloadState.DownloadInProgress:
            self.update_progress()
        elif state == QWebEngineDownloadRequest.DownloadState.DownloadCompleted:
            self.progress.setValue(100)
            self.state.setText("Completed")
        elif state == QWebEngineDownloadRequest.DownloadState.DownloadCancelled:
            self.state.setText("Cancelled")
        elif state == QWebEngineDownloadRequest.DownloadState.DownloadInterrupted:
            self.state.setText("Interrupted")


class DownloadManager(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Downloads")
        self.resize(540, 420)

        self.container = QWidget()
        self.layout = QVBoxLayout(self.container)
        self.layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.layout.addStretch()
        self.setCentralWidget(self.container)

    def add_download(self, download: QWebEngineDownloadRequest):
        widget = DownloadItemWidget(download)
        self.layout.insertWidget(self.layout.count() - 1, widget)
        self.show()
        self.raise_()
        self.activateWindow()


class BrowserTab(QWidget):
    def __init__(self, profile, main_window, url=None):
        super().__init__()
        self.main_window = main_window
        self.view = BrowserView(profile)
        self.find_bar = FindBar()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.find_bar)
        layout.addWidget(self.view)

        self.find_bar.input.textChanged.connect(self.find_text)
        self.find_bar.input.returnPressed.connect(self.find_next)

        self.view.urlChanged.connect(self._on_url_changed)
        self.view.titleChanged.connect(self._on_title_changed)
        self.view.iconChanged.connect(self._on_icon_changed)
        self.view.loadProgress.connect(self._on_load_progress)
        self.view.loadFinished.connect(self._on_load_finished)

        if url:
            self.navigate_to(url)
        else:
            self.navigate_to(HOME_URL)

    def _on_url_changed(self, url):
        if self.main_window.current_tab() is self:
            self.main_window.url_bar.setText(url.toString())
            self.main_window.update_security_label(url)

    def _on_title_changed(self, title):
        idx = self.main_window.tabs.indexOf(self)
        if idx >= 0:
            short_title = (title[:18] + "...") if len(title) > 21 else (title or "New Tab")
            self.main_window.tabs.setTabText(idx, short_title)

        if self.main_window.current_tab() is self:
            self.main_window.setWindowTitle(f"{title or 'New Tab'} - {APP_NAME}")

    def _on_icon_changed(self, icon):
        idx = self.main_window.tabs.indexOf(self)
        if idx >= 0 and not icon.isNull():
            self.main_window.tabs.setTabIcon(idx, icon)

    def _on_load_progress(self, value):
        if self.main_window.current_tab() is self:
            self.main_window.progress.setVisible(True)
            self.main_window.progress.setValue(value)

    def _on_load_finished(self, ok):
        if self.main_window.current_tab() is self:
            self.main_window.progress.setVisible(False)
            if not ok:
                self.main_window.status.showMessage("Page failed to load", 3000)

    def navigate_to(self, text):
        text = text.strip()
        if not text:
            return

        if " " in text and not text.startswith("http"):
            url = QUrl(SEARCH_ENGINE.format(text.replace(" ", "+")))
        else:
            if not text.startswith(("http://", "https://", "file://")):
                text = "https://" + text
            url = QUrl(text)

        self.view.setUrl(url)

    def find_text(self, text):
        self.view.findText("")
        if text:
            self.view.findText(text)

    def find_next(self):
        text = self.find_bar.input.text().strip()
        if text:
            self.view.findText(text)

    def find_previous(self):
        text = self.find_bar.input.text().strip()
        if text:
            self.view.findText(text, QWebEnginePage.FindFlag.FindBackward)

    def show_find(self):
        self.find_bar.setVisible(True)
        self.find_bar.input.setFocus()
        self.find_bar.input.selectAll()

    def hide_find(self):
        self.find_bar.setVisible(False)
        self.view.setFocus()
        self.view.findText("")


class MainWindow(QMainWindow):
    STYLE_SHEET = """
        QMainWindow, QWidget {
            background: #0b1020;
            color: #e5e7eb;
            font-size: 13px;
        }
        QToolBar, QMenuBar, QStatusBar {
            background: #111827;
            border: none;
        }
        QMenuBar::item:selected, QMenu::item:selected {
            background: #1f2937;
        }
        QLineEdit, QComboBox, QPlainTextEdit {
            background: #111827;
            border: 1px solid #374151;
            border-radius: 10px;
            padding: 7px 10px;
            color: #f9fafb;
        }
        QTabWidget::pane {
            border: none;
        }
        QTabBar::tab {
            background: #111827;
            color: #d1d5db;
            padding: 10px 14px;
            margin: 2px;
            border-radius: 10px;
        }
        QTabBar::tab:selected {
            background: #2563eb;
            color: white;
        }
        QProgressBar {
            background: #111827;
            border: 1px solid #374151;
            border-radius: 8px;
            text-align: center;
        }
        QProgressBar::chunk {
            background: #22c55e;
            border-radius: 8px;
        }
    """

    QUICK_LINKS = [
        ("ChatGPT", "https://chatgpt.com"),
        ("GitHub", "https://github.com"),
        ("YouTube", "https://youtube.com"),
        ("LinkedIn", "https://linkedin.com"),
        ("Gmail", "https://mail.google.com"),
    ]

    BLOCKED_HOSTS = {
        "www.tiktok.com",
        "tiktok.com",
    }

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1400, 900)
        self.setStyleSheet(self.STYLE_SHEET)

        self.profile = QWebEngineProfile.defaultProfile()
        self.profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy.AllowPersistentCookies
        )
        self.profile.setDownloadPath(DEFAULT_DOWNLOAD_DIR)
        self.profile.downloadRequested.connect(self.handle_download)

        settings = self.profile.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.AutoLoadImages, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.PdfViewerEnabled, True)

        self.download_manager = DownloadManager()
        self.bookmarks = []
        self.extra_windows = []
        self.source_windows = []

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.on_tab_changed)
        self.tabs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tabs.customContextMenuRequested.connect(self.show_tab_menu)
        self.setCentralWidget(self.tabs)

        self.make_toolbar()
        self.make_quick_links_toolbar()
        self.make_statusbar()
        self.make_menus()
        self.make_shortcuts()

        self.add_tab(HOME_URL, switch=True)

    def make_toolbar(self):
        nav = QToolBar("Navigation")
        nav.setIconSize(QSize(16, 16))
        self.addToolBar(nav)

        back_action = QAction("←", self)
        back_action.setToolTip("Back")
        back_action.triggered.connect(self.go_back)
        nav.addAction(back_action)

        forward_action = QAction("→", self)
        forward_action.setToolTip("Forward")
        forward_action.triggered.connect(self.go_forward)
        nav.addAction(forward_action)

        reload_action = QAction("⟳", self)
        reload_action.setToolTip("Reload")
        reload_action.triggered.connect(self.reload_page)
        nav.addAction(reload_action)

        stop_action = QAction("✕", self)
        stop_action.setToolTip("Stop")
        stop_action.triggered.connect(self.stop_page)
        nav.addAction(stop_action)

        home_action = QAction("Home", self)
        home_action.triggered.connect(self.go_home)
        nav.addAction(home_action)

        new_tab_action = QAction("New Tab", self)
        new_tab_action.triggered.connect(lambda: self.add_tab(HOME_URL, switch=True))
        nav.addAction(new_tab_action)

        nav.addSeparator()

        self.url_bar = QLineEdit()
        self.url_bar.setPlaceholderText("Search or enter website")
        self.url_bar.returnPressed.connect(self.go_to_address)
        nav.addWidget(self.url_bar)

        self.search_selector = QComboBox()
        self.search_selector.addItems(["Google"])
        self.search_selector.setEnabled(False)
        nav.addWidget(self.search_selector)

    def make_quick_links_toolbar(self):
        quick = QToolBar("Quick Links")
        quick.setMovable(False)
        self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, quick)

        for label, url in self.QUICK_LINKS:
            action = QAction(label, self)
            action.triggered.connect(lambda checked=False, u=url: self.add_tab(u, switch=True))
            quick.addAction(action)

    def make_statusbar(self):
        self.status = QStatusBar()
        self.setStatusBar(self.status)

        self.security_label = QLabel("Ready")
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(180)
        self.progress.setVisible(False)

        self.status.addPermanentWidget(self.security_label)
        self.status.addPermanentWidget(self.progress)

    def make_menus(self):
        menu = self.menuBar()

        file_menu = menu.addMenu("File")
        file_menu.addAction("New Tab", lambda: self.add_tab(HOME_URL, switch=True), QKeySequence("Ctrl+T"))
        file_menu.addAction("New Window", self.open_new_window)
        file_menu.addSeparator()
        file_menu.addAction("Open File...", self.open_file, QKeySequence.StandardKey.Open)
        file_menu.addAction("Downloads", self.show_downloads)
        file_menu.addSeparator()
        file_menu.addAction("Exit", self.close, QKeySequence.StandardKey.Quit)

        edit_menu = menu.addMenu("Edit")
        edit_menu.addAction("Find", self.show_find, QKeySequence.StandardKey.Find)
        edit_menu.addAction("Find Previous", self.find_previous, QKeySequence("Shift+F3"))
        edit_menu.addAction("Find Next", self.find_next, QKeySequence.StandardKey.FindNext)

        view_menu = menu.addMenu("View")
        view_menu.addAction("Zoom In", lambda: self.change_zoom(0.1), QKeySequence.StandardKey.ZoomIn)
        view_menu.addAction("Zoom Out", lambda: self.change_zoom(-0.1), QKeySequence.StandardKey.ZoomOut)
        view_menu.addAction("Reset Zoom", self.reset_zoom, QKeySequence("Ctrl+0"))
        view_menu.addSeparator()
        view_menu.addAction("Page Source", self.view_source)

        bookmark_menu = menu.addMenu("Bookmarks")
        bookmark_menu.addAction("Bookmark This Page", self.add_bookmark, QKeySequence("Ctrl+D"))
        bookmark_menu.addAction("Show Bookmarks", self.show_bookmarks)

        tools_menu = menu.addMenu("Tools")
        tools_menu.addAction("Clear Cookies", self.clear_cookies)
        tools_menu.addAction("Clear HTTP Cache", self.clear_cache)
        tools_menu.addAction("Set Home Page", self.set_home_page)

        help_menu = menu.addMenu("Help")
        help_menu.addAction("About", self.show_about)

    def make_shortcuts(self):
        self.shortcut_focus = QAction(self)
        self.shortcut_focus.setShortcut(QKeySequence("Ctrl+L"))
        self.shortcut_focus.triggered.connect(self.focus_url_bar)
        self.addAction(self.shortcut_focus)

        self.shortcut_new_tab = QAction(self)
        self.shortcut_new_tab.setShortcut(QKeySequence("Ctrl+T"))
        self.shortcut_new_tab.triggered.connect(lambda: self.add_tab(HOME_URL, switch=True))
        self.addAction(self.shortcut_new_tab)

        self.shortcut_close_tab = QAction(self)
        self.shortcut_close_tab.setShortcut(QKeySequence("Ctrl+W"))
        self.shortcut_close_tab.triggered.connect(self.close_current_tab)
        self.addAction(self.shortcut_close_tab)

        self.shortcut_escape = QAction(self)
        self.shortcut_escape.setShortcut(QKeySequence("Esc"))
        self.shortcut_escape.triggered.connect(self.hide_find)
        self.addAction(self.shortcut_escape)

        self.shortcut_reload = QAction(self)
        self.shortcut_reload.setShortcut(QKeySequence("F5"))
        self.shortcut_reload.triggered.connect(self.reload_page)
        self.addAction(self.shortcut_reload)

    def add_tab(self, url=None, switch=True):
        tab = BrowserTab(self.profile, self, url)
        idx = self.tabs.addTab(tab, "New Tab")
        if switch:
            self.tabs.setCurrentIndex(idx)
        return tab

    def current_tab(self):
        return self.tabs.currentWidget()

    def current_view(self):
        tab = self.current_tab()
        return tab.view if tab else None

    def go_back(self):
        view = self.current_view()
        if view:
            view.back()

    def go_forward(self):
        view = self.current_view()
        if view:
            view.forward()

    def reload_page(self):
        view = self.current_view()
        if view:
            view.reload()

    def stop_page(self):
        view = self.current_view()
        if view:
            view.stop()

    def go_home(self):
        tab = self.current_tab()
        if tab:
            tab.navigate_to(HOME_URL)

    def go_to_address(self):
        tab = self.current_tab()
        if not tab:
            return

        raw = self.url_bar.text().strip()
        host = raw.replace("https://", "").replace("http://", "").split("/")[0].lower()

        if host in self.BLOCKED_HOSTS:
            QMessageBox.warning(self, "Blocked", f"{host} is blocked in focus mode.")
            return

        tab.navigate_to(raw)

    def on_tab_changed(self, index):
        tab = self.tabs.widget(index)
        if not tab:
            return

        self.url_bar.setText(tab.view.url().toString())
        self.setWindowTitle(f"{tab.view.title() or 'New Tab'} - {APP_NAME}")
        self.update_security_label(tab.view.url())

    def close_tab(self, index):
        if self.tabs.count() == 1:
            return

        widget = self.tabs.widget(index)
        self.tabs.removeTab(index)
        if widget:
            widget.deleteLater()

    def close_current_tab(self):
        index = self.tabs.currentIndex()
        if index >= 0:
            self.close_tab(index)

    def show_tab_menu(self, pos):
        index = self.tabs.tabBar().tabAt(pos)
        if index < 0:
            return

        menu = QMenu(self)
        menu.addAction(
            "Duplicate Tab",
            lambda: self.add_tab(self.tabs.widget(index).view.url().toString(), True),
        )
        menu.addAction("Close Tab", lambda: self.close_tab(index))
        menu.exec(self.tabs.mapToGlobal(pos))

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open HTML or local file")
        if path:
            view = self.current_view()
            if view:
                view.setUrl(QUrl.fromLocalFile(path))

    def handle_download(self, download: QWebEngineDownloadRequest):
        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save File",
            os.path.join(DEFAULT_DOWNLOAD_DIR, download.downloadFileName()),
        )

        if not save_path:
            download.cancel()
            return

        download.setDownloadDirectory(str(Path(save_path).parent))
        download.setDownloadFileName(Path(save_path).name)
        download.accept()
        self.download_manager.add_download(download)
        self.status.showMessage(f"Downloading {download.downloadFileName()}", 4000)

    def show_downloads(self):
        self.download_manager.show()
        self.download_manager.raise_()
        self.download_manager.activateWindow()

    def change_zoom(self, delta):
        view = self.current_view()
        if view:
            view.setZoomFactor(max(0.25, min(5.0, view.zoomFactor() + delta)))

    def reset_zoom(self):
        view = self.current_view()
        if view:
            view.setZoomFactor(1.0)

    def show_find(self):
        tab = self.current_tab()
        if tab:
            tab.show_find()

    def hide_find(self):
        tab = self.current_tab()
        if tab:
            tab.hide_find()

    def find_next(self):
        tab = self.current_tab()
        if tab:
            tab.find_next()

    def find_previous(self):
        tab = self.current_tab()
        if tab:
            tab.find_previous()

    def add_bookmark(self):
        view = self.current_view()
        if not view:
            return

        entry = (view.title() or view.url().toString(), view.url().toString())
        if entry not in self.bookmarks:
            self.bookmarks.append(entry)
            self.status.showMessage("Bookmarked page", 3000)
        else:
            self.status.showMessage("Already bookmarked", 3000)

    def show_bookmarks(self):
        if not self.bookmarks:
            QMessageBox.information(self, "Bookmarks", "No bookmarks yet.")
            return

        items = [f"{title} — {url}" for title, url in self.bookmarks]
        choice, ok = QInputDialog.getItem(self, "Bookmarks", "Open bookmark:", items, 0, False)

        if ok and choice:
            url = choice.split(" — ", 1)[1]
            self.add_tab(url, switch=True)

    def clear_cookies(self):
        self.profile.cookieStore().deleteAllCookies()
        self.status.showMessage("Cookies cleared", 3000)

    def clear_cache(self):
        self.profile.clearHttpCache()
        self.status.showMessage("HTTP cache cleared", 3000)

    def set_home_page(self):
        global HOME_URL

        current = self.current_view().url().toString() if self.current_view() else HOME_URL
        text, ok = QInputDialog.getText(self, "Set Home Page", "Home page URL:", text=current)

        if ok and text.strip():
            HOME_URL = text.strip()
            self.status.showMessage("Home page updated", 3000)

    def view_source(self):
        view = self.current_view()
        if not view:
            return

        def show_html(html):
            source_window = QMainWindow(self)
            source_window.setWindowTitle("Page Source")
            editor = QPlainTextEdit()
            editor.setReadOnly(True)
            editor.setPlainText(html[:50000])
            source_window.setCentralWidget(editor)
            source_window.resize(1000, 600)
            source_window.show()
            self.source_windows.append(source_window)

        view.page().toHtml(show_html)

    def open_new_window(self):
        window = MainWindow()
        window.show()
        self.extra_windows.append(window)

    def focus_url_bar(self):
        self.url_bar.setFocus()
        self.url_bar.selectAll()

    def update_security_label(self, url: QUrl):
        if url.scheme() == "https":
            self.security_label.setText("Secure HTTPS")
        elif url.scheme() == "file":
            self.security_label.setText("Local File")
        else:
            self.security_label.setText("Not Secure")

    def show_about(self):
        QMessageBox.information(
            self,
            "About",
            f"{APP_NAME}\n\nA themed Python browser with tabs, downloads, bookmarks, quick links, and a focus-mode blocker.",
        )


def main():
    QApplication.setApplicationName(APP_NAME)
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()