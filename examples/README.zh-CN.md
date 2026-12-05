# 示例：整理一个假期照片文件夹

[English](README.md) | **简体中文**

这是一次真实的终端会话，用当前代码实际跑出来的。照片是合成的
——用测试套件的构造器（`tests/synth.py`）逐字节拼出来的——但
它们的 EXIF 日期、文件名和那张 PNG 的修改时间，都按真实相机
导出的样子设置好了：同一秒拍的两张、一张更早的截图，还有一个
不该被改名的文本文件。

先把文件做出来（在仓库根目录运行，这样 `tests` 能找到）：

```sh
mkdir -p holiday
python3 - <<'EOF'
import os, sys
sys.path.insert(0, 'tests')
from synth import build_jpeg, build_png
from datetime import datetime

open('holiday/IMG_4021.jpg', 'wb').write(build_jpeg("2026:08:14 15:30:22"))
open('holiday/IMG_4022.jpg', 'wb').write(build_jpeg("2026:08:14 15:30:22"))
open('holiday/DSC_0093.jpg', 'wb').write(build_jpeg("2026:08:14 09:15:00"))
open('holiday/screenshot.png', 'wb').write(build_png())
ts = datetime(2025, 1, 3, 9, 0, 0).timestamp()
os.utime('holiday/screenshot.png', (ts, ts))
open('holiday/notes.txt', 'w').write('hotel wifi password is on the fridge\n')
EOF
```

## 1. 先看计划（只预览）

```console
$ photo-rename holiday
Scope: holiday - 4 photo(s) found. Only image files (.jpg, .jpeg, .png, .webp) are ever renamed.
Plan (dry run - nothing will be changed):
  holiday/screenshot.png -> holiday/2025-01-03_090000.png (mtime)
  holiday/DSC_0093.jpg -> holiday/2026-08-14_091500.jpg (EXIF)
  holiday/IMG_4021.jpg -> holiday/2026-08-14_153022.jpg (EXIF)
  holiday/IMG_4022.jpg -> holiday/2026-08-14_153022_2.jpg (EXIF)
  holiday/notes.txt - skipped (unsupported file type)
Summary: 4 to rename, 0 already named correctly, 0 collision(s), 1 skipped.
Note: 1 file(s) got their date from the file modification time (no usable EXIF date).
Re-run with --apply to rename for real.
```

该知道的都在这份输出里了：文件夹按时间顺序扫描；15:30:22 拍的
两张，一张用普通名字，一张加 `_2` 后缀；PNG 老老实实标着
`(mtime)`；`notes.txt` 被明确列为跳过，而不是默默忽略。此时
磁盘上还没有任何变化。

## 2. 执行

```console
$ photo-rename holiday --apply
Scope: holiday - 4 photo(s) found. Only image files (.jpg, .jpeg, .png, .webp) are ever renamed.
Plan (applying):
  holiday/screenshot.png -> holiday/2025-01-03_090000.png (mtime)
  holiday/DSC_0093.jpg -> holiday/2026-08-14_091500.jpg (EXIF)
  holiday/IMG_4021.jpg -> holiday/2026-08-14_153022.jpg (EXIF)
  holiday/IMG_4022.jpg -> holiday/2026-08-14_153022_2.jpg (EXIF)
  holiday/notes.txt - skipped (unsupported file type)
Summary: 4 to rename, 0 already named correctly, 0 collision(s), 1 skipped.
Note: 1 file(s) got their date from the file modification time (no usable EXIF date).
Done: 4 renamed, 0 failed.
Undo map: holiday/photo-rename-map.csv (undo with: photo-rename --undo holiday/photo-rename-map.csv)

$ ls holiday
2025-01-03_090000.png
2026-08-14_091500.jpg
2026-08-14_153022.jpg
2026-08-14_153022_2.jpg
notes.txt
photo-rename-map.csv
```

现在文件夹能按拍摄时间排好了。映射表就是个普通 CSV，值得看
一眼，因为它就是撤销按钮：

```console
$ cat holiday/photo-rename-map.csv
old,new
screenshot.png,2025-01-03_090000.png
DSC_0093.jpg,2026-08-14_091500.jpg
IMG_4021.jpg,2026-08-14_153022.jpg
IMG_4022.jpg,2026-08-14_153022_2.jpg
```

## 3. 撤销

```console
$ photo-rename --undo holiday/photo-rename-map.csv
  2025-01-03_090000.png -> screenshot.png
  2026-08-14_091500.jpg -> DSC_0093.jpg
  2026-08-14_153022.jpg -> IMG_4021.jpg
  2026-08-14_153022_2.jpg -> IMG_4022.jpg
Summary: 4 restored, 0 problem(s).

$ ls holiday
DSC_0093.jpg
IMG_4021.jpg
IMG_4022.jpg
notes.txt
photo-rename-map.csv
screenshot.png
```

所有原名都回来了。映射表会留下来——删掉它、留作记录、或者
再用一次都行；对同一份映射表跑两次 `--undo`，第二次只会报告
那些改名后的文件已经不在了。
