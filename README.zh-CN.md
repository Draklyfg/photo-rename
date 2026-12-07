# photo-rename

[English](README.md) | **简体中文**

[![CI](https://github.com/Draklyfg/photo-rename/actions/workflows/ci.yml/badge.svg)](https://github.com/Draklyfg/photo-rename/actions/workflows/ci.yml)

**把一文件夹乱糟糟的相机照片，按拍摄的日期和时间重新命名。**

## 这是干什么的

从手机或相机里拷出来的照片，文件夹往往是这个样子：

```
IMG_4021.jpg   DSC_0093.jpg   IMG_4022.jpg   PXL_2024....jpg
```

文件名什么都说明不了，也没法按拍摄顺序排好。但每张照片其实都
记着自己是什么时候拍的——这个信息就藏在文件里的 **EXIF 元数据**
中。`photo-rename` 把它读出来，给每个文件换上以那一刻命名的名字：

```
2026-08-14_091500.jpg   2026-08-14_153022.jpg   2026-08-14_153022_2.jpg
```

这样文件夹在任何文件管理器里都能按时间顺序排好，文件名也真正
有意义了。它和
[photo-scrub](https://github.com/Draklyfg/photo-scrub) 是一对：
那个是把照片里的隐藏数据去掉，这个是把其中有用的部分用起来。

从一开始就定死的两件事：

- **先给计划，确认了再动手。** 直接对一个文件夹运行
  `photo-rename` 不会改变任何东西——它只会打印每个文件将改成
  什么名字。加上 `--apply` 才会真正改名。
- **每次改名都能撤销。** `--apply` 运行时会在照片旁边留下一个
  `photo-rename-map.csv`，运行
  `photo-rename --undo photo-rename-map.csv`
  就能把所有名字改回去。同一文件夹里后来的运行永远不会覆盖
  这份映射表——会另写 `photo-rename-map-2.csv`、再往后是
  `-3`，以此类推——所以每一次运行都保持可撤销，每次运行的
  输出也会打印它实际写的那份映射表的文件名。

## 安装

需要 Python 3.11 或更新版本。在本目录下：

```sh
python3 -m venv .venv
.venv/bin/pip install .
```

装好后就有 `photo-rename` 命令可用（在 `.venv` 目录里；如果装进
你平常的 Python 环境，则在 PATH 的任何地方都能用）。

## 用法

先看计划——这一步不改任何文件：

```sh
photo-rename ~/Pictures/holiday
```

觉得没问题，真正执行：

```sh
photo-rename ~/Pictures/holiday --apply
```

事后反悔了：

```sh
photo-rename --undo ~/Pictures/holiday/photo-rename-map.csv
```

连子文件夹一起处理：

```sh
photo-rename ~/Pictures --recursive --apply
```

## 名字是怎么生成的

- 默认名字是 `YYYY-MM-DD_HHMMSS`，取自照片 EXIF 里的
  *DateTimeOriginal*（拍摄时间），没有的话退回 EXIF 的
  *DateTime*。原来的扩展名保留，统一成小写。
- 同一秒拍的多张照片会加序号后缀：`..._153022.jpg`、
  `..._153022_2.jpg`、`..._153022_3.jpg`，按拍摄先后排列。扩展名
  不同的文件不争同一个名字，不会互相占用后缀。
- 如果一个文件已经正好是将要生成的名字，它会被原样保留，所以
  连着运行两次也只是无害地空转一遍，会明确报告「0 个待改名」。
- **PNG 和 WebP** 文件、以及读不到 EXIF 日期的 JPEG，会改用文件
  的修改时间来命名。计划里会把这类文件标成 `(mtime)`（区别于
  `(EXIF)`）并附一条说明，不会假装日期来自别的地方。加
  `--by-mtime` 可以强制所有文件都用修改时间。
- 不是图片的文件（`.txt`、`.mp3` 等）会被列为 *skipped*
  （跳过），永远不会动。只有 `.jpg`、`.jpeg`、`.png`、`.webp`
  会被改名。

## 选项

| 选项 | 作用 |
| --- | --- |
| `--apply` | 真正执行改名。不加这个选项时只打印计划。 |
| `-r`, `--recursive` | 包含子文件夹。 |
| `--pattern PATTERN` | 新名字的 strftime 风格模板，例如 `--pattern "%Y%m%d-%H%M%S"`。默认：`%Y-%m-%d_%H%M%S`。 |
| `--prefix TEXT` | 在每个新名字前面加上 TEXT，例如 `--prefix "beach-"`。 |
| `--by-mtime` | 所有文件都用修改时间，忽略 EXIF。 |
| `--undo MAPFILE` | 用某次 `--apply` 留下的撤销映射表（`photo-rename-map.csv`，或同一文件夹里后来运行留下的带编号的 `photo-rename-map-N.csv`）撤销那次改名。 |

## 安全设计，说人话版

给一辈子的照片批量改名，不是能随便来的事。规矩如下：

- **默认只预览。** 不加 `--apply` 就不会有任何改动；而且计划的
  第一行是 *Scope*（范围），写明看了哪些文件夹、只有图片文件
  会被改名。指错文件夹时，一眼就能看出来，而且不加 `--apply`
  本来就不会出事。
- **永远不覆盖已有文件。** 如果一张照片要改成的名字已经被占用，
  它会被报告为 *collision*（冲突）并跳过。每次改名前还会再检查
  一次，最后一刻出现的文件也同样安全。同名的符号链接也算被占
  用，哪怕它指向的文件已经不存在。
- **动手之前先查名字在 Windows 上合不合法。** 如果你的
  `--pattern` 或 `--prefix` 会生成包含 Windows 禁用字符
  （`< > : " / \ | ? *`）的名字、以空格或点结尾的名字、或者
  `CON` 这类保留名，整个运行会在计划阶段停下来并给出解释——
  在这里起的名字，要能原样拷到 Windows 电脑和存储卡上。
- **中断了也能恢复。** 撤销映射表是每改完一个名字就更新一次，
  不是最后统一写。`--apply` 跑到一半按 Ctrl-C、或者机器断电，
  映射表里已经记好了所有真正改完的名字，`--undo` 能精确地把
  这些改回去。
- **旧的撤销映射表永远不会被覆盖。** 每次 `--apply` 都写自己
  的映射表。如果文件夹里已经有 `photo-rename-map.csv`，新这
  次的映射表会带上编号——`photo-rename-map-2.csv`、`-3`……，
  递归运行时每个文件夹分别编号，运行输出会打印它实际写的那
  份文件的确切路径。任何一次旧运行都不会丢掉退路。
- **映射表坏了或被人改过，也不会造成破坏。** `--undo` 会先把
  整个映射表读完、校验完，再动任何一个文件。表头不对、名字
  缺失或重复、某一行想指向文件夹外面——撤销会直接拒绝并说明
  原因。
- **一个坏文件不会拖垮整批。** 某张照片中途消失、读不了、或
  改名失败，都会被单独报告，其余的照常处理。

## 出错了怎么办

每个失败都会打印发生了什么、接下来该做什么。常见的有：

- `Cannot make a rename plan: ... contains characters that are not
  allowed in file names on Windows`——你的 `--pattern` 或
  `--prefix` 生成了不合法的名字。什么都还没改，调整模板后
  重新运行即可。
- 计划里的 `!! collision`——目标名字被占用了。那张照片会保留
  旧名字；想让它改成日期名的话，把占名的文件改名或移走。
- `Cannot undo: ...`——映射表已经不是 `--apply` 当时留下的
  状态。什么都还没改。消息会说明问题在哪；你可以手工修这个
  映射表（它就是普通的 CSV：原名、新名），或者手动把文件
  改回去。
- `Warning: these renames could not be written to the undo map`
  ——记录运行结果时磁盘满了。列出的文件*已经*改名成功；
  消息里列了它们的新旧名字，需要时可以手动改回去。

## 局限

- EXIF 日期只从 JPEG 读取。PNG 和 WebP 照片用修改时间命名
  （它们对应的元数据在现实中远没有统一标准）；计划里永远会
  标明每个日期的来源。
- EXIF 时间戳不带时区，名字用的是相机记录的本地时间——这正是
  给假期照片排序时想要的；但如果要和 UTC 日志对照，心里要
  有数。
- HEIC/HEIF 照片（很多手机的默认格式）暂时不会被改名，会被
  报告为跳过。先转成 JPEG 就可以处理。
- 改名是在原文件夹内就地进行的。这是起名工具，不是照片
  整理工具——它不会帮你按日期分文件夹。

## 开发

```sh
python3 -m venv .venv
.venv/bin/pip install -e . pytest
.venv/bin/python -m pytest -q
```

EXIF 读取器是手写的（遍历 JPEG 段 + 一个小 TIFF 解析器），
整个工具只用标准库，运行时零依赖。测试用的 JPEG 都在
`tests/synth.py` 里逐字节拼出来，全程不使用真实照片。

## 许可证

MIT，见 [LICENSE](LICENSE)。
