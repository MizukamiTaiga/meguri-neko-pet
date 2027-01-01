# -*- coding: utf-8 -*-
"""巡ねこデスクトップペット v1（2Dスプライト方式）

画面の下を歩いたり座ったり寝たりする、小さい透過ウィンドウのアプリ。
スプライトは sprites/ フォルダの PNG を状態別に読み込む（SPRITES.md 参照）。
本番スプライト（Blender レンダー）に差し替えても、このファイルは無変更でよい。

操作:
  左クリック      : なでる（喜ぶ＋小ジャンプ）
  ドラッグ        : つかんで移動、離すと落ちる
  ダブルクリック  : 10秒間カーソルを追いかける
  連打            : 怒って裏へ隠れ、画面の奥から飛び出してくる。しばらく不機嫌になる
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
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import Qt, QTimer, QPoint, QPointF, QRect, QRectF
from PySide6.QtGui import QImage, QPixmap, QCursor, QAction, QActionGroup, QBitmap, QIcon, QPainter, QRegion
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QMenu, QSlider, QSystemTrayIcon,
                               QWidget, QWidgetAction)

BASE = os.path.dirname(os.path.abspath(__file__))
SPRITES = os.path.join(BASE, "sprites")
SOUNDS = os.path.join(BASE, "sounds")

# ---------- 怒って大ジャンプ（ここの数字で調整する） ----------
RAGE_CLICKS = 5       # 何回続けてクリックしたら怒るか
RAGE_GAP = 0.25       # 連打とみなすクリックの間隔（秒）。これより空いたら数え直す
RAGE_MARK = 0.3       # 怒りマークを出す「溜め」（秒）
RAGE_HIDE = 0.15      # 裏へ隠れる時間（秒）
RAGE_WAIT = 0.25      # 隠れたまま、何も出ない間（秒）
RAGE_JUMP = 0.35      # 画面の奥から手前へ飛び出してくる時間（秒）。飛びかかりの絵を、この時間で順に出す
RAGE_FADE = 6         # 飛び出しの最初の何枚で、薄い所からはっきりさせるか（奥へ戻る時は逆に消える）
RAGE_SHAKE = 18       # ぶつかった時の揺れ幅（px）
RAGE_SHAKE_TIME = 0.2  # 揺れている時間（秒）
RAGE_HOLD = 2.0       # 揺れがおさまったあと、鼻のドアップのまま止まっている時間（秒）
RAGE_TO_EYE = 0.95    # 鼻が離れ、首をかしげて右目でのぞき込み、ぐっとにらむまでの時間（秒）
RAGE_EYE = 0.35       # のぞき込んだまま止まっている時間（秒）
RAGE_OUT = 0.3        # 下へすべって、画面の外へ出る時間（秒）
RAGE_BACK = 0.25      # 右目の絵（angryeye_・angryout_）が無い時に、奥へ引っ込んで消える時間（秒）
RAGE_RISE = 0.25      # 元の場所に、裏からぬっと出てくる時間（秒）
GRUMPY_TIME = 10.0    # 不機嫌の長さ（秒）。この間は怒らない

STATE_FPS = {"idle": 3, "walk": 20, "sit": 2, "sleep": 1, "happy": 6, "drag": 1,
             "topidle": 3, "topwalk": 12, "toppunch": 1,
             "fall": 6, "land": 15,
             "angry": 60, "grumpy": 20}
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


def monitor_px(rect):
    """rect がある画面の（全体, タスクバーを除いた範囲）。実画素"""
    if sys.platform != "win32":
        s = QApplication.screenAt(rect.center()) or QApplication.primaryScreen()
        return s.geometry(), s.availableGeometry()
    import ctypes
    import ctypes.wintypes as w

    class Info(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("full", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]
    u = ctypes.windll.user32
    u.MonitorFromRect.restype = w.HMONITOR
    u.GetMonitorInfoW.argtypes = [w.HMONITOR, ctypes.POINTER(Info)]
    r = w.RECT(rect.x(), rect.y(), rect.x() + rect.width(), rect.y() + rect.height())
    info = Info(size=ctypes.sizeof(Info))
    u.GetMonitorInfoW(u.MonitorFromRect(ctypes.byref(r), 2), ctypes.byref(info))  # 2 = いちばん近い画面
    return tuple(QRect(q.left, q.top, q.right - q.left, q.bottom - q.top) for q in (info.full, info.work))


def play_sound(name):
    """sounds/ の wav を鳴らす（待たない）。ファイルが無い・鳴らせない時は、音なしで続ける"""
    path = os.path.join(SOUNDS, name + ".wav")
    if sys.platform != "win32" or not os.path.exists(path):
        return
    try:
        import winsound
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except (ImportError, RuntimeError):
        pass


@functools.lru_cache(maxsize=16)
def visible_box(path):
    """絵の中で、猫が描かれている範囲（絵の幅を 1 とした値）"""
    img = load_pixmap(path).toImage()
    box = QRegion(QBitmap.fromImage(img.createAlphaMask())).boundingRect()
    w = img.width()
    return QRectF(box.x() / w, box.y() / w, box.width() / w, box.height() / w)


class RageOverlay(QWidget):
    """怒りの演出を描く、画面ひとつ分の透明な窓。窓は動かさず、中の絵だけを動かす"""
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.area = QRect()
        self.bounds = QRectF()
        self.items = []
        self.opacity = 1.0

    def place(self, area, screen):
        """area（実画素）に置く"""
        self.area = area
        self.items = []
        self.bounds = QRectF(area)
        self.winId()
        self.windowHandle().setScreen(screen)
        d = screen.devicePixelRatio() if sys.platform == "win32" else 1
        self.resize(math.ceil(area.width() / d), math.ceil(area.height() / d))
        self.fit()
        self.show()
        self.fit()  # 拡大率の違う画面へ移ると、大きさが変わることがある

    def fit(self):
        a = self.area
        if sys.platform != "win32":
            self.move(a.topLeft())
            return
        import ctypes
        ctypes.windll.user32.SetWindowPos(int(self.winId()), 0, a.x(), a.y(), a.width(), a.height(), 0x0010)

    def draw(self, *items, opacity=1.0):
        """items = (絵, 置く場所, はみ出しを切る範囲 か None)。場所は実画素"""
        old = self.bounds
        self.bounds = QRectF()
        for _, rect, _ in items:
            self.bounds = self.bounds.united(rect)
        self.opacity = opacity
        self.items = items
        # 絵のある所だけを書きかえる（4Kの画面では、全体を書きかえると遅い）
        d = self.devicePixelRatioF() if sys.platform == "win32" else 1
        dirty = old.united(self.bounds).translated(-self.area.x(), -self.area.y())
        dirty = QRectF(dirty.x() / d, dirty.y() / d, dirty.width() / d, dirty.height() / d)
        self.repaint(dirty.toAlignedRect().adjusted(-2, -2, 2, 2) & self.rect())

    def paintEvent(self, e):
        painter = QPainter(self)
        k = 1 / self.devicePixelRatioF() if sys.platform == "win32" else 1
        painter.scale(k, k)
        painter.translate(-self.area.topLeft())
        painter.setOpacity(self.opacity)
        for pm, rect, clip in self.items:
            painter.setClipping(clip is not None)
            if clip is not None:
                painter.setClipRect(clip)
            # 画面いっぱいの絵は、なめらかに伸ばすと遅い。小さい間だけなめらかにする
            painter.setRenderHint(QPainter.SmoothPixmapTransform, rect.width() < 1.02 * pm.width())
            (painter.drawImage if isinstance(pm, QImage) else painter.drawPixmap)(rect, pm, QRectF(pm.rect()))
        painter.end()


class Pet(QLabel):
    def __init__(self):
        super().__init__()
        self.frames = load_frames()
        if not self.frames.get("idle"):
            raise SystemExit("sprites/idle_*.png が見つからない。sprites フォルダごと置き直して。")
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
        self.click_count = 0       # 連打の数
        self.click_time = 0        # 前のクリックを押した時刻（ミリ秒）
        self.press_time = 0
        self.rage = None           # 怒りの演出の途中なら、その中身
        self.grumpy_until = 0.0    # 不機嫌が終わる時刻
        self.overlay = RageOverlay()
        self.paw = self.find_paw()
        self.apply_frame()
        self.ground_to(self.ground_y())
        self.move(200, self.ground_y())

        self.loader = ThreadPoolExecutor(3)  # 怒った時の大きな絵を読む係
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
        self.rage_timer = QTimer(self)
        self.rage_timer.setTimerType(Qt.PreciseTimer)
        self.rage_timer.timeout.connect(self.rage_step)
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
        if self.grumpy() and state in ("idle", "happy", "topidle") and "grumpy" in self.frames:
            state, side = "grumpy", False  # 不機嫌の間は、なでても喜ばない
        if state not in self.frames:
            state = "idle"
        self.state = state
        self.side = side or state == "walk"  # 歩き以外は正面。横向き中のアクションは side で引き継ぐ
        self.frame_idx = 0
        self.state_until = self.tick_count + int(seconds * 20)
        fps = ACT_FPS if self.is_act() else STATE_FPS.get(state, 4)
        self.anim_timer.setInterval(max(16, int(1000 / fps)))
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
        if self.state == "angry":  # 身を低くしたら、そのまま止まる
            self.frame_idx = min(self.frame_idx, len(self.frames["angry"]) - 1)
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
        if self.rage:
            return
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

        # 不機嫌（その場で動かない。メニューで寝かせた時だけは寝る）
        if self.grumpy() and self.state != "sleep":
            if self.state != "grumpy":
                self.set_state("idle", 1)
            return
        if self.state == "grumpy":
            self.set_state("idle", 2)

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

    # ---------- 怒って大ジャンプ ----------
    def grumpy(self):
        return time.perf_counter() < self.grumpy_until

    def count_click(self):
        """離した時に呼ぶ。押した時刻の間隔が短いまま続いたら True（ドラッグは数えない）"""
        dragged = self.moved or (self.press_pos is not None
                                 and (cursor_px() - self.press_pos).manhattanLength() > 6 * self.scale())
        if dragged or self.grumpy():
            self.click_count = 0
            return False
        quick = self.press_time - self.click_time <= RAGE_GAP * 1000
        self.click_count = self.click_count + 1 if quick else 1
        self.click_time = self.press_time
        return self.click_count >= RAGE_CLICKS

    def start_rage(self):
        self.click_count = 0
        self.follow_until = 0      # 追いかけるのもやめる
        self.force_sleep = False
        self.hop = 0
        self.target = None
        self.fall_timer.stop()
        self.set_passthrough(False)
        self.set_state("angry", 9999)
        free = self.mode == "free"
        r = self.window_rect()
        if not free:
            self.move_px(r.x(), self.ground_px())
            r = self.window_rect()
        full, work = monitor_px(r)
        now = self.frames[self.state]
        pm = now[len(now) - 1]  # 溜めきった姿
        h = r.width() * pm.height() / pm.width()
        cat = QRectF(r.x(), r.y() + (r.height() - h) / (2 if free else 1), r.width(), h)
        # 怒りマーク: 頭の上
        m = cat.width() * 0.26
        top = cat.y() + visible_box(list.__getitem__(now, 0)).top() * cat.width()
        mark = QRectF(cat.center().x() - m / 2 + cat.width() * 0.1, max(top - m * 0.85, full.top()), m, m)
        jump = list(list.__iter__(self.frames.get("angryjump") or now))
        press = list(list.__iter__(self.frames.get("angrynose") or []))  # ぶつかって鼻がつぶれる絵。無ければ、つぶれずに止まる
        leave = [list(list.__iter__(self.frames.get(k) or [])) for k in ("angryeye", "angryout")]
        self.rage = {"t0": None, "phase": "mark", "free": free, "full": full, "work": work, "cat": cat, "pm": pm,
                     "jump": jump, "press": press, "ready": {},
                     # 溜めと、隠れている間に、大きな絵を並行して読む（怒り終わったら捨てる）
                     "loaded": [self.loader.submit(self.load_flying, f) for f in jump + press],
                     "leave": leave if all(leave) else [], "shots": []}
        self.overlay.place(full, self.screen())
        self.rage["mark"] = (self.frames["angrymark"][0], mark) if self.frames.get("angrymark") else None
        self.rage["t0"] = time.perf_counter()
        self.rage_timer.start(6)

    def rage_enter(self, phase):
        if self.rage["phase"] == phase:
            return False
        self.rage["phase"] = phase
        return True

    def rage_step(self):
        """溜め → 裏へ隠れる → 奥から飛び出す → 鼻のドアップで止まる → 右目を映す → 下へ消える → 裏から出てくる、の順。
        時刻で決めるので、処理が遅れても長さは変わらない"""
        g = self.rage
        t = time.perf_counter() - g["t0"]
        if g["phase"] in ("mark", "hide", "wait"):
            t -= RAGE_MARK
            if t < 0:
                self.draw_mark(t + RAGE_MARK)
                return
            if t < RAGE_HIDE:
                self.rage_enter("hide")
                self.draw_hidden(g["pm"], (t / RAGE_HIDE) ** 2)
                self.setWindowOpacity(0)  # 元の猫は隠す（窓の位置は動かさない）
                return
            self.setWindowOpacity(0)
            if self.rage_enter("wait"):
                self.overlay.draw()
            for f in g["loaded"][:8]:
                if f not in g["ready"] and f.done():
                    g["ready"][f] = self.loader.submit(self.widen, f)
            if t < RAGE_HIDE + RAGE_WAIT or not all(f.done() for f in g["loaded"]):
                return
            self.rage_enter("jump")
            g["t0"] = time.perf_counter()  # ここからは、飛び出した時刻から数える
            t = 0.0
            play_sound("angryjump")
        if t < RAGE_JUMP:
            self.draw_flying(t / RAGE_JUMP)
            return
        t -= RAGE_JUMP
        if t < RAGE_SHAKE_TIME:
            if self.rage_enter("shake"):
                play_sound("angryland")
            u = t / RAGE_SHAKE_TIME
            a = RAGE_SHAKE * self.overlay.devicePixelRatioF() * (1 - u) ** 2
            self.draw_flying(1, a * math.sin(u * 6 * math.pi), a * math.cos(u * 6 * math.pi), press=u)
            return
        t -= RAGE_SHAKE_TIME
        if g["leave"] and not g["shots"]:  # 鼻で止まっている間に、右目へ移る絵と、下へ消える絵を読む
            g["shots"] = [self.loader.submit(self.load_flying, f) for part in g["leave"] for f in part]
        if t < RAGE_HOLD:
            if self.rage_enter("hold"):
                self.draw_flying(1, press=1)  # 1回だけ描いて、完全に止める
                if g["leave"]:
                    g["loaded"] = []  # 飛び出しの絵はもう使わない。メモリを空ける
            for f in g["shots"][:8]:  # 動きだす時に待たないよう、最初の数枚を広げておく
                if f not in g["ready"] and f.done():
                    g["ready"][f] = self.loader.submit(self.widen, f)
            return
        t -= RAGE_HOLD
        if g["leave"]:
            eye = len(g["leave"][0])
            for phase, sec, first, count in (("toeye", RAGE_TO_EYE, 0, eye), ("eye", RAGE_EYE, eye - 1, 1),
                                             ("out", RAGE_OUT, eye, len(g["leave"][1]))):
                if t < sec:
                    if self.rage_enter(phase) or count > 1:  # 目で止まる間は、1回だけ描く
                        self.draw_shot(g["shots"], first + min(count - 1, int(t / sec * count)))
                    return
                t -= sec
            t += RAGE_BACK  # 下の「奥へ引っ込む」は飛ばす
        if t < RAGE_BACK:
            self.rage_enter("back")
            self.draw_flying(1 - t / RAGE_BACK)  # 来た道を、さかさに戻る
            return
        t -= RAGE_BACK
        if t < RAGE_RISE:
            self.rage_enter("rise")
            face = self.frames.get("grumpy") or self.frames["idle"]
            self.draw_hidden(face[0], (1 - t / RAGE_RISE) ** 2)
            return
        self.end_rage()

    def draw_mark(self, t):
        """怒りマークを、ぽんと大きくしてから、いつもの大きさに落ち着かせる"""
        if self.rage["mark"]:
            pm, box = self.rage["mark"]
            u = min(1.0, t / 0.2)
            k = 1 - (1 - u) ** 2 * math.cos(u * 1.6 * math.pi)
            r = QRectF(0, 0, box.width() * k, box.height() * k)
            r.moveCenter(box.center())
            self.overlay.draw((pm, r, None))

    def draw_hidden(self, pm, k):
        """k=0 いつもの場所、1 隠れきった所。タスクバーの裏へ沈む。自由探索では、奥へ小さくなって消える"""
        g = self.rage
        cat = QRectF(g["cat"])
        if g["free"]:
            c = cat.center()
            cat.setSize(cat.size() * (1 - k))
            cat.moveCenter(c)
            self.overlay.draw((pm, cat, None))
        else:
            cat.translate(0, cat.height() * k)
            self.overlay.draw((pm, cat, QRectF(g["full"].x(), g["full"].y(), g["full"].width(),
                                               g["work"].bottom() + 1 - g["full"].y())))

    @staticmethod
    def load_flying(path):
        """画面いっぱいに映す絵を1枚読んで、(絵, 元の絵の中での場所, 元の大きさ) にする。透明な所は捨てて軽くする。
        別スレッドで動くので、ここでは QPixmap を使わない"""
        img = QImage(path)
        w, h, box = img.width(), img.height(), img.rect()
        clear = [i for i, c in enumerate(img.colorTable()) if c >> 24 == 0]
        if clear and img.format() == QImage.Format_Indexed8:
            data, line, blank = bytes(img.constBits()), img.bytesPerLine(), bytes([clear[0]])
            rows = [(y, data[y * line:y * line + w]) for y in range(h)]
            rows = [(y, d) for y, d in rows if d.count(blank) < w]
            if rows:
                left = min(w - len(d.lstrip(blank)) for _, d in rows)
                right = max(len(d.rstrip(blank)) for _, d in rows)
                box = QRect(left, rows[0][0], right - left, rows[-1][0] + 1 - rows[0][0])
        return img.copy(box), box, img.size()

    @staticmethod
    def widen(shot):
        """色番号の絵を、すぐ描ける形に広げる（これも別スレッド）"""
        img = shot.result()[0]
        return img.convertToFormat(QImage.Format_ARGB32_Premultiplied if img.hasAlphaChannel() else QImage.Format_RGB32)

    def draw_flying(self, u, dx=0.0, dy=0.0, press=None):
        """u=0 いちばん奥、1 いちばん手前（鼻のドアップ）の猫を、画面の真ん中に描く。
        press を渡すと、ぶつかって鼻がつぶれる絵にする（0 当たった瞬間、1 つぶれて落ち着いた所）"""
        g = self.rage
        n, m = len(g["jump"]), len(g["press"])
        i = max(0, min(n - 1, int(u * n)))
        if press is not None and m:
            i = n + min(m - 1, int(press * m))
        self.draw_shot(g["loaded"], i, dx, dy, u if n == 1 and i == 0 else None,
                       min(1.0, (u * n + 1) / (RAGE_FADE + 1)) if n > 1 else 1.0)

    def draw_shot(self, shots, i, dx=0.0, dy=0.0, stretch=None, opacity=1.0):
        """画面いっぱいの絵を1枚描く。shots = 読み込みの予約のならび。
        広げた絵は1枚9MBあるので、色番号のまま持っておき、これから使う数枚だけを先に広げる"""
        ready = self.rage["ready"]
        for old in [f for f in ready if f not in shots[i:i + 8]]:
            del ready[old]
        for f in shots[i:i + 8]:
            if f not in ready and (f.done() or f is shots[i]):
                ready[f] = self.loader.submit(self.widen, f)
        pm = ready[shots[i]].result()
        _, box, size = shots[i].result()
        full = self.rage["full"]
        # 揺れた時に端がのぞかないよう、画面より少し大きく描く
        edge = 4 * RAGE_SHAKE * self.overlay.devicePixelRatioF()
        k = max((full.width() + edge) / size.width(), (full.height() + edge) / size.height())
        if stretch is not None:  # 飛び出しの絵が1枚だけの時は、それを引き伸ばす
            k *= 0.02 * 350 ** stretch
        c = QRectF(full).center()
        self.overlay.draw((pm, QRectF(c.x() + (box.x() - size.width() / 2) * k + dx, c.y() + (box.y() - size.height() / 2) * k + dy,
                                      box.width() * k, box.height() * k), None), opacity=opacity)

    def end_rage(self):
        """不機嫌になって、元の猫に戻る"""
        self.rage_timer.stop()
        self.rage = None
        self.grumpy_until = time.perf_counter() + GRUMPY_TIME
        self.set_state("idle", 1)
        self.setWindowOpacity(1)
        self.overlay.hide()

    # ---------- 入力 ----------
    def mousePressEvent(self, e):
        if self.rage:
            return
        if e.button() == Qt.LeftButton:
            self.press_time = e.timestamp()
            self.press_pos = cursor_px()
        if self.mode == "free":
            if e.button() == Qt.RightButton:
                self.show_free_menu(e.globalPosition().toPoint())
            return
        if e.button() == Qt.LeftButton:
            self.drag_offset = self.press_pos - self.window_rect().topLeft()
            self.moved = False
            self.hop = 0  # つかんだらジャンプは中止
        elif e.button() == Qt.RightButton:
            self.show_menu(e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if self.rage:
            return
        if self.drag_offset is not None and e.buttons() & Qt.LeftButton:
            p = cursor_px()
            if (p - self.press_pos).manhattanLength() > 6 * self.scale():
                self.moved = True
                if self.state != "drag":
                    self.set_state("drag", 9999, self.side)
            q = p - self.drag_offset
            self.move_px(q.x(), q.y())

    def mouseReleaseEvent(self, e):
        if self.rage:
            return
        if e.button() == Qt.LeftButton:
            if self.count_click():
                self.drag_offset = None
                self.start_rage()
                return
            if self.mode == "free":
                return
            was_drag = self.moved
            self.drag_offset = None
            self.moved = False
            if was_drag:
                self.set_state("idle", 1, self.side)  # 落下は tick が処理（着地で正面に戻る）
            else:
                self.force_sleep = False
                self.set_state("happy", 1.0, self.side)
                if not self.grumpy():
                    self.hop = 18

    def mouseDoubleClickEvent(self, e):
        if self.rage:
            return
        if e.button() == Qt.LeftButton:
            self.press_time = e.timestamp()
            self.press_pos = cursor_px()
        if self.grumpy():
            return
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
        if self.rage:
            self.end_rage()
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
        if self.rage or self.grumpy():  # 不機嫌の間は、呼んでも行かない
            self.button_was_down = down
            return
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
        if self.grumpy():
            self.target = None
            if self.state != "grumpy":
                self.set_state("topidle", 0)
        self.set_passthrough(self.target is not None)
        if self.state == "grumpy":
            if self.grumpy():
                return
            self.look_at = self.tick_count + random.randint(80, 200)
            self.set_state("topidle", 0)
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
        if self.rage:
            return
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
