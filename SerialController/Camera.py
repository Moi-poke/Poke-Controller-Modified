#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from collections import deque
import multiprocessing
from multiprocessing import shared_memory, Value
import multiprocessing.managers
from multiprocessing.sharedctypes import Synchronized
import queue
import threading
import time
from time import sleep
import traceback
from typing import Any
import cv2
import datetime
import os

# from deprecated import deprecated
import numpy as np  # noqa: F401
from logging import getLogger, DEBUG, NullHandler
from loguru import logger
from icecream import ic
from video_capture_wrapper import VideoCaptureWrapper

# import signal

multiprocessing.freeze_support()


def imwrite(filename: str, img: cv2.Mat, params: Any = None) -> bool:
    _logger = getLogger(__name__)
    _logger.addHandler(NullHandler())
    _logger.setLevel(DEBUG)
    _logger.propagate = True
    try:
        ext = os.path.splitext(filename)[1]
        result, n = cv2.imencode(ext, img, params)

        if result:
            with open(filename, mode="w+b") as f:
                n.tofile(f)
            return True
        else:
            return False
    except Exception as e:
        print(e)
        logger.error(f"Image Write Error: {e}")
        return False


CAPTURE_DIR = "./Captures/"


def _get_save_filespec(filename: str) -> str:
    """
    画像ファイルの保存パスを取得する。

    入力が絶対パスの場合は、`CAPTURE_DIR`につなげずに返す。

    Args:
        filename (str): 保存名／保存パス

    Returns:
        str: _description_
    """
    if os.path.isabs(filename):
        return filename
    else:
        return os.path.join(CAPTURE_DIR, filename)


class CameraController:
    def __init__(
        self,
        finish_flag: Synchronized,
        camera_process_status: Synchronized,
        fps: Synchronized,
        cameraId: int = 0,
        capture_size: tuple = (1280, 720),
    ):
        self.camera: cv2.VideoCapture | None = None

        self.cameraId = cameraId
        self.fps = fps
        self.capture_size = capture_size

        self.shared_memory = shared_memory.SharedMemory(name="camera_image")
        self.image: np.ndarray = np.ndarray(
            (720, 1280, 3), dtype=np.uint8, buffer=self.shared_memory.buf
        )
        ic(self.shared_memory.size)

        self.finish_flag = finish_flag
        self.camera_process_status = camera_process_status

        self.openCamera()
        self.processCamera()

    def openCamera(self) -> None:
        if self.camera and self.camera.isOpened():
            logger.debug("Camera is already opened")
            return

        if os.name == "nt":
            logger.debug("NT OS")
            self.camera = cv2.VideoCapture(self.cameraId, cv2.CAP_DSHOW)  # type: ignore
        else:
            logger.debug("Not NT OS")
            self.camera = cv2.VideoCapture(self.cameraId)  # type: ignore

        if not self.camera.isOpened():
            print(f"Camera ID {self.cameraId} cannot open.")
            logger.error(f"Camera ID {self.cameraId} cannot open.")
            self.camera_process_status.value = False
            return
        else:
            print(f"Camera ID {self.cameraId} opened successfully.")
            logger.debug(f"Camera ID {self.cameraId} opened successfully.")
            self.camera_process_status.value = True

            self.camera.set(cv2.CAP_PROP_FRAME_WIDTH, self.capture_size[0])
            self.camera.set(cv2.CAP_PROP_FRAME_HEIGHT, self.capture_size[1])

    def isOpened(self) -> bool:
        if not self.camera:
            return False
        else:
            return self.camera.isOpened()

    def processCamera(self) -> None:
        while not self.finish_flag.value:
            try:
                if self.camera is not None and self.camera.isOpened():
                    ret, frame = self.camera.read()
                    if ret:
                        self.image[:] = frame
                sleep(1 / self.fps.value)
            except Exception:
                logger.error("Camera Process Error")
                logger.error(traceback.format_exc())
        self.closeCamera()

    def closeCamera(self) -> None:
        self.finish_flag.value = True
        if self.camera is not None and self.camera.isOpened():
            self.camera.release()
            self.camera = None


class CustomQueue(queue.Queue):
    def __init__(self, maxsize: int = 1):
        super().__init__(maxsize=maxsize)
        self.last_frame: Any = None  # 最新フレーム

    def put(self, frame: Any, block: bool = True, timeout: float | None = None) -> None:
        if self.full():
            try:
                self.get_nowait()  # キューが満杯なら古いフレームを取り出す
            except Exception as e:
                logger.error(e)
        super().put(frame, block, timeout)
        self.last_frame = frame

    def get(self, block: bool = True, timeout: float | None = None) -> Any:
        try:
            return super().get(block=False)
        except queue.Empty:
            return self.last_frame  # キューが空なら最新フレームを返す


class Camera:
    def __init__(self, fps: int = 45):
        self.camera: VideoCaptureWrapper | cv2.VideoCapture | None = None
        self.fps = int(fps)
        self.capture_size = (1280, 720)
        self.capture_dir = "Captures"
        self._frame_lock = threading.Lock()
        self._latest_frame: cv2.Mat | None = None
        self._frame_seq: int = 0
        self._capture_timestamps: deque[float] = deque(maxlen=60)
        self._is_opened: bool = False
        self.thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._open_done_event = threading.Event()
        self._first_frame_event = threading.Event()

    def _open_capture_device(self, cameraId: int) -> cv2.VideoCapture:
        if os.name == "nt":
            logger.debug("NT OS")
            for attempt in range(2):
                try:
                    cap = cv2.VideoCapture(cameraId, cv2.CAP_DSHOW)
                    if cap is not None and cap.isOpened():
                        return cap
                    if cap is not None:
                        cap.release()
                except TypeError:
                    break
                if attempt == 0:
                    time.sleep(0.1)
            return cv2.VideoCapture(cameraId)
        else:
            logger.debug("Not NT OS")
            return cv2.VideoCapture(cameraId)

    def openCamera(self, cameraId: int) -> None:
        if self._is_opened or self.camera is not None or (
            self.thread is not None and self.thread.is_alive()
        ):
            logger.debug("Camera is already opened")
            self.destroy()

        with self._frame_lock:
            self._latest_frame = None
            self._frame_seq = 0
            self._capture_timestamps.clear()
        self._is_opened = False
        self._stop_event.clear()
        self._open_done_event.clear()
        self._first_frame_event.clear()

        logger.debug("Camera thread starting")
        self.thread = threading.Thread(
            target=self._camera_worker,
            args=(cameraId,),
            name="CameraThread",
            daemon=True,
        )
        self.thread.start()
        self._open_done_event.wait(timeout=10.0)
        if self._is_opened:
            self._first_frame_event.wait(timeout=0.5)

    def isOpened(self) -> bool:
        return self._is_opened

    def getActualFps(self) -> float:
        if not self._is_opened:
            return 0.0
        with self._frame_lock:
            if len(self._capture_timestamps) < 2:
                return 0.0
            first = self._capture_timestamps[0]
            last = self._capture_timestamps[-1]
            count = len(self._capture_timestamps) - 1
        if time.perf_counter() - last > 1.5:
            return 0.0
        elapsed = last - first
        if elapsed <= 0:
            return 0.0
        return count / elapsed

    def readFrame(self) -> cv2.Mat | None:
        if not self._is_opened:
            return None
        with self._frame_lock:
            frame = self._latest_frame
        if frame is None:
            return None
        return frame.copy()

    def readFrameWithSeq(self, last_seq: int = -1) -> tuple[int, cv2.Mat | None]:
        if not self._is_opened:
            return 0, None
        with self._frame_lock:
            seq = self._frame_seq
            if seq == last_seq:
                return seq, None
            frame = self._latest_frame
        if frame is None:
            return seq, None
        return seq, frame.copy()

    def saveCapture(
        self,
        filename: str | None = None,
        crop: list | None = None,
        crop_ax: list | None = None,
        img: cv2.Mat | None = None,
    ) -> None:
        if crop_ax is None:
            crop_ax = [0, 0, 1280, 720]
        else:
            pass
            # print(crop_ax)

        dt_now = datetime.datetime.now()
        if filename is None or filename == "":
            filename = dt_now.strftime("%Y-%m-%d_%H-%M-%S") + ".png"
        else:
            filename = filename + ".png"

        if img is not None:
            image_bgr = img
        else:
            image_bgr = self.readFrame()
            if image_bgr is None:
                print("Capture Failed")
                logger.error("Capture Failed: frame is None")
                return

        if crop is None:
            image = image_bgr
        elif crop == 1 or crop == "1":
            image = image_bgr[crop_ax[1] : crop_ax[3], crop_ax[0] : crop_ax[2]]
        elif crop == 2 or crop == "2":
            image = image_bgr[
                crop_ax[1] : crop_ax[1] + crop_ax[3],
                crop_ax[0] : crop_ax[0] + crop_ax[2],
            ]
        else:
            image = image_bgr

        save_path = _get_save_filespec(filename)
        save_dir = os.path.dirname(save_path)
        if save_dir and not os.path.isdir(save_dir):
            os.makedirs(save_dir, exist_ok=True)
            logger.debug("Created Capture folder")

        try:
            if imwrite(save_path, image):
                logger.debug(f"Capture succeeded: {save_path}")
                print("capture succeeded: " + save_path)
            else:
                print("Capture Failed")
                logger.error(f"Capture Failed: {save_path}")
        except cv2.error as e:
            print("Capture Failed")
            logger.error(f"Capture Failed :{e}")

    def destroy(self) -> None:
        self.camera_thread_stop()
        with self._frame_lock:
            self._latest_frame = None
        logger.debug("Camera destroyed")

    def camera_thread_stop(self) -> None:
        self._stop_event.set()
        if self.thread is not None and self.thread.is_alive():
            logger.debug("Camera thread stopping")
            self.thread.join(timeout=5.0)
            logger.debug("Camera thread stopped")
        self.thread = None

    def _camera_worker(self, cameraId: int) -> None:
        cap = None
        try:
            cap = self._open_capture_device(cameraId)
            if cap is None or not cap.isOpened():
                print("Camera ID " + str(cameraId) + " can't open.")
                logger.error(f"Camera ID {cameraId} cannot open.")
                self._is_opened = False
                self.camera = None
                self._open_done_event.set()
                return

            self.camera = cap
            self._is_opened = True
            print("Camera ID " + str(cameraId) + " opened successfully")
            logger.debug(f"Camera ID {cameraId} opened successfully.")
            try:
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            except Exception:
                pass
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.capture_size[0])
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.capture_size[1])
            self._open_done_event.set()

            logger.debug("Camera update thread started")
            while not self._stop_event.is_set() and cap.isOpened():
                t_start = time.perf_counter()
                ret, frame = cap.read()
                if ret and frame is not None:
                    if isinstance(frame, np.ndarray):
                        frame.flags.writeable = False
                    with self._frame_lock:
                        self._latest_frame = frame
                        self._frame_seq += 1
                        self._capture_timestamps.append(time.perf_counter())
                    if not self._first_frame_event.is_set():
                        self._first_frame_event.set()
                interval = 1.0 / max(1, int(self.fps))
                remaining = interval - (time.perf_counter() - t_start)
                if remaining > 0:
                    self._stop_event.wait(remaining)
        except Exception:
            logger.error("Camera update thread error")
            logger.error(traceback.format_exc())
            self._open_done_event.set()
        finally:
            self._is_opened = False
            self.camera = None
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass


# カメラの読み込み処理をマルチプロセス化する
# WIP
class CameraQueue:
    # using shared memory
    def __init__(self, fps: int, cameraId: int, capture_size: tuple = (1280, 720)):
        logger.debug("CameraQueue initializing")
        self.cameraId = cameraId
        self.capture_size = capture_size
        self._fps = int(fps)

        self.manager = multiprocessing.Manager()

        self.capture_dir = "Captures"

        self.init_shared_memory()

        self.openCamera(self.cameraId)
        self.startCamera()
        logger.debug("init CameraQueue")

    def init_shared_memory(self) -> None:
        self.shm = shared_memory.SharedMemory(
            create=True, size=int(np.prod((720, 1280, 3))), name="camera_image"
        )
        self.image_bgr: np.ndarray = np.ndarray(
            (720, 1280, 3), dtype=np.uint8, buffer=self.shm.buf
        )

        self.fps: Synchronized = Value("i", self._fps)
        self.finish_flag: Synchronized = Value("b", False)
        self.camera_process_status: Synchronized = Value("b", False)
        self.camera_process: multiprocessing.Process | None = None

    def openCamera(self, camera_id: int) -> None:
        self.cameraId = camera_id

        if self.camera_process is not None and self.camera_process.is_alive():
            logger.debug("Camera is already opened")
            self.finish_flag.value = True
            self.camera_process.join()
            # self.camera_process.terminate()
            self.camera_process = None

        # try:
        #     self.init_shared_memory()
        # except Exception:
        #     logger.error("Shared Memory Error")
        #     pass

        self.camera_process = multiprocessing.Process(
            target=CameraController,
            args=(
                self.finish_flag,
                self.camera_process_status,
                self.fps,
                self.cameraId,
                self.capture_size,
            ),
            name="CameraController",
        )

    def startCamera(self) -> None:
        if self.camera_process is None:
            logger.error("Camera Process is not initialized")
            return
        self.camera_process.start()

    def isOpened(self) -> bool:
        if self.camera_process_status.value:
            return True
        else:
            return False

    def readFrame(self) -> cv2.Mat | None:
        logger.debug("Reading Frame")
        return self.image_bgr

    def saveCapture(
        self,
        filename: str | None = None,
        crop: list | None = None,
        crop_ax: list | None = None,
        img: cv2.Mat | None = None,
    ) -> None:
        if crop_ax is None:
            crop_ax = [0, 0, 1280, 720]
        else:
            pass
            # print(crop_ax)

        dt_now = datetime.datetime.now()
        if filename is None or filename == "":
            filename = dt_now.strftime("%Y-%m-%d_%H-%M-%S") + ".png"
        else:
            filename = filename + ".png"

        source_img = img if img is not None else self.image_bgr
        if source_img is None:
            print("Capture Failed")
            logger.error("Capture Failed: frame is None")
            return

        if crop is None:
            image = source_img
        elif crop == 1 or crop == "1":
            image = source_img[crop_ax[1] : crop_ax[3], crop_ax[0] : crop_ax[2]]
        elif crop == 2 or crop == "2":
            image = source_img[
                crop_ax[1] : crop_ax[1] + crop_ax[3],
                crop_ax[0] : crop_ax[0] + crop_ax[2],
            ]
        else:
            image = source_img

        save_path = _get_save_filespec(filename)
        save_dir = os.path.dirname(save_path)
        if save_dir and not os.path.isdir(save_dir):
            os.makedirs(save_dir, exist_ok=True)
            logger.debug("Created Capture folder")

        try:
            if imwrite(save_path, image):
                logger.debug(f"Capture succeeded: {save_path}")
                print("capture succeeded: " + save_path)
            else:
                print("Capture Failed")
                logger.error(f"Capture Failed: {save_path}")
        except cv2.error as e:
            print("Capture Failed")
            logger.error(f"Capture Failed :{e}")

    def destroy(self) -> None:
        if self.isOpened() and self.camera_process is not None:
            # self.camera_process.terminate()
            self.finish_flag.value = True
            self.camera_process = None
            logger.debug("Camera destroyed")


if __name__ == "__main__":
    c = Camera(60)
    c.openCamera(2)

    # c.finish_flag.value = True
    # if c.camera_process is not None:
    #     c.camera_process.terminate
    # c.shm.close()
    # c.shm.unlink()
