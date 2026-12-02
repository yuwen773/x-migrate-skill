# x-migrate

> 换号了，关注和书签不想手动点一遍——而且它必须**慢**，慢到 X 不觉得你在刷。

把 X（Twitter）的**关注**和**书签**从账号 A 搬到账号 B，全程复用你自己已经登录的 Chrome。
不重开浏览器、不问密码、不走官方 API、不连任何第三方服务。

**已实测**：31 个关注 31/31 到位，296 条书签 292 条到位（余 4 条 X 明确不让收藏），
全程一次限流都没硬顶。

---

## 你什么时候需要它

- 换了个 X 号，想把老号的关注和书签搬过去
- 想知道"我到底关注了谁 / 收藏了什么"，要一份**能导出**的清单
- 账号被封/被改之后，想把关系重新建立起来
- 想给另一个账号"补上"一批关注，但不想手工一个个点

## 它会交付什么

| 产物 | 是什么 |
|---|---|
| `following.json` | 导出：账号关注的人（handle、显示名、粉丝数、认证/保护标记） |
| `bookmarks.csv` | 导出：书签（推文 id、URL、作者、正文、时间） |
| `report.md` | 对账：各状态计数、"需要看看"、"还差多少" |
| `~/.x-migrate/progress/*.json` | 账本：每一条动作的实时状态，断了能续 |

## 快速开始

```bash
git clone <this-repo>
bash install.sh          # 复制到 ~/.claude/skills/x-migrate/
```

```bash
cd ~/.claude/skills/x-migrate

# 0. 先认人：哪个 Chrome profile 是哪个 X 账号
python scripts/xm.py profiles

# 1. 从源账号导出
python scripts/xm.py export following  --account @source_user --out following.json
python scripts/xm.py export bookmarks --account @source_user --out bookmarks.csv

# 2. 先看计划，什么都不点
python scripts/xm.py import follow   --file following.json --dry-run
python scripts/xm.py import bookmark --file bookmarks.csv  --dry-run

# 3. 导入目标账号（关注默认 60s 一个，账号安全优先）
python scripts/xm.py import follow   --account @dest_user --file following.json
python scripts/xm.py import bookmark --account @dest_user --file bookmarks.csv

# 4. 出报告，再独立回读目标账号
python scripts/xm.py report --following following.json --bookmarks bookmarks.csv --out report.md
python scripts/xm.py verify  --following following.json --bookmarks bookmarks.csv --sample 12
```

**前提**：Python 3.8+（纯标准库）、Node 22+、Chrome 136+。Chrome 要开
`chrome://inspect/#remote-debugging` 并勾选 "Allow remote debugging"，**首次连接要手动点一次 Allow**。
Chrome 只允许一个调试连接，所以全程保持一个桥，别再起第二个。

## 触发方式

在 Claude Code 里说这些话就会自动用上：

- 迁移 X 关注 / 把关注搬到新账号
- 导出我的书签 / 备份 X 书签
- 导出我关注的列表
- 这个号的关注搬到那个号
- twitter backup / export twitter bookmarks
- 迁移 X 关注、导出书签、换号关注

## 示例

```
[xm] 31 accounts in file, 14 pending this run
[xm] 1/14 @thsottiaux      -> already_following (5.6s)
[xm] 2/14 @Kv08chitang     -> followed (6.1s)
...
[xm] RATE LIMITED - stopped early, progress saved. Sorry, you are rate limited...
[xm] Everything is resumable: rerun the same command later. Wait at
[xm] least an hour (X lifts follow limits slowly), then retry a small
[xm] batch with a LONGER --delay.
```

被限流时它**自己停**，把进度存盘，然后告诉你隔多久、怎么续——不会硬顶，不会把账号搭进去。

## 它和同类有什么不同

| | x-migrate | Twitter Mark | Circleboom |
|---|---|---|---|
| 把关注从 A 搬到 B | ✅ | ❌ 只读同步 | ⚠️ 导出 CSV 后手动执行 |
| 书签双向 | ✅ 导出+导入 | ✅ 备份+恢复 | ❌ |
| 需要第三方账号 | ❌ | ❌ | ❌ 但要 OAuth 授权 |
| 需要重新登录 | ❌ 用你自己的登录态 | ❌ | — |
| 写操作限流保护 | ✅ 主动停+续跑 | — | — |
| 结论可回读复核 | ✅ `verify` | — | — |
| 开源 / 免费 | ✅ MIT | 闭源，免费档 1 账号 | 闭源付费 |

最关键的一条：**它不会把没成功的记成成功，也不会把能搬的记成"没了"。**
一次真实迁移里，旧的判定逻辑把 31 条活着的书签记成"已删除"、把 18 条已收藏的记成"失败"，
还把 2 个能关注的账号记成"账号不可用"——全部是静默的，没有一处报错。
现在每一条写操作都在落定后**重新读一次页面**，拿服务端状态说话。

## 安全边界

- **它写的是你的账号**：关注和收藏都是公开/半公开动作，X 禁止批量自动化。默认节奏偏保守（关注 60s），因为被限流的代价远高于多等几分钟。
- **书签是私有的**：搬进另一个账号后，那个号的关注者能看到它的书签副本。
- **它不碰密码、不上传、不连第三方**：全程只和 `127.0.0.1` 上的本地桥说话。
- **它只做关注和书签**：列表、私信、点赞、发帖都不做。
- **它永远不复制你的 Chrome 配置目录**：状态目录里只有账本和导出物。

## 文件结构

```
skill/                     ← 安装进 ~/.claude/skills/x-migrate/ 的部分
├── SKILL.md               给 Agent 看的说明书（触发条件在这里）
├── scripts/
│   ├── xm.py              CLI：profiles / export / import / verify / report
│   ├── cdp.py             CDP 客户端
│   ├── cdp-bridge.mjs     本地 CDP 桥（Node，端口 3457）
│   └── test-hook.mjs      导出钩子自检（24 项）
└── references/
    ├── setup.md           Chrome/proxy/profile 的坑
    ├── rate-limits.md     限流的真实形态与节奏
    └── formats.md         输入输出格式、账本状态含义
```

状态目录（**不在仓库里**，避免把你的真实账号数据推到 GitHub）：

```
~/.x-migrate/
├── progress/              账本：每个「源-目标-动作」一份
└── work/                  导出、报告、诊断产物
```

## 验证与测试

```bash
cd skill && node scripts/test-hook.mjs
```

24 项检查，用**真实抓到的报文形状**喂给导出钩子，断言它解析出的 handle、顺序、计数。
其中一项专门防这个坑：页面上残留着旧版本钩子时，新钩子必须能接管而不是让位。

导入侧没有自动化测试（要真账号），所以用 `verify` 做**回读式**独立复核：
不看账本，重新打开目标账号的页面逐条读真实状态。

## 已知边界

- 只支持关注和书签
- 推文被删、作者被封、作者限制可见 → 收藏不了，会在报告里写明原因
- 保护账号只能发关注请求（`Follow back`），不能直接关注
- 两个账号同名时用 `--context <browserContextId>` 指定
- Windows 优先（`DevToolsActivePort`、profile 路径），macOS/Linux 未实测

## License

MIT
