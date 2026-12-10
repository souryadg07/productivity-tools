#!/usr/bin/env python3
"""
nptel_gui.py — Free drag-and-drop frontend for the NPTEL slide extractor.

Two tabs:
  From PDF (offline) — drop an NPTEL transcript PDF, get a PDF of just the
                       slides. Runs entirely on your machine.
  HD via YouTube     — paste the lecture's YouTube links to rebuild the slides
                       at full quality from the video. Needs the internet.
"""

import multiprocessing
import os
import sys
from pathlib import Path

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QTabWidget, QVBoxLayout, QWidget,
)

from extract_slides import extract_screenshots, build_pdf
import nptel_hd_slides

STYLE = """
QLabel#drop {
    border: 3px dashed #888; border-radius: 12px;
    font-size: 16px; color: #444; background: #fafafa;
}
QLabel#drop[hover="true"] { border-color: #2a7ae2; background: #eef5ff; }
"""
IDLE = "Drop an NPTEL transcript PDF here\n\nor click to browse"


class DropArea(QLabel):
    file_chosen = pyqtSignal(str)

    def __init__(self):
        super().__init__(IDLE)
        self.setObjectName("drop")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAcceptDrops(True)
        self.setMinimumSize(380, 180)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _hover(self, on):
        self.setProperty("hover", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, e):
        if any(u.toLocalFile().lower().endswith(".pdf") for u in e.mimeData().urls()):
            e.acceptProposedAction()
            self._hover(True)

    def dragLeaveEvent(self, e):
        self._hover(False)

    def dropEvent(self, e):
        self._hover(False)
        for u in e.mimeData().urls():
            f = u.toLocalFile()
            if f.lower().endswith(".pdf"):
                self.file_chosen.emit(f)
                return

    def mousePressEvent(self, e):
        f, _ = QFileDialog.getOpenFileName(self, "Select transcript PDF", "", "PDF files (*.pdf)")
        if f:
            self.file_chosen.emit(f)


# --------------------------------------------------------------- offline tab
class OfflineWorker(QThread):
    ok = pyqtSignal(str, int)   # (output path, slide count)
    failed = pyqtSignal(str)

    def __init__(self, pdf: str, out: str):
        super().__init__()
        self.pdf, self.out = pdf, out

    def run(self):
        try:
            images = extract_screenshots(self.pdf)
            if not images:
                self.failed.emit("No slides found in this PDF.\n"
                                 "It may not be an NPTEL transcript with embedded screenshots.")
                return
            build_pdf(images, self.out)
            self.ok.emit(self.out, len(images))
        except Exception as e:
            self.failed.emit(str(e))


class OfflineTab(QWidget):
    def __init__(self):
        super().__init__()
        self.worker = None
        self.drop = DropArea()
        self.drop.file_chosen.connect(self.run_pdf)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)   # busy indicator
        self.bar.hide()
        self.status = QLabel("")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay = QVBoxLayout(self)
        lay.addWidget(self.drop)
        lay.addWidget(self.bar)
        lay.addWidget(self.status)

    def run_pdf(self, pdf: str):
        if self.worker:
            return
        out = str(Path(pdf).with_name(Path(pdf).stem + "_slides.pdf"))
        self.drop.setEnabled(False)
        self.drop.setText(f"Extracting…\n\n{Path(pdf).name}")
        self.bar.show()
        self.status.setText("")
        self.worker = OfflineWorker(pdf, out)
        self.worker.ok.connect(self.done)
        self.worker.failed.connect(self.fail)
        self.worker.start()

    def _reset(self):
        self.worker = None
        self.bar.hide()
        self.drop.setEnabled(True)
        self.drop.setText(IDLE)

    def done(self, out: str, n: int):
        self._reset()
        self.status.setText(f"Saved {n} slides → {Path(out).name}")

    def fail(self, err: str):
        self._reset()
        self.status.setText("Failed.")
        QMessageBox.critical(self, "Extraction failed", err)


# --------------------------------------------------------------- HD tab
class HdWorker(QThread):
    ok = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, pdf: str, links: list[str], out: str):
        super().__init__()
        self.pdf, self.links, self.out = pdf, links, out

    def run(self):
        saved_argv = sys.argv
        try:
            sys.argv = ["nptel_hd_slides", self.pdf, *self.links, "-o", self.out]
            nptel_hd_slides.main()      # prints progress to stdout
            if os.path.exists(self.out):
                self.ok.emit(self.out)
            else:
                self.failed.emit("Finished without producing an output PDF. "
                                 "Check that the links match the lectures in the PDF.")
        except SystemExit as e:
            msg = str(e)
            if msg and msg not in ("0", "None"):
                self.failed.emit(msg)
            elif os.path.exists(self.out):
                self.ok.emit(self.out)
            else:
                self.failed.emit("No output produced.")
        except Exception as e:
            self.failed.emit(str(e))
        finally:
            sys.argv = saved_argv


class HdTab(QWidget):
    def __init__(self):
        super().__init__()
        self.worker = None
        self.pdf = None

        self.pick = QPushButton("Choose transcript PDF…")
        self.pick.clicked.connect(self.choose_pdf)
        self.pdf_label = QLabel("No PDF chosen")
        row = QHBoxLayout()
        row.addWidget(self.pick)
        row.addWidget(self.pdf_label, 1)

        self.links = QPlainTextEdit()
        self.links.setPlaceholderText(
            "Paste the lecture's YouTube links, one per line.\n"
            "Optionally force a lecture number:  3=https://youtu.be/AAA")

        self.go = QPushButton("Make HD slides (needs internet)")
        self.go.clicked.connect(self.run_hd)

        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.hide()
        self.status = QLabel("")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)

        lay = QVBoxLayout(self)
        lay.addLayout(row)
        lay.addWidget(QLabel("YouTube links:"))
        lay.addWidget(self.links, 1)
        lay.addWidget(self.go)
        lay.addWidget(self.bar)
        lay.addWidget(self.status)

    def choose_pdf(self):
        f, _ = QFileDialog.getOpenFileName(self, "Select transcript PDF", "", "PDF files (*.pdf)")
        if f:
            self.pdf = f
            self.pdf_label.setText(Path(f).name)

    def run_hd(self):
        if self.worker:
            return
        if not self.pdf:
            QMessageBox.information(self, "HD slides", "Choose the transcript PDF first.")
            return
        links = [ln.strip() for ln in self.links.toPlainText().splitlines() if ln.strip()]
        if not links:
            QMessageBox.information(self, "HD slides", "Paste at least one YouTube link.")
            return
        out = str(Path(self.pdf).with_name(Path(self.pdf).stem + "_clear_slides.pdf"))
        self.go.setEnabled(False)
        self.bar.show()
        self.status.setText("Downloading video and grabbing frames…")
        self.worker = HdWorker(self.pdf, links, out)
        self.worker.ok.connect(self.done)
        self.worker.failed.connect(self.fail)
        self.worker.start()

    def _reset(self):
        self.worker = None
        self.bar.hide()
        self.go.setEnabled(True)

    def done(self, out: str):
        self._reset()
        self.status.setText(f"Saved → {Path(out).name}")

    def fail(self, err: str):
        self._reset()
        self.status.setText("Failed.")
        QMessageBox.critical(self, "HD slides failed", err)


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SlideGrab 📸 — NPTEL slide grabber")
        self.setStyleSheet(STYLE)
        tabs = QTabWidget()
        tabs.addTab(OfflineTab(), "From PDF (offline)")
        tabs.addTab(HdTab(), "HD via YouTube")
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        self.resize(500, 420)


def main():
    app = QApplication(sys.argv)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    multiprocessing.freeze_support()   # ProcessPoolExecutor workers in the frozen exe
    main()
