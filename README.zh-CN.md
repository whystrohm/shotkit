<p align="center"><a href="https://whystrohm.com/shotkit"><picture><source media="(max-width: 700px)" srcset="docs/images/demo-phone.webp"><img src="docs/images/demo.webp" alt="Shotkit：先规划整支视频，再生成画面。一个品牌，18 个镜头，一块看板；Canvas 看板后面循环播放这次运行生成的片段。" width="100%"></picture></a></p>

<h3 align="center">逐个镜头规划和审阅你的影片。</h3>

<p align="center">从脚本或已有素材开始，制作分镜、审阅画面并生成粗剪。<br>
使用 Claude Code 插件，或在 Mac 上试用 Canvas。</p>

<p align="center"><a href="README.md">English</a> · <strong>简体中文</strong></p>

<p align="center"><a href="https://whystrohm.com/shotkit"><strong>完整介绍</strong></a> · <a href="#试用-canvas">下载 Canvas</a> · <a href="https://whystrohm.com/apply">和 WhyStrohm 策划拍摄</a></p>

<p align="center"><strong>插件 3.11 新功能</strong> · 确认要交付的每个画面和片段，Shotkit 只打包确认过的文件。<br>
<a href="docs/export.md#send-only-what-was-approved">交付说明（英文）</a> · <a href="docs/long-form.md">长片指南（英文）</a></p>

## 两种用法

| | **插件** · 在 Claude Code 中 | **Canvas** · Mac 应用 |
|---|---|---|
| **适合** | 把一句简报和你的照片变成可以分享的清晰计划 | 在一个地方规划、检查并剪辑视频 |
| **你会得到** | 分镜页面、可打印成 PDF 的客户页面、PowerPoint、静帧和粗剪 | 插件的全部计划，加上聊天、先确认的报价、在看板上播放的片段，以及每种尺寸的剪辑 |
| **开始** | `/plugin install shotkit --marketplace whystrohm/shotkit` · [步骤](#安装) | 从 [Releases](https://github.com/whystrohm/shotkit/releases) 下载，运行 `./start.sh --open` · [步骤](#试用-canvas) |

<picture><source media="(max-width: 700px)" srcset="docs/images/how-it-works-phone.webp"><img src="docs/images/how-it-works.png" alt="流程：添加品牌、规划看板、确认报价、检查每一帧、剪出每种尺寸。"></picture>

<picture><source media="(max-width: 700px)" srcset="docs/images/canvas-tour-phone.webp"><img src="docs/images/canvas-tour.webp" alt="在 Canvas 中录制的八个步骤：打开 Canvas 并选择从哪里开始；从网站添加品牌；用一句话要一支视频；计划出现在看板上；先看报价并确认；审查检查每一帧；移动镜头并添加备注；剪出每种尺寸。"></picture>

<p align="center"><a href="https://whystrohm.com/shotkit#run"><picture><source media="(max-width: 700px)" srcset="docs/images/the-path-run-phone.webp"><img src="docs/images/the-path-run.webp" alt="The Path，一次真实的 Shotkit 运行：SHOTKIT，347 张静帧，一段预告片，一个镜头的 16 条，然后检查把同一个镜头退回四次，直到人群里是十一个不同的人。" width="100%"></picture></a></p>

**The Path：一次真实运行，从简报到剪辑。** 这部影片记录了我们为 FLUX: In Production（由 Black Forest Labs 和 Encode Club 举办）制作参赛作品的过程：一支 65.5 秒的预告片，在 Shotkit 中规划和检查。347 张静帧，177 段片段，106 次修改，40 版剪辑。每张静帧和每段片段都由 FLUX 生成。计划、锁定图片和每一次检查都在同一块看板上，只重做没通过的镜头。[观看影片（1:46，有声）](https://whystrohm.com/shotkit#run) · [打开看板](https://whystrohm.com/shotkit/examples/stortebeker/board.html) · [完整流程（英文）](https://whystrohm.com/blog/shotkit-full-run-flux-trailer)

六个 Claude 技能加一组小工具，由 [WhyStrohm](https://whystrohm.com) 开发。
Apache 2.0 开源，免费。仓库里不带任何密钥。

## 为什么需要它

生成一个片段已经很容易，难的是交付五十个看起来属于同一个品牌的视频。一支视频里的每个镜头都必须互相对得上：
同一个人、同一个场景、同一种光线、同一个品牌，文字还要放得进画面。
一个一个地写提示词，第五个镜头就和第二个对不上，品牌色会跑偏，
而且直到剪辑时才有人认真看每一帧。

Shotkit 负责规划、检查和剪辑：

- **规划每个镜头**：时长、景别、运动和画面文字，按叙事框架排好。
- **锁定不能变的东西**：整支视频共用的人物、场景、光线和调色，以及品牌的颜色和字体。
- **为每个镜头写提示词**：支持十个图像和视频生成模型，各用各的格式。
- **规划长片**：预告片、短片或带对白的一场戏按场来规划，每场一个地点、一个时间、一种光线。每个反复出现的人物、地点和道具都有一个锁定：一句固定的描述和一张确认过的图片。检查时把每一帧和它的锁定图片、本场的主镜头对照，并记录对照了什么。这是第一部分，[已完成和未完成的内容见文档（英文）](docs/long-form.md)。
- **检查每一帧**：对照镜头和品牌，指出要改什么，只重做那一个镜头。
- **记住你的喜好**：对片段、字幕或渲染点喜欢或不喜欢并写明原因，Canvas 会把它存成这个品牌的偏好，你可以查看和修改，下次聊天会照着做。不会用你的文件训练模型。
- **优先用你自己的素材**：指向一个照片和视频的文件夹，它为每个镜头挑一个文件并说明原因，标出效果弱的素材，列出还缺什么，只把缺的部分留给生成模型。
- **设置你的字体**：六种带动效的设计风格，用你的品牌颜色和字体；也可以从你发过的一条帖子里匹配字体。加入你的音乐，短视频剪辑会卡在节拍上。
- **马上看到分镜**：第一次运行就按计划为每个镜头画出草图，包括景别、角度、运镜和你的文字，用你的品牌颜色。你的照片或生成的画面到了以后会替换草图。
- **能直接用的演示文稿**：封面、场景拆解、每个镜头一页（画面、屏幕文字、旁白和备注），以及一份脚本表。可以在 PowerPoint、Keynote 或 Google Slides 里编辑。
- **全部放在一块看板上**：在浏览器里打开，每段内容都能一键复制给任何模型。
- **交给剪辑师**：把剪辑导出为 Premiere 或 Resolve 可用的剪辑决策表（CMX 3600），画面文字导出为带时间的字幕，再加一份给拍摄团队的镜头表。见[导出](docs/export.md)。
- **只交付确认过的内容**：确认要用的每个画面和片段，演示文稿和剪辑文件只用这些生成。收到文件夹的人可以核对内容有没有改动。见[导出](docs/export.md#send-only-what-was-approved)。
- **为智能体而建**：Claude Code 规划镜头，独立的审查者检查每一帧。Codex 可以读取 Canvas 看板并做可撤销的修改。每一笔花费都等你确认。

Shotkit 插件负责规划镜头、检查画面并生成粗剪。Canvas 支持在本机审阅、调整镜头与准备交接文件。

## 试用 Canvas

可以先看[一次真实的 Canvas 运行](https://whystrohm.com/blog/shotkit-canvas-one-real-run)和[它的看板](https://whystrohm.com/shotkit/examples/whystrohm-how-we-work/board.html)。

目前 Mac 下载版为 Canvas 3.8.1，Claude Code 插件为 3.11.1。
从 [最新版本页](https://github.com/whystrohm/shotkit/releases/latest) 的 **Assets** 下载
`shotkit-canvas-v3.8.1.zip` 和对应的校验文件。

把这两个文件放在单独的文件夹，在该目录校验、解压并启动。macOS 需要 Python 3.10 或更高版本。

```sh
shasum -a 256 -c shotkit-canvas-*.zip.sha256 &&
unzip shotkit-canvas-*.zip &&
cd shotkit-canvas &&
./start.sh --isolated --open --port 0
```

在主页打开 **WhyStrohm · How it works**，可以播放影片、比较横版与信息流版，
也可以在画面上添加批注。**The flight of Apollo 11** 展示长片的章节导航。

如需连接 Claude，运行 `./start.sh --open`，进入 **Settings and keys → Claude**，
粘贴 API 密钥并选择 **Save and check**。密钥保存在 macOS 钥匙串中。
[Claude Console](https://platform.claude.com/settings/keys)

连接后，在 Home 选择 **Add a brand** 并输入网站，Canvas 会保存该网站显示的颜色、字体和文案规则。
然后在聊天中用一句话描述影片，Claude 会规划镜头并打开分镜。规划不会生成任何素材。

### 在 Canvas 中生成画面和片段

生成还需要已登录的 Claude Code、这个仓库的克隆，以及在 **Settings and keys** 中保存的
[fal.ai](https://fal.ai) 密钥。用下面的方式启动 Canvas，并在这个模式下规划影片：

```sh
SHOTKIT_HOME=/path/to/shotkit SHOTKIT_CANVAS_DATA="$HOME/.shotkit/canvas" python3 serve.py --open
```

Claude Code 负责写提示词、运行评审和写修改，Shotkit 的工具负责报价并生成画面和片段。
每个报价都要等你确认。只用下载包里的 `start.sh` 时，评审和修改不会运行。

### 长录像

从带时间码的字幕（SRT 文件）开始一个分镜，并添加 MP4 录像。Canvas 会按时间码把它分成章节和镜头，
逐段播放，并直接从录像中剪出任意一章。也可以从脚本开始，每行一个镜头。

Codex 可以通过 MCP 连接本机工作区。 [Codex 设置](README.md#use-canvas-from-codex)

## 安装

在 Claude Code 里：

```
/plugin install shotkit --marketplace whystrohm/shotkit
```

然后输入需求：

```
/shotkit:shotkit 为我们的新应用做一支 30 秒的发布视频，9:16
```

需要 Claude Code 2.1.275 或更高版本。旧版本请先运行
`/plugin marketplace add whystrohm/shotkit`，再运行 `/plugin install shotkit@shotkit`。

也可以用安装脚本，这样可以用更短的 `/shotkit` 命令：

```bash
git clone https://github.com/whystrohm/shotkit.git
cd shotkit && ./install.sh
```

### 在 Canvas 中打开项目

安装支持工作区 API 1 的 Shotkit Canvas 后，可通过 CLI 打开项目。
从仓库运行时使用 `tools/sk`。运行 `./install.sh` 后，使用以下路径。

```bash
~/.claude/shotkit-tools/sk workspace "/path/to/project" \
  --runtime "/path/to/shotkit-canvas" --open
```

项目目录和它的 `output/` 目录指向同一次工作记录。设置
`SHOTKIT_CANVAS_HOME` 后可省略 `--runtime`。`--rules-only`
可在无需连接 AI 的情况下审阅。`--port 0` 会选择可用的本地端口。
`--isolated` 跳过对其他项目和已保存密钥的查找。
插件自带的便携看板仍可通过 `sk board output/ --open` 打开。

Python 3.10 或更高版本可打开主页、分镜和已经完成的示例影片。
如需预览可编辑剪辑，请在 Canvas 目录运行
`npm ci` 和 `npm run build`，然后重启 Canvas。剪辑由 [Remotion](https://www.remotion.dev) 渲染；
如果为公司渲染，请查看 [Remotion 的许可](https://www.remotion.dev/license)。

## 从你已有的素材开始

```
/shotkit:shotkit 用 ~/Desktop/shoot 里的照片和视频做一支 30 秒的视频，9:16
```

Claude 会查看每一张照片和每一段视频，把它们放到合适的镜头上，并标出缺少的部分。
生成模型只负责补缺；两个接不上的镜头之间，可以生成一段过渡片段。
你的原始文件不会被移动或修改。详见 [docs/own-media.md](docs/own-media.md)（英文）。

## 生成画面和视频片段

用你自己的 fal.ai 密钥，`sk generate` 可以生成静帧和视频片段并归档。
密钥只放在你的环境变量或被 git 忽略的 `.env` 文件里。
不加 `--yes` 不会发送任何请求。详见 [docs/generate-with-fal.md](docs/generate-with-fal.md)（英文）。

## 看板

一次运行对应一个页面：输出文件夹里的单个 HTML 文件，可以离线打开，不上传任何内容。

- **一眼看到所有镜头**：缩略图总览和时间线，镜头、屏幕文字、旁白各占一条轨道。
- **提示词带复制按钮**：每个生成模型一个标签页，按 `C` 复制当前这条。
- **每一帧的评审结论**：哪里可以、哪里不行、怎么改。之前几轮的结果也都留着。
- **实时模式**：`sk board output/ --serve` 会随文件变化自动刷新。把画面拖到镜头上即可保存；
  拖动镜头上的文字可以调整位置，文字不会超出安全区。
- **安全区**：一个开关，显示竖屏视频里会被应用界面挡住的区域。
- **给客户看的页面**：`preview.html` 是同一份计划的简洁版本，看板上的 **PDF** 按钮可直接打印。
- **导出**：`sk export output/` 生成带文字的轮播图片、一份 PowerPoint 和一个粗剪视频。见 [`docs/export.md`](docs/export.md)。

## 六个技能

| 技能 | 作用 |
|---|---|
| `shotkit` | 入口。一句需求，从计划做到看板 |
| `storyboard-architect` | 规划每个镜头，写出 `shots.json` |
| `visual-prompt-forge` | 为每个镜头、每个生成模型写提示词 |
| `visual-asset-critic` | 对照镜头和品牌检查每一帧 |
| `storyboard-html-preview` | 生成看板和客户预览页 |
| `brand-lock-extractor` | 从网站、PDF 或截图读出品牌的颜色、字体和语气 |

## 数据去哪了

便携看板和检查在电脑本地运行。Canvas 的服务仅监听本机。
使用 Claude Code 规划和评审时，Claude 会收到读取的需求、品牌资料和素材。
连接 Claude Console 后，Canvas 聊天会发送请求和相关项目内容。
使用 fal.ai 生成素材需要使用自己的密钥，报价查询和你确认的生成任务会发到 fal.ai。
**Add a brand** 会读取你输入的网站页面。看板联网打开时会加载 Google Fonts。
只有你选择发送的内容才会发到 GoHighLevel。 [安全与数据](SECURITY.md)

## 人工确认

评审结论是模型给出的。有人确认之后，把这件事也记下来：

```bash
~/.claude/shotkit-tools/sk approve output/ --by "姓名"                 # 确认计划
~/.claude/shotkit-tools/sk approve output/ --by "姓名" --what frames   # 确认已通过的画面
~/.claude/shotkit-tools/sk approve output/ --by "姓名" --what delivery # 确认要交付的每个画面和片段
~/.claude/shotkit-tools/sk deliver output/                            # 只用已确认的文件生成交付文件夹
```

每次确认都是 `output/approvals/` 里的一个新文件，用哈希记录确认的是哪一版。
之后内容有变，看板和 `sk validate` 会提示这次确认已失效。名字是手动输入的，
所以这是一条记录，不是签名。

## 输出

便携看板可以导出镜头表、幻灯片和粗剪。Canvas 可以移动镜头、修剪片段、修改台词，
以 16:9、9:16、4:5 和 1:1 输出剪辑，并将带时间信息的镜头表和字幕交给剪辑师。 [导出](docs/export.md)

## 文档

完整文档为英文：[README](README.md) · [快速上手](https://whystrohm.com/shotkit/docs/quickstart) · [更新日志](CHANGELOG.md)

## 交给我们

WhyStrohm 用 Shotkit 策划公司影片和宣传项目。我们可以和你一起规划镜头，负责拍摄，并剪辑正片与短版。
[观看我们的影片](https://whystrohm.com/films) · [和我们聊聊拍摄](https://whystrohm.com/apply)

## 反馈

给我们看看你做了什么，告诉我们哪里出了问题，或者你接下来想要什么。
[发起讨论](https://github.com/whystrohm/shotkit/discussions)、
[提交 issue](https://github.com/whystrohm/shotkit/issues)，或写信到
[hello@whystrohm.com](mailto:hello@whystrohm.com)。接下来做什么，由你们的反馈决定。

## 许可

Apache 2.0。见 [LICENSE](LICENSE)。

## 开发者

Shotkit 由 WhyStrohm 的 Yuri Strohm 创建和维护。OpenAI Codex 和 Anthropic
Claude 协助实现与审查。
