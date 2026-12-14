<p align="center"><b>本移植是 Vibe Coding 项目，由 Codex 6.3 编程。</b><br>
简体中文 · <a href="README.md">English</a></p>

<p align="center">
  <img src="assets/app-icon/hicolor/256x256/apps/ai.storyteller.wordcraft.png" width="100" height="100" alt="WordCraft 应用图标">
</p>

<h1 align="center">WordCraft Android 版</h1>

<p align="center">
  面向 Android 平板的 WordCraft 社区移植，重点改善中文排版、字体管理、触摸与鼠标编辑体验。
</p>

<p align="center">
  <a href="https://github.com/dxdxma/wordcraft-android-CNfix/releases/latest">下载 APK</a> ·
  <a href="#字体管理">字体管理</a> ·
  <a href="https://github.com/dxdxma/wordcraft-android-CNfix/tree/android-integrated/android">Android 补丁</a> ·
  <a href="https://github.com/storytold/wordcraft">上游 WordCraft</a>
</p>

[WordCraft](https://github.com/storytold/wordcraft) 是 ArtCraft 团队用 Rust 开发的开源文字处理器，支持读写 DOCX、样式、表格、批注、修订和引用。本项目在原有编辑器上适配 Android，保留功能区和桌面式文档操作，方便在平板上使用触屏、键盘和鼠标。

这是社区测试版，与上游独立发布。下文介绍 Android 分支的实现，下载时请以对应构建的提交内容为准。涉及输入法、系统字体和多窗口的表现可能因设备而异。

## 下载与安装

在[最新发布页](https://github.com/dxdxma/wordcraft-android-CNfix/releases/latest) 的 **Assets** 中直接下载 ARM64 APK。如需开发版，请按以下步骤操作。

1. 打开 [WordCraft Android 构建列表](https://github.com/dxdxma/wordcraft-android-CNfix/actions/workflows/android-smoke-build.yml?query=branch%3Aandroid-integrated)，选择最近一次带绿色对勾的构建。
2. 登录 GitHub，在页面底部的 **Artifacts** 下载 `WordCraft-Android-编号`，解压后安装 `WordCraft-Android-编号-arm64-v8a.apk`。请跳过供签名任务使用的 `signing-input`。
3. 首次安装时按系统提示允许安装。升级前请保存文档。当前构建使用固定测试签名，同包名、同签名的较新版本可覆盖安装。

| 项目 | 当前配置 |
| --- | --- |
| 系统与架构 | Android 9（API 28）及以上，ARM64，需支持 OpenGL ES 3.0 |
| 包名 | `ai.storyteller.wordcraft.android` |
| 版本 | `build-编号`，对应 GitHub Actions 构建编号 |
| Actions 下载有效期 | 签名 APK 产物保留 14 天 |

旧测试包如果签名不同，系统可能拒绝覆盖安装。**卸载前请备份文档、导入字体的原文件和需要保留的数据**，卸载会清除应用私有文件。

## Android 优化一览

### 中文显示与输入

| 优化要点 | 详细说明 |
| --- | --- |
| **多语言界面** | 新版 Android 包内置英文及上游提供的所有 WordCraft 翻译，包括简体和繁体中文。构建时逐一核验 APK 中的语言文件。部分语言尚未翻译完整。 |
| **中文显示优先适配系统字体** | 界面、顶部文件名框和文档可使用设备的中文字体，改善中文显示为方框和部分汉字缺失的问题。设备提供合适的粗体字形时，中文也可以使用相应字重。 |
| **改善中文输入与键盘收起体验** | 调整输入法连接和组词提交，支持单个汉字上屏、连续中文输入和粘贴。点按编辑区后根据焦点唤起键盘，取消会在用户主动收起后再次拉起键盘的定时检查。 |

### 触摸、鼠标与编辑

| 优化要点 | 详细说明 |
| --- | --- |
| **长按拖选，松手保留选区** | 手指滑动浏览文档，长按后拖动选择文字。拖选松手保留选区，原地长按仍可打开上下文菜单。 |
| **鼠标操作更接近桌面习惯** | 鼠标按键、移动和滚轮使用独立事件。按住左键拖动可选字，右键可打开菜单。调整选区浮动工具栏与右键菜单的显示层次，减少重复工具栏和阴影覆盖。 |
| **手指滚动默认跟手，速度可调** | 在 **选项 → 高级 → 滚动** 中调整触控板滚动速度。Android 文档的手指滚动也使用该设置。未设置时默认超慢（1×），另有慢（2×）、正常（4×）和快（8×）。保留已有速度偏好，鼠标滚轮单独设置。 |
| **长按可连续撤销或恢复** | 左上角快速访问工具栏的撤销和恢复支持单击一步或长按连续执行。按住约 450 毫秒后开始重复，每次间隔约 120 毫秒。松手、移出按钮或没有更多历史记录时停止。 |

### 界面与窗口

| 优化要点 | 详细说明 |
| --- | --- |
| **文件侧边栏动画支持单独开关** | 点击“文件”可展开开始页，即使没有打开文档也有过渡动画。返回时蓝色侧栏向左退出，其他元素淡出。可在 **选项 → 高级 → 动画 → 文件侧边栏动画** 中关闭，动画仍受全局设置影响。 |
| **标题栏和功能区对齐，按钮留出边距** | 移除主界面的 Follow 按钮，调整共享按钮的上、下和右侧留白，增加头像与搜索框间距。根据功能区位置对齐头像和共享按钮中心、搜索框右边缘和编辑按钮右边缘。 |
| **点击整个搜索框都能查看建议** | 点按搜索框文字区域或放大镜都可以打开命令建议，窄窗口保留紧凑搜索入口。 |
| **多窗口使用系统控件** | 分屏和自由窗口模式下恢复系统栏，由系统提供可用的窗口控件。实际按钮由设备系统决定。未加入额外的应用内退出按钮。 |
| **接入 Android 文件和剪贴板服务** | 接入 Android 文件选择器、保存流程和剪贴板。编辑重要文档时请先保存，再使用系统窗口关闭按钮。 |

## 字体管理

打开 **文件 → 选项 → 字体**。默认只显示用户导入的字体，打开“显示系统字体”查看完整列表。可搜索字体名称、筛选“仅禁用”、逐个启用或禁用，或使用“全部启用”恢复所有字体。统计、筛选和操作分行显示。

**禁用会影响已有文档。** 字体会从选择列表中隐藏，已使用该字体的文字改用替代字体显示，换行和分页可能变化。重新启用后可以恢复。隐藏系统字体列表本身不会禁用系统字体。

### 添加单个字体

点击“导入字体或字体包…”选择字体文件，确认后立即生效。支持 TTF、OTF、TTC、OTC、WOFF、WOFF2。也可以在 Android 文件管理器中对 TTF、OTF 使用“打开方式 → WordCraft”。导入后会刷新字体列表。

### 从 ZIP 批量导入

1. 选择 ZIP，按钮旁显示读取和扫描进度。后台遍历各层文件夹，校验字体并统计重复、无效或不支持的文件。嵌套的 ZIP 不会再次解压。
2. 扫描完成后，确认窗口列出可导入的字体文件、字形名称、路径和大小。默认全选，可取消勾选。字体集合按文件选择。
3. 本次所选与之前待生效的文件合计超过 **20 个文件或 64 MiB** 时，应用再次询问。点击“取消”回到选择窗口，保留勾选状态。
4. 保存成功后，字体页显示提示横幅。**字体包在下次完全启动 WordCraft 时生效**，当前文档不会因批量导入逐个重新排版。切到后台再切回来可能仍是同一次运行。

建议按需勾选，字体越多，启动时的内存和加载时间可能越大。单个文件和解码后的单个字体各限 50 MiB，ZIP 最多 512 MiB、10,000 个条目，字体扫描展开量及待加载字体各限 512 MiB。用户字体上限为 1,000 个文件。

### 字体存储和共享

字体保存在应用私有目录 `files/fonts`。待生效的字体包单独保存在 `files/pending-fonts`。已安装字体可通过只读接口 `content://ai.storyteller.wordcraft.android.fonts/fonts` 共享给具备签名权限、使用同一证书的兼容应用。此接口由 WordCraft 提供，卸载后其他应用无法再通过它读取字体。请自行保留原始字体文件并遵守各字体授权。

## 开发与构建

Android 代码维护在 [android-integrated 分支](https://github.com/dxdxma/wordcraft-android-CNfix/tree/android-integrated)。推送到该分支会触发 [GitHub Actions 工作流](https://github.com/dxdxma/wordcraft-android-CNfix/blob/android-integrated/.github/workflows/android-smoke-build.yml)。

构建时取 [上游 main](https://github.com/storytold/wordcraft/tree/main) 的当前源码，叠加固定版本的 [CraftWord Android 适配层](https://github.com/HansaraKehan/CraftWord/tree/7a05f1478fa7869bbf6fce3ca3ead3de1cbb8b1a) 和本项目补丁。补丁独立维护，无需手工把整套 Android 改动合入上游。若上游更改了相关接口，仍需检查补丁是否适用。

| [android/](https://github.com/dxdxma/wordcraft-android-CNfix/tree/android-integrated/android) 中的文件 | 用途 |
| --- | --- |
| `host.patch`、`apply_layer.py` | Android 宿主、文件访问、输入、手势、窗口和设置 |
| `interface.patch`、`widgets.patch` | 标题栏、功能区、侧边栏动画、搜索和弹出菜单 |
| `system-fonts.patch`、`font-options.patch` | 中文字体、字体设置、禁用与替代显示 |
| `font_batch.rs`、`font_batch.java.inc` | ZIP 扫描、勾选、确认、暂存与启动加载 |
| `CraftFonts.java` | 同签名应用的只读字体接口 |

工作流缓存 Android NDK、Rust 工具链、依赖和工作区编译产物。缓存命中后仍会编译有变化的部分。构建和签名分为独立任务，签名材料不存放在源码中。自行构建时请使用自己的签名配置。

## 测试与反馈

请附上构建编号、设备型号、系统版本、输入方式和复现步骤。涉及字体时，请提供字体名称和格式。涉及排版时，请使用不含敏感信息的示例文档。

目前需要重点实测不同输入法下的键盘收起、长按拖选、持续撤销与恢复、大型字体包启动耗时和多窗口表现。绘图笔可用性、手写笔适配、滚动惯性和批量撤销历史列表的交互仍待完善。

## 致谢与许可

感谢 [ArtCraft / WordCraft](https://github.com/storytold/wordcraft)、[HansaraKehan / CraftWord](https://github.com/HansaraKehan/CraftWord) 以及上游翻译和开源社区的贡献。原项目介绍见 [WordCraft README](https://github.com/storytold/wordcraft/blob/main/README.md)。仓库附有 [MIT](LICENSE-MIT) 和 [Apache-2.0](LICENSE-APACHE) 许可，第三方组件和字体按各自许可使用。
