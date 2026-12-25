# -*- coding: utf-8 -*-
"""巡ねこデスクトップペット v1（2Dスプライト方式）

画面の下を歩いたり座ったり寝たりする、小さい透過ウィンドウのアプリ。
スプライトは sprites/ フォルダの PNG を状態別に読み込む（SPRITES.md 参照）。
本番スプライト（Blender レンダー）に差し替えても、このファイルは無変更でよい。

操作:
  左クリック      : なでる（喜ぶ＋小ジャンプ）
  ドラッグ        : つかんで移動、離すと落ちる
  ダブルクリック  : 10秒間カーソルを追いかける
  右クリック      : メニュー（寝る/起きる、大きさ、終了）
"""
import os
import random
import sys

from PySide6.QtCore import Qt, QTimer, QPoint
from PySide6.QtGui import QPixmap, QCursor, QAction
from PySide6.QtWidgets import QApplication, QLabel, QMenu

BASE = os.path.dirname(os.path.abspath(__file__))
SPRITES = os.path.join(BASE, "sprites")

STATE_FPS = {"idle": 3, "walk": 8, "sit": 2, "sleep": 1, "happy": 6, "drag": 1}
SIZES = {"小": 120, "中": 160, "大": 220}


def load_frames():
    frames = {}
    for name in sorted(os.listdir(SPRITES)):
        if not name.endswith(".png"):
            continue
        state = name.rsplit("_", 1)[0]
        frames.setdefault(state, []).append(QPixmap(os.path.join(SPRITES, name)))
    return frames


class Pet(QLabel):
    def __init__(self):
        super().__init__()
        self.frames = load_frames()
        if not self.frames.get("idle"):
            raise SystemExit("sprites/idle_*.png が見つからない。先に generate_sprites.py を実行して。")
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.display_w = SIZES["中"]
        self.state = "idle"
        self.frame_idx = 0
        self.facing = 1  # 1=右向き, -1=左向き
        self.vy = 0.0
        self.hop = 0
        self.state_until = 0
        self.tick_count = 0
        self.idle_seconds = 0.0
        self.follow_until = 0
        self.drag_offset = None
        self.press_pos = None
        self.moved = False
        self.force_sleep = False
        self.apply_frame()
        self.ground_to(self.ground_y())
        self.move(200, self.ground_y())

        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self.next_frame)
        self.anim_timer.start(120)
        self.tick_timer = QTimer(self)
        self.tick_timer.timeout.connect(self.tick)
        self.tick_timer.start(50)
        self.set_state("idle", 3)

    # ---------- 基本 ----------
    def ground_y(self):
        screen = QApplication.primaryScreen().availableGeometry()
        foot_margin = round(self.height() * 26 / 240)  # 足元より下の余白（SPRITES.md）
        return screen.bottom() - self.height() + 1 + foot_margin

    def ground_to(self, y):
        pass  # 位置決めは move 側で一括管理（将来の窓上座り用フック）

    def set_state(self, state, seconds):
        if state not in self.frames:
            state = "idle"
        self.state = state
        self.frame_idx = 0
        self.state_until = self.tick_count + int(seconds * 20)
        fps = STATE_FPS.get(state, 4)
        self.anim_timer.setInterval(max(60, int(1000 / fps)))
        self.apply_frame()

    def apply_frame(self):
        frames = self.frames[self.state]
        pm = frames[self.frame_idx % len(frames)]
        dpr = self.devicePixelRatioF()
        pm = pm.scaledToWidth(round(self.display_w * dpr), Qt.SmoothTransformation)
        pm.setDevicePixelRatio(dpr)
        if self.facing < 0:
            pm = pm.transformed(__import__("PySide6.QtGui", fromlist=["QTransform"]).QTransform().scale(-1, 1))
        self.setPixmap(pm)
        self.resize(pm.deviceIndependentSize().toSize())

    def next_frame(self):
        self.frame_idx += 1
        self.apply_frame()

    # ---------- ふるまい ----------
    def tick(self):
        self.tick_count += 1
        now = self.tick_count
        ground = self.ground_y()

        # 落下
        if self.drag_offset is None and self.hop == 0 and self.y() < ground:
            self.vy += 1.6
            ny = min(ground, int(self.y() + self.vy))
            self.move(self.x(), ny)
            if ny >= ground:
                self.vy = 0
                if self.state != "sleep":
                    self.set_state("idle", 2)
            return
        self.vy = 0
        if self.drag_offset is None and self.y() > ground:
            self.move(self.x(), ground)

        # ジャンプ（なでられ）
        if self.hop > 0:
            phase = self.hop
            dy = -int(10 * abs(__import__("math").sin(phase / 6.0)))
            self.move(self.x(), ground + dy)
            self.hop -= 1
            if self.hop == 0:
                self.move(self.x(), ground)

        if self.state == "drag":
            return

        # カーソル追従モード
        if now < self.follow_until:
            cx = QCursor.pos().x()
            dx = cx - (self.x() + self.width() // 2)
            if abs(dx) > 30:
                self.facing = 1 if dx > 0 else -1
                if self.state != "walk":
                    self.set_state("walk", 1)
                step = max(2, min(7, abs(dx) // 14))
                self.move(self.x() + self.facing * step, ground)
            elif self.state == "walk":
                self.set_state("idle", 2)
            return

        # 歩行
        if self.state == "walk":
            nx = self.x() + self.facing * 3
            screen = QApplication.primaryScreen().availableGeometry()
            if nx < screen.left() or nx + self.width() > screen.right():
                self.facing *= -1
                nx = self.x() + self.facing * 3
            self.move(nx, ground)
            if now >= self.state_until:
                self.set_state(random.choice(["idle", "sit"]), random.uniform(2, 5))
            return

        # 状態遷移（idle / sit / happy / sleep）
        if now >= self.state_until:
            self.idle_seconds += 0.0  # 明示（将来の拡張用）
            if self.force_sleep:
                self.set_state("sleep", 5)
            elif self.state == "sleep":
                self.set_state("idle", 3)
            elif self.state == "happy":
                self.set_state("idle", 3)
            else:
                r = random.random()
                if r < 0.35:
                    self.facing = random.choice([1, -1])
                    self.set_state("walk", random.uniform(2, 6))
                elif r < 0.55:
                    self.set_state("sit", random.uniform(3, 8))
                elif r < 0.62:
                    self.set_state("sleep", random.uniform(6, 14))
                else:
                    self.set_state("idle", random.uniform(2, 5))

    # ---------- 入力 ----------
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.press_pos = e.globalPosition().toPoint()
            self.drag_offset = e.globalPosition().toPoint() - self.pos()
            self.moved = False
            self.hop = 0  # つかんだらジャンプは中止
        elif e.button() == Qt.RightButton:
            self.show_menu(e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if self.drag_offset is not None and e.buttons() & Qt.LeftButton:
            p = e.globalPosition().toPoint()
            if (p - self.press_pos).manhattanLength() > 6:
                self.moved = True
                if self.state != "drag":
                    self.set_state("drag", 9999)
            self.move(p - self.drag_offset)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            was_drag = self.moved
            self.drag_offset = None
            self.moved = False
            if was_drag:
                self.set_state("idle", 1)  # 落下は tick が処理
            else:
                self.force_sleep = False
                self.set_state("happy", 1.0)
                self.hop = 18

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.follow_until = self.tick_count + 200  # 10秒

    def show_menu(self, pos):
        menu = QMenu(self)
        sleep_act = QAction("寝かせる / 起きる", self)
        sleep_act.triggered.connect(self.toggle_sleep)
        menu.addAction(sleep_act)
        size_menu = menu.addMenu("大きさ")
        for label, w in SIZES.items():
            act = QAction(label, self)
            act.triggered.connect(lambda _=False, w=w: self.set_size(w))
            size_menu.addAction(act)
        menu.addSeparator()
        quit_act = QAction("終了", self)
        quit_act.triggered.connect(QApplication.quit)
        menu.addAction(quit_act)
        menu.exec(pos)

    def toggle_sleep(self):
        self.force_sleep = self.state != "sleep"
        self.set_state("sleep" if self.force_sleep else "idle", 5 if self.force_sleep else 3)

    def set_size(self, w):
        self.display_w = w
        self.apply_frame()
        self.move(self.x(), self.ground_y())


def main():
    app = QApplication(sys.argv)
    pet = Pet()
    pet.show()
    if os.environ.get("MEGURINEKO_SMOKE"):
        QTimer.singleShot(1500, app.quit)
        print("smoke: started, state =", pet.state)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
