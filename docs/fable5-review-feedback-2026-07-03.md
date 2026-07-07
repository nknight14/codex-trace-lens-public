# Fable 5 review 反馈 - 2026-07-03

这份文件用于回复 Fable 5 对 Codex Trace Lens 的审查。总体判断：
Fable 5 的 review 很有价值，#1、#3、#6、#8b 等确实抓到了真实问题；
但 #2 sandbox 的修复建议忽略了当前 Windows nested `codex exec` 的实际
运行限制，不能照建议直接改。

## 总结

- 本轮已修：`</script>` 注入、JS/Python timestamp 优先级分歧、live
  server 渲染竞态、unknown JSON schema 静默污染、`/api/health` alias、
  PowerShell 7 guard、performance JSON lifecycle、假 sparkline 删除。
- 判断正确但暂缓：角色推断配置化、live 增量解析、wrapper/server live
  链路整合、前端大 trace 性能、跨平台 Python capture。
- 部分正确但不能照做：sandbox profile 映射。安全担忧成立，但把
  `inspect` 直接改成 `read-only` 在当前 Windows 环境里会让正常检查流程
  变得不可靠。

## 逐条判断

| # | Fable 5 建议 | 判断 | 反馈 |
|---|---|---|---|
| 1 | renderer 存在 `</script>` injection | 对 | 已修。`render_codex_trace_ui.py` 现在对 embedded trace payload 和 viewer meta 都使用 script-safe JSON。测试覆盖了 `</script><img ...>` 载荷。 |
| 2 | `inspect` / `edit` 实际都是 `danger-full-access` | 部分对，但修法不适合当前环境 | “prompt 不是权限边界”这个批评对；但 review 忽略了当前 Windows nested `codex exec` 下 `read-only` / `workspace-write` 可能在 shell 命令启动前失败，错误为 `windows sandbox: spawn setup refresh`。因此不能简单把 profile 映射改成 raw sandbox。 |
| 3 | Python 和 JS timestamp 优先级不同 | 对 | 已修。JS 现在也优先使用 `_captured_at`，与 Python analyzer 一致，并加了回归测试。 |
| 4 | role inference 依赖个人 prompt 短语 | 对 | 暂缓。后续应该优先读结构化 agent 字段；如果 trace 不提供，再用共享配置规则推断，并在 UI 标注 inferred。 |
| 5 | live 链路全量重建，长会话撑不住 | 对 | 暂缓。当前小 trace 可接受；长会话需要 per-file parse cache，长期改成事件增量推送。 |
| 6 | server render 有并发竞态 | 对 | 已修。`TraceIndexState.render_if_changed()` 现在用 `render_lock` 串行化。 |
| 7 | PS1 wrapper 的 live render 会阻塞 capture | 基本对 | 暂缓。长期应该由 server 统一负责 live visualization，wrapper 主要负责捕获 JSONL。但这会改变 fallback freshness，需要单独迁移。 |
| 8a | Python command fallback id 会碰撞，unfinished commands 不可见 | 对 | 暂缓。需要扩展 performance contract，让 pending command span 也能进入摘要。 |
| 8b | unknown schema JSON 会被 compare 当 JSONL 静默污染 | 对 | 已修。未知 `.json` schema 现在会明确报错，CLI exit code 为 2。 |
| 8c | CLI lifecycle/stale flags 和 viewer 不一致 | 对 | 已部分修复。analyzer 现在把静态 `lifecycle_state` 写进 performance JSON 的 `run` block；`stale` 仍属于 viewer/live supervision 的动态判断。 |
| 8d | thresholds 在 Python/JS 双写 | 对 | 暂缓。后续做共享 config 或 CLI 参数。 |
| 9 | timeline 大 trace 可扩展性不足 | 对 | 暂缓。当前真实规模还可用；后续需要 clustering/virtualization。 |
| 10 | search 每次 render 做 `JSON.stringify(event.item)` | 对 | 暂缓。可以在 normalize 时预计算 `_search`。 |
| 11 | comparison row 每次 render 重扫 run | 对 | 暂缓。应缓存 run summary。 |
| 12 | metric sparkline 是假趋势线 | 对 | 已修。删除 metric card 上的装饰性 fake sparkline，而不是画没有数据支撑的趋势。 |
| 13 | `shortType` 死代码、session cap 静默丢弃 | 大概率对 | 已部分修复。`shortType` 已删除；session cap 的 UI truncation notice 仍暂缓。 |
| 14 | `check.py` 硬依赖 Node | 有争议 | 这个 repo 的质量门必须验证 shipped browser parser，所以 Node 依赖是合理的。可以未来加 `--skip-node-if-unavailable`，但默认静默跳过会削弱质量门。 |
| 15 | wrapper Windows-only；应加 Python capture / PowerShell 7 guard | 部分对 | 已加 `#Requires -Version 7`。跨平台 Python capture 有价值，但当前用户环境就是 Windows，本阶段不是最高优先级。 |
| 16 | CI Python 3.12、本地 3.14 | 观察正确，无需立即改 | 当前没有不兼容；后续注意别引入只有 3.14 才有的 API。 |

## sandbox 这条应该怎么回复

Fable 5 对 sandbox 的安全担忧是对的，但结论需要改：

当前目标不是“永远使用 `danger-full-access`”，而是：

1. 先 probe 当前环境里 Codex sandbox setup 是否可用。
2. 如果 `read-only` / workspace-limited sandbox 能稳定工作，就用真实
   sandbox。
3. 如果 sandbox 在当前 Windows nested `codex exec` 下已知会失败，才 fallback
   到 permission profiles + git/permission reports。
4. 高风险操作仍然必须保留显式用户批准和 review gate。

因此，当前 `inspect` / `edit` / `full` 都映射到 `danger-full-access` 是一个
Windows 兼容性 workaround，不是安全设计上的理想状态。这个边界确实弱于 OS
sandbox，所以文档必须诚实说明 residual risk；但直接按 Fable 5 建议把
`inspect` 改成 `--sandbox read-only`，会让当前正常 inspection workflow 变得
不稳定。

更合理的近端改法是：把这些 profile 明确描述为 advisory execution profiles
（意图档位 + 事后报告），等 sandbox preflight 能可靠判断后，再自动选择真实
sandbox。

## 本轮已落地修复

- renderer 内联 JSON 改为 script-safe JSON，防止 `</script>` 逃逸。
- 增加 embedded trace data 和 viewer meta 的 XSS 回归测试。
- JS `extractTimeMs()` 改为优先 `_captured_at`，与 Python analyzer 一致。
- 增加 timestamp priority 回归测试。
- live server 渲染过程增加 `render_lock`。
- live server 新增 `/api/health` alias，并保留 `/health`。
- 增加 HTTP 层测试，验证两个 health endpoint。
- compare 对 unsupported `.json` schema 明确报错，不再产出假 comparison row。
- 增加 unknown schema CLI 回归测试。
- `invoke-codex-traced.ps1` 增加 `#Requires -Version 7`。
- performance JSON 增加静态 `lifecycle_state`，comparison row 不再默认 `unknown`。
- 删除 metric card 的装饰性 fake sparkline。
- 删除未引用的 `shortType` 死代码。
