import concurrent.futures
import math
import threading

from optilib.native_accel import bytes_equal, detect_pose, detect_red


class AccessoryTracker:
    def __init__(self):
        self.executor = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix='mario-accessory')
        self.lock = threading.Lock()
        self.previous = None
        self.future = None
        self.transform = ((0.0, 0.0), 0.0, 1.0)
        self.detected = False
        self.ready = False
        self.anchor = None

    def _features(self, surface):
        import pygame
        small = pygame.transform.smoothscale(surface, (160, 120))
        raw = pygame.image.tostring(small, 'RGB')
        detected = detect_pose(raw, 160, 120)
        if detected is not None:
            center_x, center_y, angle, width = detected
            return (center_x, center_y), angle, max(1.0, width) / 100.0
        detected = detect_red(raw, 160, 120)
        if detected is None:
            import numpy as np
            pixels = pygame.surfarray.array3d(small).astype(np.float32)
            red, green, blue = pixels[:, :, 0], pixels[:, :, 1], pixels[:, :, 2]
            mask = (red > green * 1.18) & (red > blue * 1.12) & (red > 35)
            mask[:8, :], mask[:, :18], mask[:, 142:] = False, False, False
            points = mask.nonzero()
            if len(points[0]) < 80:
                return None
            x, y = points[0].astype(np.float32), points[1].astype(np.float32)
            center_x, center_y = float(x.mean() / 160.0 - 0.5), float(y.mean() / 120.0 - 0.5)
            covariance = np.cov(x, y)
            angle = math.degrees(0.5 * math.atan2(2 * covariance[0, 1], covariance[0, 0] - covariance[1, 1]))
            width = max(1.0, float(x.max() - x.min()))
        else:
            center_x, center_y, angle, width = detected
            width = max(1.0, width)
        return (center_x, center_y), angle, width / 100.0

    def submit(self, surface):
        if surface is None:
            return
        current = surface.copy()
        with self.lock:
            if self.previous is not None:
                import pygame
                a = pygame.transform.smoothscale(current, (16, 12))
                b = pygame.transform.smoothscale(self.previous, (16, 12))
                if bytes_equal(pygame.image.tostring(a, 'RGB'), pygame.image.tostring(b, 'RGB')):
                    self.transform = ((0.0, 0.0), 0.0, 1.0)
                    return
            self.previous = current
            self.transform = ((0.0, 0.0), 0.0, 1.0)
            if self.future is None or self.future.done():
                self.future = self.executor.submit(self._features, current)

    def poll(self):
        with self.lock:
            if self.future is not None and self.future.done():
                try:
                    features = self.future.result()
                    self.ready = True
                    self.detected = features is not None
                    if features is None:
                        # Keep the last reliable pose during detector dropouts;
                        # transient misses should not make accessories vanish.
                        self.detected = bool(self.anchor is not None)
                    elif self.anchor is None:
                        self.anchor = features
                        self.transform = ((0.0, 0.0), 0.0, 1.0)
                    else:
                        (x, y), angle, width = features
                        (anchor_x, anchor_y), anchor_angle, anchor_width = self.anchor
                        self.transform = (
                            ((x - anchor_x) * 1.5, (y - anchor_y) * 1.5),
                            angle - anchor_angle,
                            max(0.65, min(1.5, width / max(anchor_width, 0.01))),
                        )
                except Exception:
                    self.ready = True
                    self.detected = bool(self.anchor is not None)
                self.future = None
            return self.transform, self.detected

    def close(self):
        self.executor.shutdown(wait=False, cancel_futures=True)
