# -*- coding: utf-8 -*-
"""巡ねこデスクトップペット v1（2Dスプライト方式）

画面の下を歩いたり座ったり寝たりする、小さい透過ウィンドウのアプリ。
スプライトは sprites/ フォルダの PNG を状態別に読み込む（SPRITES.md 参照）。
本番スプライト（Blender レンダー）に差し替えても、このファイルは無変更でよい。

操作:
  左クリック      : なでる（喜ぶ＋小ジャンプ）
  ドラッグ        : つかんで移動、離すと落ちる
  ダブルクリック  : 10秒間カーソルを追いかける
  右クリック      : メニュー（モード、寝る/起きる、大きさ、終了）

モード（右クリックメニューか、通知領域の猫アイコンで切り替え）:
  タスクバー      : 上の操作。画面の下を左右に歩き、つかんで離すと落ちる
  自由探索        : 真上からの絵でカーソルを追って画面中を歩く。左クリックした所へネコパンチ。
                    たまに上を見上げる。猫を右クリックするとその場で正面を向いてメニューが出る
"""
import functools
import math
import os
import random
import sys
import time

from PySide6.QtCore import Qt, QTimer, QPoint, QPointF, QRect, QRectF
from PySide6.QtGui import QPixmap, QCursor, QAction, QActionGroup, QIcon, QPainter
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QMenu, QSlider, QSystemTrayIcon,
                               QWidget, QWidgetAction)

BASE = os.path.dirname(os.path.abspath(__file__))
SPRITES = os.path.join(BASE, "sprites")

STATE_FPS = {"idle": 3, "walk": 20, "sit": 2, "sleep": 1, "happy": 6, "drag": 1,
             "topidle": 3, "topwalk": 12, "toppunch": 1,
             "fall": 6, "land": 15}
FALL_MIN = 30  # これより低い所からは、落下と着地の姿勢にしない（px）
GRAVITY = 2600  # 落下の加速度（px/秒²）。大きくすると速く落ちる
# 歩きの絵の1周で、地面に着いた足が後ろへ動く速さから出した進む距離（絵の幅に対する割合）。
# この分だけ、コマが替わる時に窓を進める。こうすると接地した足が滑らない（motion_test.py の walk: 歩幅88、接地64%）
WALK_CYCLE = 88 / 0.64 / 1330
ACT_FPS = 15  # しぐさ（act〜 / topact〜）のコマの速さ
SIZES = {"小": 120, "中": 160, "大": 220}
SIZE_MIN, SIZE_MAX = 80, 420  # バーで変えられる幅（元の絵は 640px なので、これ以上はぼやける）


@functools.lru_cache(maxsize=64)
def load_pixmap(path):
    return QPixmap(path)


class Frames(list):
    """コマの一覧。絵は使う時に読む（全部を持つと数百MBになる）"""
    def __getitem__(self, i):
        return load_pixmap(super().__getitem__(i))


def load_frames():
    frames = {}
    names = os.listdir(SPRITES)
    names.sort(key=lambda n: [int(t) if t.isdigit() else t for t in n[:-4].split("_")])  # _2 は _10 より前
    for name in names:
        if not name.endswith(".png"):
            continue
        state = name.rsplit("_", 1)[0]
        frames.setdefault(state, Frames()).append(os.path.join(SPRITES, name))
    return frames


def left_button_down():
    """画面のどこでも、左ボタンが押されているか（Windows のみ）"""
    if sys.platform != "win32":
        return False
    import ctypes
    u = ctypes.windll.user32
    key = 0x02 if u.GetSystemMetrics(23) else 0x01  # 23 = 左右のボタンを入れ替えている
    return bool(u.GetAsyncKeyState(key) & 0x8000)


# 自由探索の位置は、OS の実際の画素の座標で持つ。Qt の座標は、拡大表示の画面が複数あると
# 画面と画面の間に「どこでもない帯」ができ、またぐ時に猫が2か所を行き来して点滅する
def cursor_px():
    """カーソルの位置（実画素）"""
    if sys.platform != "win32":
        return QCursor.pos()
    import ctypes.wintypes
    pt = ctypes.wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return QPoint(pt.x, pt.y)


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
        self.side = False  # 横向きの絵を出しているか（正面なら False）
        self.fall_start = None  # 落ち始めの (時刻, 足元の位置)
        self.hop = 0
        self.walk_x = 0.0
        self.state_until = 0
        self.tick_count = 0
        self.idle_seconds = 0.0
        self.follow_until = 0
        self.drag_offset = None
        self.press_pos = None
        self.moved = False
        self.force_sleep = False
        self.mode = "taskbar"      # "taskbar" / "free"（自由探索）
        self.angle = 0.0           # 自由探索での向き（度。0=右、時計回り）
        self.center = QPointF()    # 自由探索での猫の中心
        self.target = None         # パンチする場所
        self.punch_tick = 0
        self.button_was_down = False
        self.menu_open = False
        self.look_at = 0           # 次に見上げる時刻（tick）
        self.last_act = None
        self.passthrough = False
        self.paw = self.find_paw()
        self.apply_frame()
        self.ground_to(self.ground_y())
        self.move(200, self.ground_y())

        self.anim_timer = QTimer(self)
        self.anim_timer.setTimerType(Qt.PreciseTimer)  # しぐさが滑らかに見えるように
        self.anim_timer.timeout.connect(self.next_frame)
        self.anim_timer.start(120)
        self.tick_timer = QTimer(self)
        self.tick_timer.timeout.connect(self.tick)
        self.tick_timer.start(50)
        self.fall_timer = QTimer(self)  # 落下だけは細かく動かす
        self.fall_timer.setTimerType(Qt.PreciseTimer)
        self.fall_timer.timeout.connect(self.fall_step)
        self.click_timer = QTimer(self)
        self.click_timer.timeout.connect(self.watch_click)
        self.set_state("idle", 3)
        self.make_tray()

    # ---------- 基本 ----------
    def ground_y(self):
        screen = QApplication.primaryScreen().availableGeometry()
        foot_margin = round(self.width() * 52 / 640)  # 足元より下の余白（絵の高さは違っても、下の余白は同じ。SPRITES.md）
        return screen.bottom() - self.height() + 1 + foot_margin

    # タスクバーモードの位置も実画素で扱う（Qt の座標は画面の間に隙間ができ、またぐと窓が飛ぶ）
    def scale(self):
        return QApplication.primaryScreen().devicePixelRatio()

    def work_px(self):
        """主モニタの、タスクバーを除いた範囲（実画素）"""
        if sys.platform != "win32":
            return QApplication.primaryScreen().availableGeometry()
        import ctypes.wintypes
        r = ctypes.wintypes.RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)  # SPI_GETWORKAREA
        return QRect(r.left, r.top, r.right - r.left, r.bottom - r.top)

    def ground_px(self):
        """足がタスクバーの上に来る時の、窓の上端（実画素）"""
        r = self.window_rect()
        return self.work_px().bottom() + 1 - r.height() + round(r.width() * 52 / 640)

    def ground_to(self, y):
        pass  # 位置決めは move 側で一括管理（将来の窓上座り用フック）

    def set_state(self, state, seconds, side=False):
        if state not in self.frames:
            state = "idle"
        self.state = state
        self.side = side or state == "walk"  # 歩き以外は正面。横向き中のアクションは side で引き継ぐ
        self.frame_idx = 0
        self.state_until = self.tick_count + int(seconds * 20)
        fps = ACT_FPS if self.is_act() else STATE_FPS.get(state, 4)
        self.anim_timer.setInterval(max(30, int(1000 / fps)))
        self.apply_frame()

    def is_act(self):
        return self.state.startswith(("act", "topact"))

    def play_act(self, prefix):
        """しぐさを1つ、最後まで再生する（直前と同じものは選ばない）"""
        names = [s for s in self.frames if s.startswith(prefix)]
        if not names:
            return False
        others = [s for s in names if s != self.last_act] or names
        self.last_act = random.choice(others)
        self.set_state(self.last_act, 9999)
        return True

    def end_act(self):
        if self.mode == "free":
            self.look_at = self.tick_count + random.randint(80, 200)
            self.set_state("topidle", 0)
        else:
            self.set_state("idle", random.uniform(1.5, 4))

    def apply_frame(self):
        if self.mode == "free":
            self.apply_free_frame()
            return
        frames = self.frames[self.state]
        flip = False
        if self.side:
            name = self.state if self.state == "walk" else self.state + "side"
            frames = self.frames.get(name, frames)
            if self.facing < 0:
                # 左向きは左から描いた絵を使う（反転するとピアスが左耳に移る）。無い時だけ反転
                left = self.frames.get(name + "L")
                frames, flip = (left, False) if left else (frames, True)
        pm = frames[self.frame_idx % len(frames)]
        dpr = self.devicePixelRatioF()
        pm = pm.scaledToWidth(round(self.display_w * dpr), Qt.SmoothTransformation)
        pm.setDevicePixelRatio(dpr)
        if flip:
            pm = pm.transformed(__import__("PySide6.QtGui", fromlist=["QTransform"]).QTransform().scale(-1, 1))
        old = self.window_rect() if self.isVisible() else None
        self.setPixmap(pm)
        self.resize(pm.deviceIndependentSize().toSize())
        if old is None:
            return
        # 落下の絵は縦に長い。つまんでいる時以外は、足元を動かさず上に伸び縮みさせる
        new = self.window_rect()
        y = old.y() if self.drag_offset is not None else old.y() + old.height() - new.height()
        if (new.x(), new.y()) != (old.x(), y):
            self.move_px(old.x(), y)

    def next_frame(self):
        if self.state == "toppunch":
            return  # パンチのコマは tick_free が進める
        self.frame_idx += 1
        if self.is_act() and self.frame_idx >= len(self.frames[self.state]):
            self.end_act()
            return
        if self.state == "land" and self.frame_idx >= len(self.frames["land"]):
            self.set_state("idle", random.uniform(1.5, 3))  # 着地し終わったら正面に戻る
            return
        self.apply_frame()
        if self.state == "walk" and self.mode == "taskbar":
            self.walk_step()

    def walk_step(self):
        """コマが1つ進んだ分だけ窓を進める（接地した足が地面の同じ所に残る）"""
        if self.drag_offset is not None or self.fall_timer.isActive() or self.hop:
            return
        r, work = self.window_rect(), self.work_px()
        if abs(self.walk_x - r.x()) > 3:  # 歩き以外で動いた後は今の場所から。1〜2pxは Qt の座標の丸めなので無視する
            self.walk_x = float(r.x())
        step = WALK_CYCLE / len(self.frames["walk"]) * self.display_w * self.scale()
        x = self.walk_x + self.facing * step
        if (x < work.left() and self.facing < 0) or (x + r.width() > work.right() + 1 and self.facing > 0):
            self.facing *= -1
            x = self.walk_x + self.facing * step
            self.apply_frame()
        self.walk_x = x
        self.move_px(round(x), self.ground_px())
        self.repaint()  # 絵と位置を同時に替える

    # ---------- ふるまい ----------
    def start_fall(self):
        high = self.ground_px() - self.window_rect().y() > FALL_MIN * self.scale()
        if self.state not in ("fall", "sleep") and high and "fall" in self.frames:
            self.set_state("fall", 9999)  # お尻と後ろ足としっぽを上、前足を下へ（正面）
        r = self.window_rect()
        self.fall_start = (time.perf_counter(), r.x(), r.y() + r.height())
        self.fall_timer.start(10)

    def fall_step(self):
        """重力で落ちる。落ち始めからの時間で位置を決める（タイマーがずれても速さは変わらない）"""
        if self.mode != "taskbar" or self.drag_offset is not None:
            self.fall_timer.stop()
            return
        t0, x0, bottom0 = self.fall_start
        r, work, ground = self.window_rect(), self.work_px(), self.ground_px()
        t = time.perf_counter() - t0
        ny = min(ground, round(bottom0 + GRAVITY * self.scale() * t * t / 2) - r.height())
        # 主モニタの横からはみ出た所で放した時は、落ちながら内側へ寄る（見えない所に着地しない）
        tx = max(work.left(), min(x0, work.right() + 1 - r.width()))
        f = max(0.0, min(1.0, (ny + r.height() - bottom0) / max(1, ground + r.height() - bottom0)))
        self.move_px(round(x0 + (tx - x0) * f), ny)
        if ny >= ground:
            self.fall_timer.stop()
            if self.state == "fall":
                self.set_state("land", 9999)
                self.move_px(self.window_rect().x(), self.ground_px())
            elif self.state != "sleep":
                self.set_state("idle", 2)

    def tick(self):
        self.tick_count += 1
        now = self.tick_count
        if self.mode == "free":
            self.tick_free()
            return
        r, ground = self.window_rect(), self.ground_px()

        # 落下（動かすのは fall_step）
        if self.drag_offset is None and self.hop == 0 and r.y() < ground:
            if not self.fall_timer.isActive():
                self.start_fall()
            return
        if self.drag_offset is None and r.y() > ground:
            self.move_px(r.x(), ground)

        # ジャンプ（なでられ）
        if self.hop > 0:
            dy = -int(10 * self.scale() * abs(math.sin(self.hop / 6.0)))
            self.hop -= 1
            self.move_px(r.x(), ground + (dy if self.hop else 0))

        if self.state in ("drag", "land"):
            return  # 着地の動きは next_frame が終わらせる

        # カーソル追従モード（進むのは walk_step。遠い時は足を速く回す）
        if now < self.follow_until:
            r = self.window_rect()
            k = self.scale()
            dx = cursor_px().x() - (r.x() + r.width() // 2)
            if abs(dx) > 30 * k:
                self.facing = 1 if dx > 0 else -1
                if self.state != "walk":
                    self.set_state("walk", 1)
                ms = 30 if abs(dx) > 200 * k else 1000 // STATE_FPS["walk"]
                if self.anim_timer.interval() != ms:
                    self.anim_timer.setInterval(ms)
            elif self.state == "walk":
                self.set_state("idle", 2)
            return

        # 歩行（進むのは walk_step）
        if self.state == "walk":
            if now >= self.state_until:
                self.set_state(random.choice(["idle", "sit"]), random.uniform(2, 5))
            return

        # 状態遷移（idle / sit / happy / sleep）
        if now >= self.state_until:
            self.idle_seconds += 0.0  # 明示（将来の拡張用）
            if self.force_sleep:
                self.set_state("sleep", 5, self.side)
            elif self.state == "sleep":
                self.set_state("idle", 3)
            elif self.state == "happy":
                self.set_state("idle", 3)
            else:
                r = random.random()
                if r < 0.30:
                    self.facing = random.choice([1, -1])
                    self.set_state("walk", random.uniform(2, 6))
                elif r < 0.45:
                    self.set_state("sit", random.uniform(3, 8))
                elif r < 0.52:
                    self.set_state("sleep", random.uniform(6, 14))
                elif r < 0.85 and self.play_act("act"):
                    pass  # しぐさ（首かしげ・見回す など）
                else:
                    self.set_state("idle", random.uniform(2, 5))

    # ---------- 入力 ----------
    def mousePressEvent(self, e):
        if self.mode == "free":
            if e.button() == Qt.RightButton:
                self.show_free_menu(e.globalPosition().toPoint())
            return
        if e.button() == Qt.LeftButton:
            self.press_pos = cursor_px()
            self.drag_offset = self.press_pos - self.window_rect().topLeft()
            self.moved = False
            self.hop = 0  # つかんだらジャンプは中止
        elif e.button() == Qt.RightButton:
            self.show_menu(e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if self.drag_offset is not None and e.buttons() & Qt.LeftButton:
            p = cursor_px()
            if (p - self.press_pos).manhattanLength() > 6 * self.scale():
                self.moved = True
                if self.state != "drag":
                    self.set_state("drag", 9999, self.side)
            q = p - self.drag_offset
            self.move_px(q.x(), q.y())

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            was_drag = self.moved
            self.drag_offset = None
            self.moved = False
            if was_drag:
                self.set_state("idle", 1, self.side)  # 落下は tick が処理（着地で正面に戻る）
            else:
                self.force_sleep = False
                self.set_state("happy", 1.0, self.side)
                self.hop = 18

    def mouseDoubleClickEvent(self, e):
        if self.mode == "taskbar" and e.button() == Qt.LeftButton:
            self.follow_until = self.tick_count + 200  # 10秒

    def build_menu(self, menu):
        mode_menu = menu.addMenu("モード")
        group = QActionGroup(mode_menu)
        for label, mode in (("タスクバー", "taskbar"), ("自由探索", "free")):
            act = QAction(label, group, checkable=True)
            act.setChecked(self.mode == mode)
            act.setEnabled(mode == "taskbar" or self.paw is not None)
            act.triggered.connect(lambda _=False, m=mode: self.set_mode(m))
            mode_menu.addAction(act)
        if self.mode == "taskbar":
            sleep_act = QAction("寝かせる / 起きる", menu)
            sleep_act.triggered.connect(self.toggle_sleep)
            menu.addAction(sleep_act)
        size_menu = menu.addMenu("大きさ")
        for label, w in SIZES.items():
            act = QAction(label, size_menu)
            act.triggered.connect(lambda _=False, w=w: self.set_size(w))
            size_menu.addAction(act)
        size_menu.addSeparator()
        size_menu.addAction(self.make_size_bar(size_menu))
        menu.addSeparator()
        quit_act = QAction("終了", menu)
        quit_act.triggered.connect(QApplication.quit)
        menu.addAction(quit_act)

    def make_size_bar(self, menu):
        """大きさを自由に変えるバー（動かすとすぐ反映）"""
        box = QWidget(menu)
        row = QHBoxLayout(box)
        row.setContentsMargins(12, 4, 12, 4)
        bar = QSlider(Qt.Horizontal, box)
        bar.setRange(SIZE_MIN, SIZE_MAX)
        bar.setValue(self.display_w)
        bar.setMinimumWidth(180)
        value = QLabel(str(self.display_w), box)
        value.setMinimumWidth(28)
        bar.valueChanged.connect(lambda w: (value.setText(str(w)), self.set_size(w)))
        row.addWidget(bar)
        row.addWidget(value)
        action = QWidgetAction(menu)
        action.setDefaultWidget(box)
        return action

    def show_menu(self, pos):
        menu = QMenu(self)
        self.build_menu(menu)
        menu.exec(pos)

    def show_free_menu(self, pos):
        """自由探索で猫を右クリック: その場で正面を向き、メニューを閉じたら真上の姿に戻る"""
        self.menu_open = True
        self.target = None
        self.set_state("idle", 9999)
        self.show_menu(pos)
        self.menu_open = False
        if self.mode == "free":
            self.button_was_down = True  # メニューを閉じたクリックではパンチしない
            self.look_at = self.tick_count + random.randint(80, 200)
            self.set_state("topidle", 0)

    def make_tray(self):
        """通知領域の猫アイコン（猫がどこにいても操作できる）"""
        pm = self.frames["idle"][0]
        side = pm.width() // 2
        icon = pm.copy((pm.width() - side) // 2, pm.height() // 12, side, side)
        self.tray = QSystemTrayIcon(QIcon(icon), self)
        self.tray.setToolTip("巡ねこ")
        self.tray_menu = QMenu()
        self.tray_menu.aboutToShow.connect(self.refresh_tray_menu)
        self.refresh_tray_menu()
        self.tray.setContextMenu(self.tray_menu)
        self.tray.show()

    def refresh_tray_menu(self):
        self.tray_menu.clear()
        self.build_menu(self.tray_menu)

    # ---------- 自由探索モード ----------
    def find_paw(self):
        """パンチの絵で、中心から前足の先までのずれ（画像の幅を 1 とした値）"""
        frames = self.frames.get("toppunch")
        if not frames or "topidle" not in self.frames or "topwalk" not in self.frames:
            return None
        img = frames[1].toImage()
        for x in range(img.width() - 1, -1, -1):
            ys = [y for y in range(img.height()) if img.pixelColor(x, y).alpha() > 200]
            if ys:
                return QPointF((x - 8 - img.width() / 2) / img.width(), (ys[len(ys) // 2] - img.height() / 2) / img.width())

    def set_mode(self, mode):
        if mode == self.mode or (mode == "free" and self.paw is None):
            return
        mid = self.window_rect().center()  # 実画素
        self.mode = mode
        self.force_sleep = False
        self.follow_until = 0
        self.hop = 0
        self.fall_timer.stop()
        self.drag_offset = None
        self.target = None
        self.menu_open = False
        if mode == "free":
            self.center = QPointF(mid)
            self.angle = 0.0 if self.facing > 0 else 180.0
            self.button_was_down = True
            self.look_at = self.tick_count + random.randint(80, 200)
            self.set_state("topidle", 0)
            self.click_timer.start(15)
        else:
            self.click_timer.stop()
            primary = QApplication.primaryScreen()
            full, screen, d = primary.geometry(), primary.availableGeometry(), primary.devicePixelRatio()
            self.set_state("idle", 1)
            # タスクバーは主モニタだけ。別のモニタにいた時は、主モニタの上から落ちてくる
            lx = full.x() + (mid.x() - full.x()) / d
            ly = full.y() + (mid.y() - full.y()) / d
            if not full.contains(round(lx), round(ly)):
                ly = full.top()
            x = max(screen.left(), min(round(lx) - self.width() // 2, screen.right() - self.width()))
            y = max(full.top(), min(round(ly) - self.height() // 2, self.ground_y()))  # 高い所からは落ちる
            self.move_px(round(full.x() + (x - full.x()) * d), round(full.y() + (y - full.y()) * d))
        self.set_passthrough(False)
        self.show()

    def set_passthrough(self, on):
        """猫の体もマウスを素通しにする（パンチ中だけ。押した場所を前足がふさがないように）。透明な所はいつも素通し"""
        if on == self.passthrough or sys.platform != "win32":
            return
        import ctypes
        u = ctypes.windll.user32
        hwnd = int(self.winId())
        style = u.GetWindowLongW(hwnd, -20)  # GWL_EXSTYLE
        u.SetWindowLongW(hwnd, -20, style | 0x20 if on else style & ~0x20)  # WS_EX_TRANSPARENT
        self.passthrough = on

    def window_rect(self):
        """窓の位置と大きさ（実画素）"""
        if sys.platform != "win32":
            return self.geometry()
        import ctypes.wintypes
        r = ctypes.wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(int(self.winId()), ctypes.byref(r))
        return QRect(r.left, r.top, r.right - r.left, r.bottom - r.top)

    def move_px(self, x, y):
        if sys.platform != "win32":
            self.move(x, y)
            return
        import ctypes
        ctypes.windll.user32.SetWindowPos(int(self.winId()), 0, x, y, 0, 0, 0x0015)  # 大きさ・重なり順・フォーカスは変えない

    def on_cat(self, pos):
        rect = self.window_rect()
        if not rect.contains(pos):
            return False
        local = pos - rect.topLeft()
        return self.pixmap().toImage().pixelColor(local).alpha() > 0

    def apply_free_frame(self):
        frames = self.frames[self.state]
        dpr = self.devicePixelRatioF()
        size = round(self.display_w * dpr)
        src = frames[self.frame_idx % len(frames)].scaledToWidth(size, Qt.SmoothTransformation)
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.translate(size / 2, size / 2)
        if self.state.startswith("top"):  # 真上の絵は進む向きへ回す。正面の絵は回さない
            painter.rotate(self.angle)
        w, h = src.width(), src.height()
        painter.drawPixmap(QRectF(-w / 2, -h / 2, w, h), src, QRectF(src.rect()))
        painter.end()
        pm.setDevicePixelRatio(dpr)
        self.setPixmap(pm)
        if self.width() != self.display_w or self.height() != self.display_w:
            self.resize(self.display_w, self.display_w)
        self.move_px(round(self.center.x() - size / 2), round(self.center.y() - size / 2))

    def watch_click(self):
        down = left_button_down()
        if (down and not self.button_was_down and not self.menu_open
                and QApplication.activePopupWidget() is None and not self.on_cat(cursor_px())):
            self.target = QPointF(cursor_px())
            if self.state == "toppunch" or self.is_act():
                self.set_state("topidle", 0)
        self.button_was_down = down

    def turn_to(self, goal, limit):
        diff = (goal - self.angle + 180) % 360 - 180
        self.angle += max(-limit, min(limit, diff))

    def tick_free(self):
        if self.menu_open:
            return
        self.set_passthrough(self.target is not None)
        if self.state == "toppunch":
            self.punch_tick += 1
            frame = 0 if self.punch_tick < 3 else 1 if self.punch_tick < 8 else 2
            if self.punch_tick >= 11:
                self.target = None
                self.set_state("topidle", 0)
            elif frame != self.frame_idx:
                self.frame_idx = frame
                self.apply_frame()
            return
        k = self.devicePixelRatioF()  # 長さと速さは、いる画面の拡大率に合わせて実画素にする
        width = self.display_w * k
        reach = math.hypot(self.paw.x(), self.paw.y()) * width
        aim = self.target if self.target is not None else QPointF(cursor_px())
        to_aim = aim - self.center
        heading = math.degrees(math.atan2(to_aim.y(), to_aim.x()))
        if self.target is None:
            # カーソルを追う。鼻先の手前で止まる
            gap = math.hypot(to_aim.x(), to_aim.y()) - reach
            moving = gap > (4 if self.state == "topwalk" else 30) * k
            step = max(3.0 * k, min(12.0 * k, gap / 8))
            goal = QPointF(to_aim.x(), to_aim.y())
        else:
            # 前足の先がクリックした所に届く位置と向きへ
            heading -= math.degrees(math.atan2(self.paw.y(), self.paw.x()))
            r = math.radians(heading)
            px, py = self.paw.x() * width, self.paw.y() * width
            stand = aim - QPointF(px * math.cos(r) - py * math.sin(r), px * math.sin(r) + py * math.cos(r))
            goal = stand - self.center
            gap = math.hypot(goal.x(), goal.y())
            moving = gap > 3 * k
            step = 22.0 * k
        if moving:
            self.turn_to(heading, 20)
            if self.state != "topwalk":
                self.set_state("topwalk", 0)
            length = math.hypot(goal.x(), goal.y())
            self.center += goal * (min(step, gap) / length)
            self.apply_frame()
        elif self.target is not None:
            self.center += goal
            self.angle = heading
            self.punch_tick = 0
            self.set_state("toppunch", 0)
        elif self.is_act():
            pass  # 再生が終わると next_frame が戻す
        elif self.state != "topidle":
            self.set_state("topidle", 0)
        elif self.tick_count >= self.look_at:
            self.play_act("topact")

    def toggle_sleep(self):
        self.force_sleep = self.state != "sleep"
        if self.force_sleep:
            self.set_state("sleep", 5, self.side)
        else:
            self.set_state("idle", 3)

    def set_size(self, w):
        self.display_w = w
        self.apply_frame()
        if self.mode == "taskbar":
            self.move_px(self.window_rect().x(), self.ground_px())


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
