<sub>🌐 <b>中文</b> · <a href="README.en.md">English</a></sub>

<div align="center">

# x-migrate

> *「换号了，关注和书签还在老号里 —— 而它们本来只是几十次点击。」*

[![Claude Code](https://img.shields.io/badge/Claude%20Code-skill-purple.svg)](https://claude.com/code)
[![skills.sh](https://skills.sh/b/yuwen773/x-migrate-skill)](https://skills.sh/yuwen773/x-migrate-skill)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://www.python.org/)
[![Node](https://img.shields.io/badge/node-22%2B-green.svg)](https://nodejs.org/)
[![Platform](https://img.shields.io/badge/tested_on-Windows%2011-lightgrey.svg)](https://learn.microsoft.com/windows/)

**用你已经登录的浏览器，把关注和书签搬到另一个账号：慢到不被限流，断了能续，每一条都能回读核对。**

[它解决什么问题](#它解决什么问题) · [效果示例](#效果示例) · [快速开始](#快速开始) · [触发方式](#触发方式) · [它和同类有什么不同](#它和同类有什么不同) · [安全边界](#安全边界) · [验证与测试](#验证与测试)

</div>

---

<div align="center">

![x-migrate demo](examples/demo.gif)

<sub>真实输出录制：<code>examples/record-demo-gif.py</code>（无需账号，可随时重录）</sub>

</div>

---

## 它解决什么问题

事情是这样的：你换了个 X 号。

老号里躺着 296 条书签、31 个关注。它们是你一天天攒下来的——某条技术帖、某个人的主页、
某个只在你关注列表里才看得见的账号。换号之后，这些东西不会自己跟你走。

X 官方的迁移只给「列表」，免费档根本不给你读书签。于是大部分人最后停在两个选项：
手动点，或者把账号密码交给某个第三方工具。

x-migrate 换了个思路：**不碰你的密码，不开第二个浏览器，也不连任何外部服务。**
它直接接管你**已经登录**的那个 Chrome——同一个 profile、同一份 cookie、同一份信任度——
然后照着 X 自己的界面，一个一个点。

慢是故意的。X 对批量写操作有配额，默认 60 秒一个的节奏，是为了让你的账号活着走完全程。

还有一个更隐蔽的问题，很多工具栽在这里：**它们会把"没成功"记成"成功"**，
也会把"页面还没加载出来"记成"内容已删除"。一次真实迁移里，这两种误判差点让
31 条活着的书签从清单里消失，还带走了 2 个能关注的账号。

x-migrate 的每一条写操作落定之后，都会**重新读一次页面**——拿服务端状态说话，
不拿界面动画说话。

---

## 效果示例

<div align="center">

**导出：把真实报文喂给真实钩子**

```
$ node examples/demo-hook.mjs
[hook] captured 5 accounts from 5 timeline entries
[hook] endpoints seen: Following
[hook]   @alpha_account      followers=17224   verified=true protected=false
[hook]   @bravo_account      followers=15853   verified=true protected=false
[hook]   @charlie_x          followers=14482   verified=true protected=false
[hook]   @delta_account      followers=13111   verified=true protected=false
[hook]   @echo_ops           followers=11740   verified=true protected=false
```

**导入：断点续跑，取的是待办而不是文件开头**

```
$ python scripts/xm.py import follow --file following.json --progress progress.json --dry-run
[xm] 5 accounts in file, 3 pending this run
[xm] dry run - nothing was clicked. First 10: @gamma, @delta, @epsilon

$ python scripts/xm.py import follow --file following.json --progress progress.json --limit 2 --dry-run
[xm] 5 accounts in file, 2 pending this run
[xm] dry run - nothing was clicked. First 10: @gamma, @delta
```

</div>

<sub>上面每一行都是真跑出来的，可以离线复现：`bash examples/record-demo.sh`。
一次真实迁移的完整回放（296 条书签、31 个关注、限流与修复）见
[examples/real-run.md](examples/real-run.md)。</sub>

---

## 快速开始

```bash
npx skills add yuwen773/x-migrate-skill
```

或者手动装（想改代码就用这条）：

```bash
git clone https://github.com/yuwen773/x-migrate-skill.git
cd x-migrate
bash install.sh                  # Windows: powershell -ExecutionPolicy Bypass -File install.ps1
```

装完，对 Agent 说这一句就行：

```text
用 x-migrate 把 @源账号 的关注和书签搬到 @目标账号
```

它会自己认人、导出、先给你看计划、确认后再动手：

```bash
cd ~/.claude/skills/x-migrate

python scripts/xm.py profiles                       # 哪个 Chrome profile 是哪个 X 账号
python scripts/xm.py export following  --account @source_user --out following.json
python scripts/xm.py export bookmarks --account @source_user --out bookmarks.csv

python scripts/xm.py import follow   --file following.json --dry-run   # 只看计划，不点
python scripts/xm.py import bookmark --file bookmarks.csv  --dry-run

python scripts/xm.py import follow   --account @dest_user --file following.json
python scripts/xm.py import bookmark --account @dest_user --file bookmarks.csv

python scripts/xm.py report --following following.json --bookmarks bookmarks.csv --out report.md
python scripts/xm.py verify  --following following.json --bookmarks bookmarks.csv --sample 12
```

**前置条件**（写在这儿，免得你踩坑）：

| 要求 | 说明 |
|---|---|
| Python 3.8+ | 纯标准库，不用 pip install |
| Node 22+ | 只用来跑那个本地 CDP 桥 |
| Chrome 136+ | 开 `chrome://inspect/#remote-debugging`，勾上 "Allow remote debugging" |
| 一次手动点击 | Chrome 首次连接会弹授权框，**要人点 "Allow"**。Chrome 只允许一个调试连接，全程保持一个桥 |

---

## 触发方式

在 Claude Code 里说这些话就会自动用上：

- 迁移 X 关注 / 把关注搬到新账号
- 导出我的书签 / 备份 X 书签
- 导出我关注的列表
- 这个号的关注搬到那个号
- 换号了，帮我把书签搬过去
- twitter backup / export twitter bookmarks
- 迁移 X 关注、导出书签、换号关注

---

## 它会交付什么

| 能力 | 交付物 | 说明 |
|---|---|---|
| 导出关注 | `following.json` | handle、显示名、粉丝数、认证/保护标记，**顺序与 X 一致** |
| 导出书签 | `bookmarks.csv` | 推文 id、URL、作者、正文、时间 |
| 导入关注 | 目标账号的关注列表 | 点真实 UI 按钮，默认 60s 一个 |
| 导入书签 | 目标账号的书签 | 同上，默认 5–20s 一个 |
| 对账 | `report.md` | 各状态计数、"需要看看"、"还差多少" |
| 回读复核 | 终端输出 | `verify` 重新打开目标账号的页面逐条读真实状态 |
| 续跑 | `~/.x-migrate/progress/*.json` | 每条动作实时落盘，断了能接 |

---

## 它和同类有什么不同

| | x-migrate | Twitter Mark | Circleboom | 官方 API |
|---|---|---|---|---|
| 把关注从 A 搬到 B | ✅ | ❌ 只读同步 | ⚠️ 导出 CSV 后手动执行 | ❌ 无此能力 |
| 书签双向 | ✅ 导出 + 导入 | ✅ 备份 + 恢复 | ❌ | 免费档不可读 |
| 需要第三方账号 | ❌ | ❌ | ❌ 但要 OAuth 授权 | ✅ 但要开发者资质 |
| 需要重新登录 | ❌ 用你自己的登录态 | ❌ | — | — |
| 写操作限流保护 | ✅ 主动停 + 存盘 + 续跑 | — | — | 由平台配额决定 |
| 结论可回读复核 | ✅ `verify` | — | — | — |
| 开源 / 免费 | ✅ MIT | 闭源，免费档 1 个账号 | 闭源付费 | — |

最关键的一条：**它不会把没成功的记成成功，也不会把能搬的记成"没了"。**
一次真实迁移里，旧的判定逻辑把 31 条活着的书签记成"已删除"、把 18 条已收藏的记成"失败"，
还把 2 个能关注的账号记成"账号不可用"——全部是静默的，没有一处报错。
现在每一条写操作都在落定后重新读一次页面。
完整经过见 [examples/real-run.md](examples/real-run.md)。

---

## 安全边界

**它不会做的事：**

- **不碰你的密码。** 它驱动的是你已经登录的浏览器，账号的信任度留在原地。
- **不连任何第三方服务。** 全程只和 `127.0.0.1` 上的本地桥说话，不上传任何东西。
- **不复制你的 Chrome 配置目录。** 状态目录里只有账本和导出物。
- **不写列表、私信、点赞和发帖。** 只做关注和书签。
- **不在限流时硬顶。** 命中限流就停下、存盘、告诉你隔多久再来。

**它会写的是你的账号**：关注和收藏都是公开或半公开动作，X 禁止批量自动化。
默认节奏偏保守，因为被限流的代价远高于多等几分钟。

**它会停下来问你的时候**：导入前给你看计划；命中限流时；目标账号不是 `--account`
指的那个时（宁可报错，也不往错账号里写）。

**书签是私有的**：搬进另一个账号之后，那个号的关注者能看到它的书签副本。

---

## 文件结构

```
x-migrate/                     ← 仓库根
├── skills/x-migrate/          ← 安装进 ~/.claude/skills/x-migrate/ 的部分
│   │                           （这个路径是 skills.sh / npx skills 的标准位置）
│   ├── SKILL.md               给 Agent 看的说明书（触发条件写在这里）
│   ├── scripts/
│   │   ├── xm.py              CLI：profiles / export / import / verify / report
│   │   ├── cdp.py             CDP 客户端
│   │   ├── cdp-bridge.mjs     本地 CDP 桥（Node，端口 3457）
│   │   └── test-hook.mjs      导出钩子自检（24 项）
│   └── references/
│       ├── setup.md           Chrome / profile / 代理的坑
│       ├── rate-limits.md     限流的真实形态与节奏
│       └── formats.md         输入输出格式、账本状态含义
├── tests/
│   ├── test_cli_offline.py    导入侧离线回归（22 项）
│   └── check-no-secrets.sh    凭据 / 账号数据扫描
├── examples/
│   ├── demo.gif                首屏那段演示（真实输出录制）
│   ├── demo.tape               它的 vhs 录制脚本
│   ├── record-demo-gif.py      重录 GIF（无需账号）
│   ├── record-demo.sh          重新生成 demo-output.txt
│   ├── demo-hook.mjs           把真实报文喂给真实钩子
│   └── real-run.md             一次真实迁移的完整回放
├── scripts/build_skill.py     校验 + 打包成 .skill
├── install.sh / install.ps1   安装脚本
└── .github/workflows/ci.yml   CI
```

状态目录在仓库外，避免把你的真实账号数据推到 GitHub：

```
~/.x-migrate/
├── progress/   账本：每个「源-目标-动作」一份
└── work/       导出、报告、诊断产物
```

---

## 验证与测试

```bash
node skills/x-migrate/scripts/test-hook.mjs    # 24 项：导出钩子
python tests/test_cli_offline.py    # 22 项：导入侧判定
python scripts/build_skill.py       # 校验 + 打包
bash tests/check-no-secrets.sh      # 凭据 / 账号数据扫描
python examples/record-demo-gif.py  # 重录首屏 GIF（需要 Pillow）
```

导入侧没有自动化测试（那要真账号），所以用 `verify` 做**回读式**独立复核：
不看账本，重新打开目标账号的页面逐条读真实状态。

**验收标准**：装完之后，Agent 应该能自己跑完 `profiles → export → dry-run → import →
report`，并在遇到限流时停下来告诉你，而不是把失败说成成功。

---

## 常见问题

**命令卡住不报错。** Chrome 会冻结被遮挡或后台窗口的渲染进程，冻结的渲染进程不响应
`Runtime.evaluate`。修法是对标签页执行 `Page.bringToFront`（`cdp.wake()` 每次导航前都会做）。
它会抢焦点，这是故意的——你看得见自动化在干什么。

**只有一个 profile 能用。** Chrome 不允许对非默认 profile 调用 `Target.createTarget`
（"Failed to find browser context"）。改用那个 profile 里已有的标签页，工具会自动这么做，
用完把原来的页面还回去。

**导出的结果说没抓到东西。** 先跑 `node skills/x-migrate/scripts/test-hook.mjs`：通过了就说明解析没问题，
是安装的问题。钩子注册用的 `Page.addScriptToEvaluateOnNewDocument` **跟着标签页活一辈子**，
旧版本留下的钩子会先占位，工具因此给钩子加了版本号、新版本强制接管。

**提示连不上。** 另一个调试客户端（Playwright、某个 cdp-proxy）占着 Chrome 唯一的调试连接槽，
先把它停掉。

---

## 致谢

- [obra/superpowers](https://github.com/obra/superpowers) —— README 的首屏结构和
  "When Something Goes Wrong" 这一节的写法
- [mattpocock/skills](https://github.com/mattpocock/skills) —— 徽章与"30 秒安装"的说法
- [daymade/claude-code-skills](https://github.com/daymade/claude-code-skills) —— 徽章块、
  双语 README、提交前的密钥扫描
- [CharlesXu-HQ/cdp-browser-access](https://github.com/CharlesXu-HQ/cdp-browser-access) ——
  浏览器发现与多 profile 的处理思路
- [vladkens/twscrape](https://github.com/vladkens/twscrape) —— 把"被限流"和"账号被封"
  分开建模，而不是混成一个 error

---

## License

[MIT](LICENSE)

---

<div align="center">

*用你自己登录的浏览器，安静地把事情搬完。*

</div>
