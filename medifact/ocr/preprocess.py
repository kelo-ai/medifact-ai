"""OpenCV preprocessing: grayscale → resize (~2000 px) → denoise → adaptive threshold → deskew."""
from __future__ import annotations

import cv2
import numpy as np

TARGET_LONG_SIDE = 2000


def decode_image(data: bytes) -> np.ndarray:
    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Could not decode image")
    return img


def to_gray(img: np.ndarray) -> np.ndarray:
    return img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def resize_long_side(gray: np.ndarray, target: int = TARGET_LONG_SIDE) -> np.ndarray:
    h, w = gray.shape[:2]
    scale = target / max(h, w)
    if abs(scale - 1) < 0.05:
        return gray
    interp = cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA
    return cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=interp)


def deskew_angle(binary: np.ndarray) -> float:
    """Angle (degrees) of the text block using the min-area rectangle of dark pixels."""
    coords = np.column_stack(np.where(binary < 128))
    if len(coords) < 50:
        return 0.0
    rect = cv2.minAreaRect(coords[:, ::-1].astype(np.float32))
    angle = rect[-1]
    w, h = rect[1]
    # Normalise OpenCV's angle convention to a small correction in (-45, 45]
    if w < h:
        angle = angle - 90
    if angle > 45:
        angle -= 90
    if angle < -45:
        angle += 90
    return float(angle)


def rotate(img: np.ndarray, angle: float) -> np.ndarray:
    if abs(angle) < 0.1:
        return img
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def preprocess(img: np.ndarray) -> np.ndarray:
    gray = resize_long_side(to_gray(img))
    denoised = cv2.fastNlMeansDenoising(gray, None, h=12, templateWindowSize=7, searchWindowSize=21)
    binary = cv2.adaptiveThreshold(denoised, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 15)
    angle = deskew_angle(binary)
    if abs(angle) > 15:  # implausible for a photographed page: don't rotate on noise
        angle = 0.0
    return rotate(binary, angle)


def raw_gray(img: np.ndarray) -> np.ndarray:
    return resize_long_side(to_gray(img))
