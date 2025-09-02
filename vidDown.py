import sys
import threading
from PyQt5.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QLabel, QLineEdit, QPushButton, QProgressBar, QMessageBox
)
from PyQt5.QtCore import Qt
import yt_dlp


class VideoDownloader(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Universal Video Downloader")
        self.setGeometry(100, 100, 500, 250)
        self.download_thread = None
        self.downloader = None
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout()

        self.label = QLabel("Enter video URL:")
        layout.addWidget(self.label)

        self.url_input = QLineEdit()
        layout.addWidget(self.url_input)

        self.status_label = QLabel("Status: Idle")
        layout.addWidget(self.status_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar)

        self.download_button = QPushButton("Download")
        self.download_button.clicked.connect(self.start_download)
        layout.addWidget(self.download_button)

        self.pause_button = QPushButton("Pause")
        self.pause_button.clicked.connect(self.pause_download)
        layout.addWidget(self.pause_button)

        self.resume_button = QPushButton("Resume")
        self.resume_button.clicked.connect(self.resume_download)
        layout.addWidget(self.resume_button)

        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.cancel_download)
        layout.addWidget(self.cancel_button)

        self.setLayout(layout)

    def progress_hook(self, d):
        if d['status'] == 'downloading':
            percent = d.get('_percent_str', '0%').strip().replace('%', '')
            try:
                self.progress_bar.setValue(int(float(percent)))
            except ValueError:
                pass
            self.status_label.setText(f"Status: Downloading ({percent}%)")
        elif d['status'] == 'finished':
            self.status_label.setText("Status: Download completed")
            self.progress_bar.setValue(100)

    def start_download(self):
        url = self.url_input.text()
        if not url:
            QMessageBox.warning(self, "Input Error", "Please enter a valid URL")
            return

        self.status_label.setText("Status: Starting...")
        self.download_thread = threading.Thread(target=self.download_video, args=(url,))
        self.download_thread.start()

    def download_video(self, url):
        ydl_opts = {
            'progress_hooks': [self.progress_hook],
            'outtmpl': '%(title)s.%(ext)s',
            'noplaylist': True,
        }
        self.downloader = yt_dlp.YoutubeDL(ydl_opts)
        try:
            self.downloader.download([url])
        except Exception as e:
            self.status_label.setText(f"Error: {str(e)}")

    def pause_download(self):
        QMessageBox.information(self, "Pause", "Pause is not supported directly by yt-dlp.")

    def resume_download(self):
        QMessageBox.information(self, "Resume", "Resume is not supported directly. Use restart if paused.")

    def cancel_download(self):
        QMessageBox.information(self, "Cancel", "Canceling requires killing the thread. Restart app to stop.")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    downloader = VideoDownloader()
    downloader.show()
    sys.exit(app.exec_())
