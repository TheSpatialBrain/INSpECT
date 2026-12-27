"""
Draw the example snippets: a toy caterpillar in a transparent box, seen by several cameras.

    uv run python examples/make_snippets.py

These videos are entirely artificial. For each snippet, a function of the time gives the movements
of the toy, in cm and radians. They are drawn from the point of view of each camera, and plotted in
an additional video, which ends with "imu".
"""
import os
from math import pi, sin, tau
from pathlib import Path
import av
import numpy as np
from PySide6 import QtCore, QtGui

FOLDER = Path(__file__).resolve().parent / 'snippets'
WIDTH, HEIGHT, FPS = 640, 480, 30
SIDE, WALL = 60, 28  # Of the box
N_SEGMENTS, RADIUS, SPACING = 6, 3.4, 4.6  # Of the toy
# Name: position, point that it looks at, and focal length in pixels
CAMERAS = {
    'front': ((0, -92, 46), (0, 0, 5), 760),
    'left': ((-90, -30, 34), (0, 0, 5), 740),
    'right': ((84, 44, 40), (0, 0, 5), 740),
    'top': ((0, -1, 112), (0, 0, 0), 780),
}


def step(t: float, start: float, stop: float) -> float:
    """Go from 0 to 1 between two moments, without jerks."""
    x = min(1., max(0., (t - start) / (stop - start)))
    return x * x * (3 - 2 * x)


def pulse(t: float, start: float, stop: float, ramp: float = .5) -> float:
    """Go from 0 to 1, stay there, and come back to 0."""
    return step(t, start, start + ramp) - step(t, stop - ramp, stop)


# Duration, start (x, y, heading), and movements at a moment: speed (cm/s), speed of rotation
# (rad/s), pitch of the front and rotation of the head (rad), height of a jump (cm)
SNIPPETS = {
    '20260112_AM_toy1_trial01': (2.6, (-22, -6, .2), lambda t: (9, 0, 0, 0, 0)),  # Walks
    '20260112_AM_toy1_trial02': (  # Rears up
        3.4, (-10, 6, -.3), lambda t: (0, 0, 1.25 * pulse(t, .4, 3.1, .8), 0, 0)),
    '20260112_PM_toy1_trial01': (
        2.6, (-3, -14, 0), lambda t: (22, 1.5, 0, .31, 0)),  # Gallops
    '20260112_PM_toy2_trial01': (  # Turns its head to the left, then follows it
        3., (-14, -8, 0), lambda t: (8 * step(t, 1, 1.6), .9 * pulse(t, .9, 2.9),
                                     0, .16 * pulse(t, .3, 2.6), 0)),
    '20260113_AM_toy2_trial01': (  # The same thing to the right
        3., (-14, 12, .2), lambda t: (8 * step(t, 1, 1.6), -.9 * pulse(t, .9, 2.9),
                                      0, -.16 * pulse(t, .3, 2.6), 0)),
    '20260113_AM_toy2_trial02': (2.4, (4, -8, 2.4), lambda t: (0, 0, 0, 0, 0)),  # Does not move
    '20260113_AM_toy3_trial01': (
        2.6, (-6, 16, .3), lambda t: (14, -.8, 0, -.26, 0)),  # Trots
    '20260113_PM_toy3_trial01': (  # Walks, then rears up
        3.8, (-24, 4, 0), lambda t: (11 * (1 - step(t, 1.2, 1.7)), 0,
                                     1.2 * pulse(t, 1.6, 3.6, .7), 0, 0)),
    '20260113_PM_toy3_trial02': (  # Looks around
        3.2, (-8, -4, .6), lambda t: (0, 0, .35 * pulse(t, .3, 2.9),
                                      .13 * sin(tau * t / 1.6) * pulse(t, .3, 2.9), 0)),
    '20260113_PM_toy3_trial03': (  # Jumps and turns
        2.2, (6, -4, 1.2), lambda t: (0, 3.6 * pulse(t, .7, 1.4, .2), 0, 0,
                                      7 * max(0., sin(pi * min(1., max(0., (t - .7) / .7)))))),
}


class Camera:
    """Projects points of the box (x, y, z) to the image."""

    def __init__(self, position, target, focal: float):
        self.position, self.focal = np.array(position, float), focal
        self.forward = np.array(target, float) - self.position
        self.forward /= np.linalg.norm(self.forward)
        self.right = np.cross(self.forward, (0, 0, 1))
        self.right /= np.linalg.norm(self.right)
        self.up = np.cross(self.right, self.forward)

    def depth(self, point) -> float:
        """Distance along the direction in which the camera looks."""
        return float((np.array(point, float) - self.position) @ self.forward)

    def project(self, point) -> QtCore.QPointF:
        """Position in the image, in pixels."""
        relative = np.array(point, float) - self.position
        scale = self.focal / self.depth(point)
        return QtCore.QPointF(WIDTH / 2 + scale * float(relative @ self.right),
                              HEIGHT / 2 - scale * float(relative @ self.up))


def simulate(duration: float, start, movements) -> list:
    """For each frame: positions of the segments of the toy, from tail to head, and movements."""
    x, y, heading = start
    phase, frames = 0., []
    for ix in range(round(duration * FPS)):
        speed, rotation, pitch, bend, jump = movements(ix / FPS)
        x, y = x + np.cos(heading) * speed / FPS, y + np.sin(heading) * speed / FPS
        heading += rotation / FPS
        phase += (.6 * abs(speed) ** .5 + .8 * abs(rotation)) * tau / FPS
        wave = min(1.4, .12 * abs(speed) + .3 * abs(rotation))
        point, points = np.array([x, y, RADIUS + jump]), []
        for n in range(N_SEGMENTS):
            points.append(point + (0, 0, wave * (1 + sin(phase - 1.1 * n)) / 2))
            angle, slope = heading + bend * n, pitch * (n / (N_SEGMENTS - 2)) ** .8
            point = point + SPACING * np.array([np.cos(angle) * np.cos(slope),
                                                np.sin(angle) * np.cos(slope), np.sin(slope)])
        shake = wave * sin(phase * 2)
        frames.append((points, heading + bend * (N_SEGMENTS - 1), (speed + shake, rotation, pitch)))
    return frames


def draw_polygon(painter, camera, points, fill=None, line=None):
    """Draw a polygon of the box. fill, line: colors"""
    painter.setPen(QtGui.QPen(QtGui.QColor(line), 2) if line else QtCore.Qt.NoPen)
    painter.setBrush(QtGui.QColor(fill) if fill else QtCore.Qt.NoBrush)
    painter.drawPolygon(QtGui.QPolygonF([camera.project(point) for point in points]))


def draw_ball(painter, camera, center, radius: float, color: str):
    """Draw a ball, with the light coming from above."""
    position, size = camera.project(center), camera.focal * radius / camera.depth(center)
    light = QtGui.QRadialGradient(position + QtCore.QPointF(-.3, -.45) * size, size * 1.5)
    light.setColorAt(0, QtGui.QColor(color).lighter(150))
    light.setColorAt(.45, QtGui.QColor(color))
    light.setColorAt(1, QtGui.QColor(color).darker(210))
    painter.setPen(QtCore.Qt.NoPen)
    painter.setBrush(light)
    painter.drawEllipse(position, size, size)


def draw_scene(painter, camera, points, heading: float):
    """Draw the box and the toy, starting with what is the furthest from the camera."""
    painter.fillRect(0, 0, WIDTH, HEIGHT, QtGui.QColor('#dfe5ea'))
    half, n_tiles = SIDE / 2, 6
    tile = SIDE / n_tiles
    corners = [(-half, -half), (half, -half), (half, half), (-half, half)]
    draw_polygon(painter, camera, [(*c, 0) for c in corners], '#f4efe4', '#8d99a6')
    for i in range(n_tiles):
        for j in range(i % 2, n_tiles, 2):
            x, y = i * tile - half, j * tile - half
            draw_polygon(painter, camera, [(x, y, 0), (x + tile, y, 0), (x + tile, y + tile, 0),
                                           (x, y + tile, 0)], '#e6dfcf')
    for point in points:  # Shadows
        circle = np.linspace(0, tau, 24, endpoint=False)
        size = RADIUS * max(.5, 1 - point[2] / 60)
        draw_polygon(painter, camera, [(point[0] + size * np.cos(a), point[1] + size * np.sin(a), 0)
                                       for a in circle], '#c9c2b2')
    walls = [[(*a, 0), (*b, 0), (*b, WALL), (*a, WALL)]
             for a, b in zip(corners, corners[1:] + corners[:1], strict=True)]
    middle = camera.depth(points[N_SEGMENTS // 2])
    back = [w for w in walls if camera.depth(np.mean(w, axis=0)) > middle]
    for wall in back:
        draw_polygon(painter, camera, wall, '#30a9c6dc', '#8d99a6')
    side = np.array([-np.sin(heading), np.cos(heading), 0])
    ahead = np.array([np.cos(heading), np.sin(heading), 0])
    head = points[-1] + (0, 0, .8)
    balls = [(p, RADIUS, '#f08a24' if n % 2 else '#f6b93b') for n, p in enumerate(points[:-1])]
    balls += [(p + s * side * RADIUS * .8 - (0, 0, RADIUS * .65), 1.2, '#34495e')
              for p in points[:-1] for s in (-1, 1)]  # Wheels
    balls.append((head, RADIUS * 1.25, '#16a085'))
    for s in (-1, 1):  # Eyes and antennas
        balls.append((head + ahead * 3.1 + s * side * 1.7 + (0, 0, 1.6), 1.15, '#ffffff'))
        balls.append((head + ahead * 4. + s * side * 1.8 + (0, 0, 1.7), .55, '#1b2631'))
        balls += [(head + s * side * (1 + .5 * k) + (0, 0, 3.8 + .9 * k), .35, '#34495e')
                  for k in range(4)]
        balls.append((head + s * side * 3 + (0, 0, 7.4), .9, '#e74c3c'))
    for center, radius, color in sorted(balls, key=lambda ball: -camera.depth(ball[0])):
        draw_ball(painter, camera, center, radius, color)
    for wall in walls:
        if not any(wall is other for other in back):
            draw_polygon(painter, camera, wall, '#18a9c6dc', '#8d99a6')


def draw_signals(painter, signals: np.ndarray, ix: int):
    """Plot the movements during the whole snippet, with a line for the current frame."""
    painter.fillRect(0, 0, WIDTH, HEIGHT, QtGui.QColor('white'))
    left, width, height = 20, WIDTH - 40, HEIGHT / 3
    x = left + width * np.arange(len(signals)) / (len(signals) - 1)
    for n, (scale, color) in enumerate([(26, '#2471a3'), (4, '#ca6f1e'), (1.5, '#1e8449')]):
        middle = (n + .5) * height
        painter.setPen(QtGui.QPen(QtGui.QColor('#d5d8dc'), 1))
        painter.drawLine(QtCore.QPointF(left, middle), QtCore.QPointF(left + width, middle))
        painter.setPen(QtGui.QPen(QtGui.QColor(color), 2.5))
        y = middle - signals[:, n] / scale * height * .45
        painter.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(*p) for p in zip(x, y, strict=True)]))
    painter.setPen(QtGui.QPen(QtGui.QColor('#e74c3c'), 2))
    painter.drawLine(QtCore.QPointF(x[ix], 8), QtCore.QPointF(x[ix], HEIGHT - 8))


def write_video(path: Path, n_frames: int, draw):
    """draw: function that draws an image, from a QPainter and the number of the frame"""
    with av.open(str(path), 'w') as container:
        stream = container.add_stream('libx264', rate=FPS, options={'crf': '24'})
        codec = stream.codec_context
        codec.width, codec.height, codec.pix_fmt = WIDTH, HEIGHT, 'yuv420p'
        codec.gop_size = FPS // 2  # To find the frames quickly
        for ix in range(n_frames):
            image = QtGui.QImage(WIDTH, HEIGHT, QtGui.QImage.Format_RGB888)
            painter = QtGui.QPainter(image)
            painter.setRenderHint(QtGui.QPainter.Antialiasing)
            draw(painter, ix)
            painter.end()
            pixels = np.frombuffer(image.constBits(), np.uint8).reshape(HEIGHT, WIDTH, 3)
            container.mux(stream.encode(av.VideoFrame.from_ndarray(pixels.copy(), format='rgb24')))
        container.mux(stream.encode())


def main():
    """Draw all the videos of all the snippets."""
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    app = QtGui.QGuiApplication([])
    FOLDER.mkdir(exist_ok=True)
    for name, snippet in SNIPPETS.items():
        frames = simulate(*snippet)
        signals = np.array([movements for *_, movements in frames])
        for camera_name, settings in CAMERAS.items():
            camera = Camera(*settings)
            write_video(FOLDER / f'{name}_{camera_name}.mp4', len(frames),
                        lambda painter, ix, c=camera, f=frames: draw_scene(painter, c, *f[ix][:2]))
        write_video(FOLDER / f'{name}_imu.mp4', len(frames),
                    lambda painter, ix, s=signals: draw_signals(painter, s, ix))
        print(name)
    app.quit()


if __name__ == '__main__':
    main()
