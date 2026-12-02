# 一次真实迁移的完整回放

> 这份记录来自 2026-12-01 到 2026-12-02 的一次真实账号迁移：
> 源账号 `@old_account` → 目标账号 `@new_account`。
> 账号名已脱敏，数字是真的，每一条结论都能在下面的输出里对上。

## 场景

源账号有 **31 个关注、296 条书签**，目标账号是空号。用户的要求很直接：搬过去，
而且不能把账号搞挂。

## 结果

| | 源 | 目标（迁移前） | 目标（迁移后） |
|---|---:|---:|---:|
| 关注 | 31 | 17 | **31** |
| 书签 | 296 | 257 | **292**（+4 条 X 明确不让收藏） |

29 个关注是这次新建的，35 条书签是补上的。所有结论都用 `verify` 回读目标账号的
页面逐条确认过，不看账本。

## 关键的一段：它差点把 31 条书签判成"已删除"

第一次跑完，账本上写着 296 条书签里 **39 条 `gone`（推文已删除）**。
用户看着目标账号只有 257 条书签，以为是"有些推文真的没了"。

但把那 39 条逐个打开回读之后：**31 条活着，书签按钮是未按下的状态**，
根本没收藏成功；6 条状态不明；只有 2 条真的没了。

原因在判定逻辑：推文页面没渲染出来的时候，DOM 里既没有收藏按钮也没有
"该推文已删除"的文案，旧代码把"读不到"直接当成了"不存在"。而这个判决是
终身的——标记为 gone 的条目永远不会再进重试队列。

```
# 修复前：39 条被永久标记为 gone
# 修复后：只有 X 自己说了"收藏不了"才算
[xm] 296 bookmarks in file, 37 pending this run
[xm] 1/37 <tweet-id> -> bookmarked (21.0s)
[xm] 2/37 <tweet-id> -> bookmarked (22.2s)
...
[xm] done: {"bookmarked": 272, "already_bookmarked": 20, "gone": 4}
```

现在那 4 条剩下的，报告里带着 X 自己的原话：

```
### Needs a look

- `gone` https://x.com/post_author_a/status/<id> - This post is from a suspended account
- `gone` https://x.com/post_author_b/status/<id> - You're unable to view this post
- `gone` https://x.com/post_author_c/status/<id> - re-read on 2026-12-02: the post page renders no tweet
- `gone` https://x.com/post_author_d/status/<id> - re-read on 2026-12-02: the post page renders no tweet
```

## 关键的一段：点击成功了，却被记成"失败"

18 条书签、3 个关注，账本上写着 `error`。但重新打开目标账号的页面一读，
按钮全是 `removeBookmark` / `Following`——**每一条其实都成功了**。

原因是 X 的界面状态比写入慢：收藏成功了，图标要过十几秒才翻。
旧代码等 14 秒就下结论"失败"，于是下次运行又去点一遍。

现在两个导入器在落定后都会**重新加载页面读一次服务端状态**，
拿状态说话，不拿动画说话。

## 关键的一段：导出抓到 0 个人

`export following` 明明在页面上看到 35 条时间线条目，却导出了 0 个账号。
原因是 `Page.addScriptToEvaluateOnNewDocument` 注册的脚本**跟着标签页活一辈子**：
早先一版有 bug 的钩子还留在那个标签页上，它先把"已安装"标记占了，
新钩子就一直让位。

修法是给钩子加版本号、新版本强制接管。修完：

```
[xm] wrote C:/Users/yuwen/.x-migrate/luban/export_following.json
[xm] 31 accounts captured (endpoints: [... 'Following', 'ExploreSidebar', ...])
```

31 个 handle 和另一个工具导出的 31 条**逐个对得上，顺序也一致**。

## 限流：它自己停

迁移期间 X 限流了。工具没有硬顶，而是停下、存盘、告诉你怎么办：

```
[xm] 1/2 @follower_one      -> already_following (4.3s)
[xm] 2/2 @follower_two      -> followed (7.4s)
...
[xm] RATE LIMITED - stopped early, progress saved. Sorry, you are rate limited...
[xm] Everything is resumable: rerun the same command later. Wait at
[xm] least an hour (X lifts follow limits slowly), then retry a small
[xm] batch with a LONGER --delay.
```

第二天再跑同一条命令，从断点接着走。

## 复现

上面的输出都能离线重放，不需要任何账号：

```bash
bash examples/record-demo.sh      # 重新生成 examples/demo-output.txt
python tests/test_cli_offline.py  # 22 项导入侧回归检查
node skills/x-migrate/scripts/test-hook.mjs  # 24 项导出钩子检查
```
