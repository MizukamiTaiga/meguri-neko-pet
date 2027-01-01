# 画像（スプライト）の仕様

`sprites/` の画像は、巡ねこの 3D モデルから Blender で描いたもの。
同じファイル名で差し替えれば、`pet.py` を変えずに絵を替えられる。

## 形式

- 透過 PNG。横幅は 640px（`angryjump_`・`angrynose_`・`angryeye_`・`angryout_`・`angrymark_` は別。高さは普通 480、`drag` は 600、`fall` と真上の絵は 640）
- **歩きは右向き**で描く（左向きは `〜L_` の絵）。ほかの状態は**正面**で描く（反転しない）
- 歩いている時につまむ・なでる等をした時の横向きは、`idleside_` `sleepside_` `happyside_` `dragside_`（右向き）
- 自由探索モードは真上の絵 `topidle_` `topwalk_` `toppunch_`（振りかぶり・当たり・戻り）
- 落下と着地は正面の `fall_` `land_`。`fall_` だけ縦長（640×640）。足元の線は下から52pxで他と同じ
- 左向きの絵は、左から描いた `walkL_` `idlesideL_` `sleepsideL_` `happysideL_` `dragsideL_`（無ければ右向きを反転するが、ピアスが左耳に移る）
- しぐさは `act名前_`（正面 640×480）と `topact名前_`（真上 640×640、**右が進む向き**。アプリが回転させる）。15fps。最初と最後は立ち姿にする。同じ形で足せば自動で増える
- 足の接地位置はキャンバスの下から **52px**（640px 幅の時）

## 状態とファイル名

連番は 0 から（しぐさは 00 から）。フレーム数を増やすと自動で読まれる。

| 状態 | ファイル | 内容 |
|---|---|---|
| idle | idle_0.png … | 立ち＋呼吸・まばたき |
| walk | walk_0.png … | 歩き 1周（16コマ） |
| sit | sit_0.png … | お座り |
| sleep | sleep_0.png … | 座って眠る |
| happy | happy_0.png … | なでられた時 |
| drag | drag_0.png | つままれた姿（脚がぶら下がる） |
| fall | fall_0.png … | 落下（お尻が上、前足が下） |
| land | land_0.png … | 着地 |
| angry | angry_0.png 〜 angry_17.png | 怒りの溜め。立ち姿から身を低くしてにらむまでを1秒60枚で1回流し、最後の1枚で止まる |
| angrymark | angrymark_0.png | 頭の上に出す怒りマーク（仮の絵。正方形、余白なし） |
| angryjump | angryjump_0.png 〜 angryjump_40.png | 画面の奥から飛び出してくる姿。溝を跳びこえる動きを正面から見た41枚（最初の17枚は地面を蹴る所で、大きさは変わらない。足が離れてから近づく）で、番号順に `pet.py` の `RAGE_JUMP` 秒で流す。1920×1200。最後は鼻のドアップ。枚数は変えてよい |
| angrynose | angrynose_0.png 〜 angrynose_23.png | `angryjump_` の続き。ぶつかって鼻がつぶれ、当たった所の色が濃くなる姿。`RAGE_SHAKE_TIME` 秒で流し、最後の1枚（2秒止めて見せるので 3840×2400）で止まる。無くても動く |
| angryeye | angryeye_0.png 〜 angryeye_75.png | 鼻が画面から離れ、首をかしげて右目でのぞき込み、ぐっとにらんで目が光る姿。1秒80枚。`RAGE_TO_EYE` 秒で流し、最後の1枚（3840×2400）で `RAGE_EYE` 秒止まる |
| angryout | angryout_0.png 〜 angryout_35.png | 右目から、下へすべって画面の外へ出る姿。`RAGE_OUT` 秒で流す。`angryeye_` とそろっていない時は、使わずに、飛び出しを逆に流して消える |
| grumpy | grumpy_0.png 〜 grumpy_79.png | 不機嫌（目を細めた立ち姿。呼吸としっぽ。1秒20枚、4秒でひと回り） |

## 歩きの絵を替える時

窓の進む量は、`pet.py` の `WALK_CYCLE` で決めている（地面に着いた足が 1周で後ろへ動く距離）。
歩きの形（歩幅・足が地面に着いている割合）を変えたら、ここも合わせる。合わないと足が滑って見える。
