"""Calm Washi & Moss pages for Fantech Luminous C30 webcam and microphone."""

from __future__ import annotations

import math
import struct
import time
from typing import Any, Callable

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtMultimedia import (
    QAudioFormat,
    QAudioSource,
    QCamera,
    QCameraDevice,
    QMediaCaptureSession,
    QMediaDevices,
    QMediaFormat,
    QMediaRecorder,
    QVideoSink,
)
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from backend.device_discovery import LUMINOUS_C30_PROFILE
from ui.theme import (
    CollapsibleSection,
    SegmentedControl,
    StateDiff,
    StatusPill,
    StudioSwitch,
    make_banner,
    make_button,
    make_card,
    mono_font,
)
from ui.widgets import CameraPreviewWidget, MicLevelMeterWidget


class _FluentScrollPage(QScrollArea):
    def __init__(self, obj_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName(obj_name)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.container = QWidget(self)
        self.container.setObjectName("scrollContainer")
        self.setWidget(self.container)

        self.page_layout = QVBoxLayout(self.container)
        self.page_layout.setContentsMargins(28, 18, 28, 28)
        self.page_layout.setSpacing(18)


def _muted(text: str, parent: QWidget | None = None) -> QLabel:
    lbl = QLabel(text, parent)
    lbl.setObjectName("MutedLabel")
    return lbl


class CameraStudioPage(_FluentScrollPage):
    """Clean camera preview, presets, picture controls, and microphone check."""

    def __init__(
        self,
        camera_bridge: Any,
        run_async: Callable[[Callable[[], Any], Callable[[Any], None] | None], None],
        on_capture_saved: Callable[[], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("cameraStudioPage", parent)
        self.camera_bridge = camera_bridge
        self.run_async = run_async
        self._on_capture_saved = on_capture_saved
        self._diff = StateDiff()

        self._cam_devices: list[QCameraDevice] = []
        self._cam_formats: list[Any] = []
        self._camera: QCamera | None = None
        self._session: QMediaCaptureSession | None = None
        self._video_sink: QVideoSink | None = None
        self._recorder: QMediaRecorder | None = None
        self._preview_active = False
        self._recording = False
        self._privacy = False

        self._fps_frames = 0
        self._fps_t0 = time.perf_counter()
        self._measured_fps = 0.0

        self._mic_devices: list[Any] = []
        self._audio_source: QAudioSource | None = None
        self._audio_io: Any = None
        self._mic_active = False

        self._uvc_timers: dict[str, QTimer] = {}
        self._uvc_widgets: dict[str, dict[str, Any]] = {}
        self._uvc_syncing = False
        self._uvc_signature: tuple | None = None

        self.banner_offline = make_banner(
            "Camera not connected",
            "Plug the webcam into a USB port, then click Refresh.",
            action_text="Refresh",
            on_action=self.populate_media_devices,
            parent=self.container,
        )
        self.banner_offline.setVisible(False)
        self.page_layout.addWidget(self.banner_offline)

        main_row = QHBoxLayout()
        main_row.setSpacing(18)
        self.page_layout.addLayout(main_row)

        left_col = QVBoxLayout()
        left_col.setSpacing(16)
        main_row.addLayout(left_col, 3)

        prev_card, prev_lay, prev_hdr = make_card("Camera")
        left_col.addWidget(prev_card)

        self.badge_cam = StatusPill("Standby", "idle", prev_card)
        if prev_hdr is not None:
            self.btn_preview = make_button("Start", "primary", prev_card)
            self.btn_preview.clicked.connect(self.toggle_preview)
            self.sw_privacy = StudioSwitch("Privacy", prev_card)
            self.sw_privacy.checkedChanged.connect(self._on_privacy_changed)
            prev_hdr.addWidget(self.badge_cam, 0, Qt.AlignmentFlag.AlignVCenter)
            prev_hdr.addWidget(self.sw_privacy, 0, Qt.AlignmentFlag.AlignVCenter)
            prev_hdr.addWidget(self.btn_preview, 0, Qt.AlignmentFlag.AlignVCenter)

        dev_bar = QHBoxLayout()
        dev_bar.setSpacing(8)
        self.combo_cam = QComboBox(prev_card)
        self.combo_cam.currentIndexChanged.connect(self._on_camera_changed)
        dev_bar.addWidget(self.combo_cam, 1)

        self.combo_fmt = QComboBox(prev_card)
        self.combo_fmt.currentIndexChanged.connect(self._on_format_changed)
        dev_bar.addWidget(self.combo_fmt, 1)

        btn_rescan_cams = make_button("Refresh", "ghost", prev_card)
        btn_rescan_cams.clicked.connect(self.populate_media_devices)
        dev_bar.addWidget(btn_rescan_cams)
        prev_lay.addLayout(dev_bar)

        self.preview_widget = CameraPreviewWidget(prev_card)
        self.preview_widget.setMinimumHeight(360)
        prev_lay.addWidget(self.preview_widget)

        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(8)
        self.btn_mirror = make_button("Mirror", "ghost", prev_card)
        self.btn_mirror.setCheckable(True)
        self.btn_mirror.toggled.connect(lambda c: self.preview_widget.set_view_options(mirror=c))

        self.btn_flip = make_button("Flip", "ghost", prev_card)
        self.btn_flip.setCheckable(True)
        self.btn_flip.toggled.connect(lambda c: self.preview_widget.set_view_options(flip=c))

        self.btn_grid = make_button("Grid", "ghost", prev_card)
        self.btn_grid.setCheckable(True)
        self.btn_grid.toggled.connect(lambda c: self.preview_widget.set_view_options(grid=c))

        ctrl_row.addWidget(self.btn_mirror)
        ctrl_row.addWidget(self.btn_flip)
        ctrl_row.addWidget(self.btn_grid)
        ctrl_row.addSpacing(8)
        ctrl_row.addWidget(_muted("Zoom", prev_card))
        self.lbl_zoom = _muted("1.0x", prev_card)
        self.lbl_zoom.setFont(mono_font(9, bold=True))
        self.sl_zoom = QSlider(Qt.Orientation.Horizontal, prev_card)
        self.sl_zoom.setRange(10, 25)
        self.sl_zoom.setValue(10)
        self.sl_zoom.valueChanged.connect(self._on_zoom_changed)
        ctrl_row.addWidget(self.sl_zoom, 1)
        ctrl_row.addWidget(self.lbl_zoom)
        prev_lay.addLayout(ctrl_row)

        cap_row = QHBoxLayout()
        cap_row.setSpacing(8)
        self.btn_snap = make_button("Photo", "primary", prev_card)
        self.btn_snap.clicked.connect(self.take_snapshot)
        self.btn_rec = make_button("Record", "ghost", prev_card)
        self.btn_rec.clicked.connect(self.toggle_recording)
        self.lbl_cap_status = _muted("Ready", prev_card)
        cap_row.addWidget(self.btn_snap)
        cap_row.addWidget(self.btn_rec)
        cap_row.addStretch(1)
        cap_row.addWidget(self.lbl_cap_status)
        prev_lay.addLayout(cap_row)

        right_col = QVBoxLayout()
        right_col.setSpacing(16)
        main_row.addLayout(right_col, 2)

        pre_card, pre_lay, pre_hdr = make_card("Presets")
        right_col.addWidget(pre_card)
        if pre_hdr is not None:
            btn_reset_uvc = make_button("Reset", "ghost", pre_card)
            btn_reset_uvc.clicked.connect(self._reset_uvc)
            pre_hdr.addWidget(btn_reset_uvc, 0, Qt.AlignmentFlag.AlignRight)

        pre_grid = QGridLayout()
        pre_grid.setSpacing(8)
        for idx, (pid, plabel) in enumerate([
            ("default", "Default"),
            ("studio_bright", "Crisp"),
            ("low_light", "Low Light"),
            ("vivid", "Vivid"),
        ]):
            b = make_button(plabel, "ghost", pre_card)
            b.clicked.connect(lambda _=False, p=pid: self._apply_preset(p))
            pre_grid.addWidget(b, idx // 2, idx % 2)
        pre_lay.addLayout(pre_grid)

        uvc_card, self._uvc_lay, uvc_hdr = make_card("Picture")
        right_col.addWidget(uvc_card)
        if uvc_hdr is not None:
            btn_sync_uvc = make_button("Sync", "ghost", uvc_card)
            btn_sync_uvc.clicked.connect(lambda: self.run_async(self.camera_bridge.refresh_uvc_state, self._on_uvc_result))
            uvc_hdr.addWidget(btn_sync_uvc, 0, Qt.AlignmentFlag.AlignRight)

        self._uvc_host = QWidget(uvc_card)
        self._uvc_host_lay = QVBoxLayout(self._uvc_host)
        self._uvc_host_lay.setContentsMargins(0, 0, 0, 0)
        self._uvc_host_lay.setSpacing(10)
        self._uvc_empty_lbl = _muted("Loading picture controls...", self._uvc_host)
        self._uvc_host_lay.addWidget(self._uvc_empty_lbl)
        self._uvc_lay.addWidget(self._uvc_host)

        self.lbl_uvc_fb = _muted("Ready", uvc_card)
        self._uvc_lay.addWidget(self.lbl_uvc_fb)

        mic_card, mic_lay, mic_hdr = make_card("Microphone")
        right_col.addWidget(mic_card)
        self.badge_mic = StatusPill("Idle", "idle", mic_card)
        if mic_hdr is not None:
            mic_hdr.addWidget(self.badge_mic, 0, Qt.AlignmentFlag.AlignRight)

        mic_row = QHBoxLayout()
        mic_row.setSpacing(8)
        self.combo_mic = QComboBox(mic_card)
        self.btn_mic = make_button("Test", "primary", mic_card)
        self.btn_mic.clicked.connect(self.toggle_mic_monitor)
        mic_row.addWidget(self.combo_mic, 1)
        mic_row.addWidget(self.btn_mic)
        mic_lay.addLayout(mic_row)

        self.mic_meter = MicLevelMeterWidget(mic_card)
        mic_lay.addWidget(self.mic_meter)

        mic_bot = QHBoxLayout()
        self.lbl_mic_db = _muted("Speak to check level", mic_card)
        btn_win_sound = make_button("Sound Settings", "ghost", mic_card)
        btn_win_sound.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("ms-settings:sound")))
        mic_bot.addWidget(self.lbl_mic_db, 1)
        mic_bot.addWidget(btn_win_sound)
        mic_lay.addLayout(mic_bot)

        right_col.addStretch(1)
        self.populate_media_devices()

    def populate_media_devices(self) -> None:
        prev_cam_idx = self.combo_cam.currentIndex()
        self._cam_devices = list(QMediaDevices.videoInputs())
        self.combo_cam.blockSignals(True)
        self.combo_cam.clear()
        best_idx = 0
        for idx, dev in enumerate(self._cam_devices):
            desc = dev.description() or f"Camera {idx + 1}"
            self.combo_cam.addItem(desc)
            low = desc.lower()
            raw_id = dev.id().data().decode("utf-8", "ignore").lower()
            if "luminous" in low or "c30" in low or "1d6c" in raw_id:
                best_idx = idx
        if not self._cam_devices:
            self.combo_cam.addItem("No camera found")
        else:
            self.combo_cam.setCurrentIndex(prev_cam_idx if 0 <= prev_cam_idx < len(self._cam_devices) else best_idx)
        self.combo_cam.blockSignals(False)
        self._populate_formats_for_current_camera()

        self._mic_devices = list(QMediaDevices.audioInputs())
        self.combo_mic.blockSignals(True)
        self.combo_mic.clear()
        best_mic = 0
        for idx, m in enumerate(self._mic_devices):
            desc = m.description() or f"Mic {idx + 1}"
            self.combo_mic.addItem(desc)
            low = desc.lower()
            if "luminous" in low or "c30" in low or "fantech" in low:
                best_mic = idx
        if not self._mic_devices:
            self.combo_mic.addItem("No microphone found")
        else:
            self.combo_mic.setCurrentIndex(best_mic)
        self.combo_mic.blockSignals(False)

    def _populate_formats_for_current_camera(self) -> None:
        self.combo_fmt.blockSignals(True)
        self.combo_fmt.clear()
        self._cam_formats = []
        idx = self.combo_cam.currentIndex()
        if 0 <= idx < len(self._cam_devices):
            dev = self._cam_devices[idx]
            seen: dict[tuple[int, int, int], Any] = {}
            for fmt in dev.videoFormats():
                w = fmt.resolution().width()
                h = fmt.resolution().height()
                fps = int(round(fmt.maxFrameRate()))
                key = (w, h, fps)
                if key not in seen:
                    seen[key] = fmt
            ordered = sorted(seen.items(), key=lambda kv: (kv[0][0] * kv[0][1], kv[0][2]), reverse=True)
            best_fmt_idx = 0
            for i, ((w, h, fps), fmt) in enumerate(ordered):
                self._cam_formats.append(fmt)
                self.combo_fmt.addItem(f"{w}x{h} · {fps} fps")
                if w == 1920 and h == 1080 and fps >= 30:
                    best_fmt_idx = i
            if self._cam_formats:
                self.combo_fmt.setCurrentIndex(0 if ordered[0][0][0] >= 2560 else best_fmt_idx)
        else:
            self.combo_fmt.addItem("Unavailable")
        self.combo_fmt.blockSignals(False)

    def _on_camera_changed(self, _idx: int) -> None:
        was_active = self._preview_active
        if was_active:
            self.stop_preview()
        self._populate_formats_for_current_camera()
        if was_active:
            self.start_preview()

    def _on_format_changed(self, idx: int) -> None:
        if self._camera is not None and 0 <= idx < len(self._cam_formats):
            fmt = self._cam_formats[idx]
            self._camera.setCameraFormat(fmt)
            res_txt = f"{fmt.resolution().width()}x{fmt.resolution().height()}"
            self.camera_bridge.update_runtime_state(
                active_resolution=res_txt,
                active_fps=fmt.maxFrameRate(),
            )

    def _on_zoom_changed(self, val: int) -> None:
        z = val / 10.0
        self.lbl_zoom.setText(f"{z:.1f}x")
        self.preview_widget.set_view_options(zoom=z)

    def _on_privacy_changed(self, checked: bool) -> None:
        self._privacy = checked
        self.preview_widget.set_view_options(privacy=checked)
        if checked:
            if self._preview_active:
                self.stop_preview()
            if self._mic_active:
                self.stop_mic_monitor()
            self.badge_cam.set_status("Privacy", "warn")
        else:
            self.badge_cam.set_status("Standby", "idle")

    def toggle_preview(self) -> None:
        if self._preview_active:
            self.stop_preview()
        else:
            if self._privacy:
                self.sw_privacy.setChecked(False)
            self.start_preview()

    def start_preview(self) -> None:
        idx = self.combo_cam.currentIndex()
        if not (0 <= idx < len(self._cam_devices)):
            self.lbl_cap_status.setText("No camera available.")
            return
        self.stop_preview()

        dev = self._cam_devices[idx]
        self._camera = QCamera(dev, self)
        fmt_idx = self.combo_fmt.currentIndex()
        res_txt = "Auto"
        if 0 <= fmt_idx < len(self._cam_formats):
            fmt = self._cam_formats[fmt_idx]
            self._camera.setCameraFormat(fmt)
            res_txt = f"{fmt.resolution().width()}x{fmt.resolution().height()}"

        self._video_sink = QVideoSink(self)
        self._video_sink.videoFrameChanged.connect(self._on_video_frame)

        self._session = QMediaCaptureSession(self)
        self._session.setCamera(self._camera)
        self._session.setVideoSink(self._video_sink)

        self._recorder = QMediaRecorder(self)
        self._recorder.setMediaFormat(QMediaFormat(QMediaFormat.FileFormat.MPEG4))
        self._recorder.recorderStateChanged.connect(self._on_recorder_state)
        self._session.setRecorder(self._recorder)

        self._fps_frames = 0
        self._fps_t0 = time.perf_counter()
        self._measured_fps = 0.0
        self._preview_active = True
        self._camera.start()

        self.btn_preview.setText("Stop")
        self.badge_cam.set_status("Live", "ok")
        self.preview_widget.set_hud(active=True, recording=False, res_text=res_txt, fps=0.0)
        self.camera_bridge.update_runtime_state(preview_active=True, active_resolution=res_txt)

    def stop_preview(self) -> None:
        if self._recording:
            self._stop_recording_internal()
        self._preview_active = False
        if self._camera is not None:
            try:
                self._camera.stop()
            except Exception:
                pass
            self._camera.deleteLater()
            self._camera = None
        if self._video_sink is not None:
            self._video_sink.deleteLater()
            self._video_sink = None
        if self._recorder is not None:
            self._recorder.deleteLater()
            self._recorder = None
        if self._session is not None:
            self._session.deleteLater()
            self._session = None

        self.btn_preview.setText("Start")
        if not self._privacy:
            self.badge_cam.set_status("Standby", "idle")
        self.preview_widget.set_frame(None)
        self.preview_widget.set_hud(active=False, recording=False, res_text="Standby", fps=0.0)
        self.camera_bridge.update_runtime_state(preview_active=False, recording=False)

    def _on_video_frame(self, frame: Any) -> None:
        if not self._preview_active or self._privacy or not frame.isValid():
            return
        img = frame.toImage()
        if img.isNull():
            return
        self._fps_frames += 1
        now = time.perf_counter()
        dt = now - self._fps_t0
        if dt >= 0.75:
            self._measured_fps = self._fps_frames / dt
            self._fps_frames = 0
            self._fps_t0 = now
            res_txt = f"{img.width()}x{img.height()}"
            self.camera_bridge.update_runtime_state(
                active_resolution=res_txt,
                active_fps=round(self._measured_fps, 1),
            )
        res_txt = f"{img.width()}x{img.height()}"
        self.preview_widget.set_frame(img)
        self.preview_widget.set_hud(
            active=True,
            recording=self._recording,
            res_text=res_txt,
            fps=self._measured_fps,
        )

    def take_snapshot(self) -> None:
        img = self.preview_widget.render_processed_image()
        if img is None or img.isNull():
            self.lbl_cap_status.setText("Start the camera first.")
            return
        out_path = self.camera_bridge.new_capture_path("c30_snap", "png")
        if img.save(str(out_path), "PNG"):
            self.lbl_cap_status.setText(f"Saved {out_path.name}")
            self._on_capture_saved()
        else:
            self.lbl_cap_status.setText("Could not save photo.")

    def toggle_recording(self) -> None:
        if self._recording:
            self._stop_recording_internal()
        else:
            if not self._preview_active:
                self.start_preview()
            if self._recorder is None:
                return
            out_path = self.camera_bridge.new_capture_path("c30_rec", "mp4")
            self._recorder.setOutputLocation(QUrl.fromLocalFile(str(out_path)))
            self._recorder.record()
            self._recording = True
            self.btn_rec.setText("Stop Recording")
            self.badge_cam.set_status("Recording", "warn")
            self.lbl_cap_status.setText(f"Recording {out_path.name}")
            self.camera_bridge.update_runtime_state(recording=True)

    def _stop_recording_internal(self) -> None:
        if self._recorder is not None:
            try:
                self._recorder.stop()
            except Exception:
                pass
        self._recording = False
        self.btn_rec.setText("Record")
        if self._preview_active:
            self.badge_cam.set_status("Live", "ok")
        self.camera_bridge.update_runtime_state(recording=False)
        self._on_capture_saved()

    def _on_recorder_state(self, state: Any) -> None:
        if state == QMediaRecorder.RecorderState.StoppedState and self._recording:
            self._recording = False
            self.btn_rec.setText("Record")
            self.lbl_cap_status.setText("Video saved.")
            self.camera_bridge.update_runtime_state(recording=False)
            self._on_capture_saved()

    def toggle_mic_monitor(self) -> None:
        if self._mic_active:
            self.stop_mic_monitor()
        else:
            self.start_mic_monitor()

    def start_mic_monitor(self) -> None:
        idx = self.combo_mic.currentIndex()
        if not (0 <= idx < len(self._mic_devices)):
            self.lbl_mic_db.setText("No microphone available.")
            return
        self.stop_mic_monitor()
        dev = self._mic_devices[idx]
        fmt = QAudioFormat()
        fmt.setSampleRate(48000)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if not dev.isFormatSupported(fmt):
            fmt = dev.preferredFormat()

        self._audio_source = QAudioSource(dev, fmt, self)
        self._audio_io = self._audio_source.start()
        if self._audio_io is not None:
            self._audio_io.readyRead.connect(lambda f=fmt: self._on_audio_ready(f))
            self._mic_active = True
            self.btn_mic.setText("Stop")
            self.badge_mic.set_status("Listening", "ok")
            self.camera_bridge.update_runtime_state(mic_name=dev.description())
        else:
            self.lbl_mic_db.setText("Could not open microphone.")

    def stop_mic_monitor(self) -> None:
        self._mic_active = False
        if self._audio_source is not None:
            try:
                self._audio_source.stop()
            except Exception:
                pass
            self._audio_source.deleteLater()
            self._audio_source = None
        self._audio_io = None
        self.btn_mic.setText("Test")
        self.badge_mic.set_status("Idle", "idle")
        self.mic_meter.set_level(0.0)
        self.lbl_mic_db.setText("Speak to check level")
        self.camera_bridge.update_runtime_state(mic_level=0.0)

    def _on_audio_ready(self, fmt: QAudioFormat) -> None:
        if not self._mic_active or self._audio_io is None:
            return
        raw = bytes(self._audio_io.readAll())
        if len(raw) < 4:
            return
        sample_fmt = fmt.sampleFormat()
        peak = 0.0
        if sample_fmt == QAudioFormat.SampleFormat.Int16:
            count = len(raw) // 2
            samples = struct.unpack(f"<{count}h", raw[: count * 2])
            sq = sum(s * s for s in samples) / max(1, count)
            peak = math.sqrt(sq) / 32768.0
        elif sample_fmt == QAudioFormat.SampleFormat.Float:
            count = len(raw) // 4
            samples = struct.unpack(f"<{count}f", raw[: count * 4])
            sq = sum(s * s for s in samples) / max(1, count)
            peak = math.sqrt(sq)

        norm = max(0.0, min(1.0, peak * 3.2))
        pct = int(round(norm * 100))
        self.mic_meter.set_level(norm)
        self.lbl_mic_db.setText(f"Level: {pct}%")
        self.camera_bridge.update_runtime_state(mic_level=norm)

    def _rebuild_uvc_rows(self, controls: list[dict[str, Any]]) -> None:
        while self._uvc_host_lay.count():
            item = self._uvc_host_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._uvc_widgets.clear()
        self._uvc_timers.clear()

        if not controls:
            lbl = _muted("Connect the camera and click Sync.", self._uvc_host)
            lbl.setWordWrap(True)
            self._uvc_host_lay.addWidget(lbl)
            return

        for ctrl in controls:
            key = str(ctrl["key"])
            box = QWidget(self._uvc_host)
            box.setMinimumHeight(44)
            vlay = QVBoxLayout(box)
            vlay.setContentsMargins(0, 2, 0, 2)
            vlay.setSpacing(4)

            top = QHBoxLayout()
            lbl_name = QLabel(str(ctrl["label"]), box)
            lbl_val = _muted(f"{ctrl['value']}{ctrl.get('unit', '')}", box)
            lbl_val.setFont(mono_font(9, bold=True))
            top.addWidget(lbl_name)
            top.addStretch(1)
            top.addWidget(lbl_val)

            sw_auto: StudioSwitch | None = None
            if ctrl.get("supportsAuto"):
                sw_auto = StudioSwitch("Auto", box)
                sw_auto.setChecked(bool(ctrl.get("auto")))
                sw_auto.checkedChanged.connect(lambda chk, k=key: self._on_uvc_auto_toggled(k, chk))
                top.addSpacing(8)
                top.addWidget(sw_auto)
            vlay.addLayout(top)

            sl = QSlider(Qt.Orientation.Horizontal, box)
            sl.setMinimumHeight(20)
            sl.setRange(int(ctrl["min"]), int(ctrl["max"]))
            sl.setSingleStep(max(1, int(ctrl.get("step", 1))))
            sl.setValue(int(ctrl["value"]))
            sl.setEnabled(not bool(ctrl.get("auto")))
            sl.valueChanged.connect(lambda v, k=key, unit=str(ctrl.get("unit", "")): self._on_uvc_slider_moved(k, v, unit))
            vlay.addWidget(sl)

            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(70)
            timer.timeout.connect(lambda k=key: self._commit_uvc_slider(k))
            self._uvc_timers[key] = timer

            self._uvc_widgets[key] = {
                "slider": sl,
                "label": lbl_val,
                "auto": sw_auto,
                "unit": str(ctrl.get("unit", "")),
            }
            self._uvc_host_lay.addWidget(box)

    def _on_uvc_slider_moved(self, key: str, value: int, unit: str) -> None:
        w = self._uvc_widgets.get(key)
        if w:
            w["label"].setText(f"{value}{unit}")
        if self._uvc_syncing:
            return
        t = self._uvc_timers.get(key)
        if t is not None:
            t.start()

    def _commit_uvc_slider(self, key: str) -> None:
        w = self._uvc_widgets.get(key)
        if not w:
            return
        val = int(w["slider"].value())
        self.lbl_uvc_fb.setText("Saving...")
        self.run_async(lambda: self.camera_bridge.set_uvc_control(key, value=val, auto=False), self._on_uvc_result)

    def _on_uvc_auto_toggled(self, key: str, checked: bool) -> None:
        w = self._uvc_widgets.get(key)
        if w:
            w["slider"].setEnabled(not checked)
        if self._uvc_syncing:
            return
        val = int(w["slider"].value()) if w else None
        self.lbl_uvc_fb.setText("Saving...")
        self.run_async(lambda: self.camera_bridge.set_uvc_control(key, value=val, auto=checked), self._on_uvc_result)

    def _apply_preset(self, preset_id: str) -> None:
        self.lbl_uvc_fb.setText("Applying preset...")
        self.run_async(lambda: self.camera_bridge.apply_preset(preset_id), self._on_uvc_result)

    def _reset_uvc(self) -> None:
        self.lbl_uvc_fb.setText("Resetting...")
        self.run_async(self.camera_bridge.reset_defaults, self._on_uvc_result)

    def _on_uvc_result(self, res: dict[str, Any]) -> None:
        if res.get("ok"):
            self.lbl_uvc_fb.setText("Applied.")
            snap = res.get("snapshot")
            if isinstance(snap, dict):
                self._sync_uvc_controls(snap.get("uvcControls") or [])
        else:
            self.lbl_uvc_fb.setText("Could not update picture.")

    def _sync_uvc_controls(self, controls: list[dict[str, Any]]) -> None:
        schema = tuple((c["key"], c["min"], c["max"], c["supportsAuto"]) for c in controls)
        if schema != self._uvc_signature:
            self._uvc_signature = schema
            self._rebuild_uvc_rows(controls)
            return

        self._uvc_syncing = True
        try:
            for c in controls:
                key = c["key"]
                w = self._uvc_widgets.get(key)
                if not w:
                    continue
                t = self._uvc_timers.get(key)
                if t is not None and t.isActive():
                    continue
                if not w["slider"].isSliderDown():
                    w["slider"].setValue(int(c["value"]))
                    w["label"].setText(f"{c['value']}{w['unit']}")
                if w["auto"] is not None:
                    w["auto"].setChecked(bool(c.get("auto")))
                    w["slider"].setEnabled(not bool(c.get("auto")))
        finally:
            self._uvc_syncing = False

    def refresh(self, snap: dict[str, Any]) -> None:
        conn = bool(snap.get("connected"))
        self.banner_offline.setVisible(not conn and not self._preview_active)
        controls = snap.get("uvcControls") or []
        self._sync_uvc_controls(controls)
        if not self._preview_active and not self._privacy:
            txt = "Ready" if conn else "Standby"
            tone = "ok" if conn else "idle"
            if self._diff.changed("badge", (txt, tone)):
                self.badge_cam.set_status(txt, tone)

    def stop_media(self) -> None:
        self.stop_preview()
        self.stop_mic_monitor()


class CameraCapturesPage(_FluentScrollPage):
    """Saved photos and videos with camera specs tucked under Camera Details."""

    def __init__(self, camera_bridge: Any, parent: QWidget | None = None) -> None:
        super().__init__("cameraCapturesPage", parent)
        self.camera_bridge = camera_bridge

        cap_card, cap_lay, cap_hdr = make_card("Captures")
        self.page_layout.addWidget(cap_card)
        if cap_hdr is not None:
            btn_open = make_button("Open Folder", "ghost", cap_card)
            btn_open.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.camera_bridge.captures_dir))))
            btn_ref = make_button("Refresh", "primary", cap_card)
            btn_ref.clicked.connect(self.reload_captures)
            cap_hdr.addWidget(btn_open)
            cap_hdr.addWidget(btn_ref)

        self.gallery_host = QWidget(cap_card)
        self.gallery_grid = QGridLayout(self.gallery_host)
        self.gallery_grid.setContentsMargins(0, 0, 0, 0)
        self.gallery_grid.setSpacing(14)
        cap_lay.addWidget(self.gallery_host)

        self.details_section = CollapsibleSection("Camera Details", self.container, expanded=False)
        spec_card, spec_lay, _ = make_card(LUMINOUS_C30_PROFILE["model"])
        specs = "\n".join(f"• {f}" for f in LUMINOUS_C30_PROFILE.get("features", []))
        lbl_specs = QLabel(specs, spec_card)
        lbl_specs.setWordWrap(True)
        spec_lay.addWidget(lbl_specs)
        self.details_section.body_layout.addWidget(spec_card)
        self.page_layout.addWidget(self.details_section)
        self.page_layout.addStretch(1)

        self.reload_captures()

    def reload_captures(self) -> None:
        while self.gallery_grid.count():
            item = self.gallery_grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        items = self.camera_bridge.list_captures()
        if not items:
            lbl = _muted("No photos or videos yet. Capture one from Studio.", self.gallery_host)
            self.gallery_grid.addWidget(lbl, 0, 0)
            return

        for idx, item in enumerate(items[:12]):
            card, clay, _ = make_card(item["name"], f"{item['sizeBytes'] // 1024} KB", self.gallery_host)
            if item["kind"] == "image":
                thumb = QLabel(card)
                thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
                thumb.setFixedHeight(135)
                pix = QPixmap(item["path"])
                if not pix.isNull():
                    thumb.setPixmap(pix.scaled(QSize(240, 135), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                clay.addWidget(thumb)
            btn_row = QHBoxLayout()
            btn_open = make_button("Open", "ghost", card)
            btn_open.clicked.connect(lambda _=False, p=item["path"]: QDesktopServices.openUrl(QUrl.fromLocalFile(p)))
            btn_del = make_button("Delete", "ghost", card)
            btn_del.clicked.connect(lambda _=False, n=item["name"]: self._delete_item(n))
            btn_row.addWidget(btn_open)
            btn_row.addWidget(btn_del)
            clay.addLayout(btn_row)
            self.gallery_grid.addWidget(card, idx // 3, idx % 3)

    def _delete_item(self, name: str) -> None:
        self.camera_bridge.delete_capture(name)
        self.reload_captures()


class CameraWorkspacePage(QWidget):
    """Luminous C30 workspace with Studio and Gallery tabs."""

    def __init__(
        self,
        camera_bridge: Any,
        run_async: Callable[[Callable[[], Any], Callable[[Any], None] | None], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("cameraWorkspacePage")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 14, 24, 0)
        layout.setSpacing(6)

        bar = QHBoxLayout()
        self.seg = SegmentedControl(self)
        self.stack = QStackedWidget(self)

        self.page_captures = CameraCapturesPage(camera_bridge, self.stack)
        self.page_studio = CameraStudioPage(camera_bridge, run_async, self.page_captures.reload_captures, self.stack)

        self.stack.addWidget(self.page_studio)
        self.stack.addWidget(self.page_captures)

        self.seg.addItem("studio", "Studio", onClick=lambda: self.stack.setCurrentWidget(self.page_studio))
        self.seg.addItem("captures", "Gallery", onClick=self._open_captures)
        self.seg.setCurrentItem("studio")

        bar.addWidget(self.seg)
        bar.addStretch(1)
        layout.addLayout(bar)
        layout.addWidget(self.stack, 1)

    def _open_captures(self) -> None:
        self.page_captures.reload_captures()
        self.stack.setCurrentWidget(self.page_captures)

    def refresh_theme(self) -> None:
        self.page_studio.preview_widget.update()
        self.page_studio.mic_meter.update()

    def refresh(self, snap: dict[str, Any]) -> None:
        self.page_studio.refresh(snap)

    def stop_media(self) -> None:
        self.page_studio.stop_media()
