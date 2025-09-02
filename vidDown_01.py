import sys
import threading
import os
import time
from PyQt5.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, 
    QPushButton, QProgressBar, QMessageBox, QFileDialog, QComboBox
)
from PyQt5.QtCore import Qt, pyqtSignal
import yt_dlp

class VideoDownloader(QWidget):
    # Signals for thread-safe UI updates
    update_status = pyqtSignal(str)
    update_progress = pyqtSignal(int)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Universal Video Downloader")
        self.setGeometry(100, 100, 600, 350)
        self.download_thread = None
        self.downloader = None
        self.video_title = None
        self.setup_ui()
        self.setup_signals()

    def setup_ui(self):
        layout = QVBoxLayout()

        # URL input section
        self.label = QLabel("Enter video URL:")
        layout.addWidget(self.label)

        self.url_input = QLineEdit()
        self.url_input.textChanged.connect(self.handle_url_paste)
        layout.addWidget(self.url_input)

        # Download path section
        path_layout = QHBoxLayout()
        self.path_label = QLabel("Download path:")
        path_layout.addWidget(self.path_label)

        self.path_input = QLineEdit()
        self.path_input.setText(os.path.expanduser("~/Downloads"))
        path_layout.addWidget(self.path_input)

        self.browse_button = QPushButton("Browse")
        self.browse_button.clicked.connect(self.browse_path)
        path_layout.addWidget(self.browse_button)
        layout.addLayout(path_layout)

        # Video quality selection
        quality_layout = QHBoxLayout()
        self.quality_label = QLabel("Video quality:")
        quality_layout.addWidget(self.quality_label)

        self.quality_combo = QComboBox()
        self.quality_combo.addItems([
            "Best available",
            "1080p",
            "720p",
            "480p",
            "360p"
        ])
        self.quality_combo.setCurrentText("Best available")
        quality_layout.addWidget(self.quality_combo)
        layout.addLayout(quality_layout)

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

    def setup_signals(self):
        self.update_status.connect(self.status_label.setText)
        self.update_progress.connect(self.progress_bar.setValue)

    def handle_url_paste(self):
        if self.url_input.text():
            self.path_input.setFocus()

    def browse_path(self):
        directory = QFileDialog.getExistingDirectory(self, "Select Download Directory")
        if directory:
            self.path_input.setText(directory)

    def progress_hook(self, d):
        if d['status'] == 'downloading':
            percent = d.get('_percent_str', '0%').strip().replace('%', '')
            try:
                percent_value = int(float(percent))
                self.update_progress.emit(percent_value)
                self.update_status.emit(f"Status: Downloading ({percent}%)")
            except ValueError:
                pass
        elif d['status'] == 'finished':
            self.update_status.emit("Status: Download completed")
            self.update_progress.emit(100)

    def get_video_title(self, url):
        ydl_opts = {'quiet': True, 'noplaylist': True}
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                # Use the title from info and let yt-dlp handle sanitization via outtmpl
                return info.get('title', 'video')
        except Exception as e:
            raise Exception(f"Failed to fetch video title: {str(e)}")

    def check_existing_video(self, title, download_path):
        for ext in ['mp4', 'mkv', 'webm']:
            file_path = os.path.join(download_path, f"{title}.{ext}")
            if os.path.exists(file_path):
                return file_path
        return None

    def rename_existing_file(self, file_path):
        try:
            base, ext = os.path.splitext(file_path)
            timestamp = time.strftime("%Y%m%d_%H%M%S")
            new_path = f"{base}_{timestamp}{ext}"
            os.rename(file_path, new_path)
            return new_path
        except Exception as e:
            raise Exception(f"Failed to rename file: {str(e)}")

    def start_download(self):
        url = self.url_input.text().strip()
        download_path = self.path_input.text().strip()
        quality = self.quality_combo.currentText()

        if not url:
            QMessageBox.warning(self, "Input Error", "Please enter a valid URL")
            return
        if not download_path or not os.path.exists(download_path):
            QMessageBox.warning(self, "Input Error", "Please select a valid download path")
            return
        if not os.access(download_path, os.W_OK):
            QMessageBox.warning(self, "Permission Error", "No write permission for the download path")
            return

        self.download_button.setEnabled(False)
        try:
            self.video_title = self.get_video_title(url)
            existing_file = self.check_existing_video(self.video_title, download_path)
            
            if existing_file:
                reply = QMessageBox.question(
                    self, "File Exists",
                    f"A video with the title '{self.video_title}' already exists.\n"
                    f"Do you want to download it again in {quality} resolution?",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No
                )
                if reply == QMessageBox.No:
                    self.update_status.emit("Status: Download canceled")
                    self.download_button.setEnabled(True)
                    return
                else:
                    renamed_file = self.rename_existing_file(existing_file)
                    self.update_status.emit(f"Status: Renamed existing file to {os.path.basename(renamed_file)}")

            self.update_status.emit("Status: Starting...")
            self.download_thread = threading.Thread(target=self.download_video, args=(url, download_path, quality))
            self.download_thread.start()
            
        except Exception as e:
            self.update_status.emit(f"Error: {str(e)}")
            self.download_button.setEnabled(True)

    def download_video(self, url, download_path, quality):
        format_string = 'bestvideo+bestaudio/best'
        if quality != "Best available":
            height = quality.replace('p', '')
            format_string = f'bestvideo[height<={height}]+bestaudio/best[height<={height}]'

        ydl_opts = {
            'progress_hooks': [self.progress_hook],
            'outtmpl': os.path.join(download_path, '%(title)s.%(ext)s'),
            'noplaylist': True,
            'format': format_string,
            'merge_output_format': 'mp4',
        }
        try:
            self.downloader = yt_dlp.YoutubeDL(ydl_opts)
            self.downloader.download([url])
        except Exception as e:
            self.update_status.emit(f"Error: {str(e)}")
        finally:
            self.download_button.setEnabled(True)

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