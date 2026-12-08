# 机器接口（候选池 #10）

## 一句话

让 agent 不用截图、不用读 400 行终端，就能拿到"这个仓现在什么形状、下一步该看哪"。
不做会怎样：每个 agent 都得自己解析 `findings.json`，字段一改就集体静默错。

## 不可逆决定

1. **契约是 `findings.json` 的 schema，不是终端文本**。终端/沙盘都是它的渲染；机器接口只认
   `schema_version` + 一批**稳定键**。改键 = 升 `schema_version` 并写变更记录（已经在做）。
2. **只读、本地、不联网**。接口不提供"修一下"能力——写操作（标注/规则）仍走 CLI 的人手动作。
   理由：一台 agent 批量改标注，等于把"判断"变成批量生成，违反规则 53（判断要有出处与署名）。
3. **三入口固定**：`findings`（现状）/ `trace`（关键词 → 命中 + 反向闭包 + 受影响测试）/
   `diff`（两次快照的身份级对比 + 本次改动体检）。这三件覆盖"看现状、查功能、看变化"，
   第四件（修复单）见 [fix-tickets](fix-tickets.md)，不算"读"接口。

## 数据形状（v1 拟定，未实现）

不新增文件；在现有产物上加一个**给机器读的薄层**，避免两套口径：

```json
// findings.json 已有，v1 只承诺这些键不挪位、不改语义：
{"schema_version": 6, "snapshot": {"scanned_at": "...", "repo_head": "..."},
 "repo": "...", "languages": ["dart"], "files": [...],
 "totals": {"source_files": 146, "orphans": 0, "transitive_dead": 0, ...},
 "health": {"numbers": [...], "next": [...], "notes": [...]},
 "signals": [{"kind": "hub", "file": "...", "fan_in": 15, "acked": true}],
 "rules": {"verdict": "stale", "violations": [], "structural_cycles": [...]},
 "capabilities": [{"key": "security.secrets", "status": "ran", "detail": "..."}],
 "diff": {"audit": {"available": true, "headline": "..."}}}
```

MCP（同一份契约的传输层，**只在本机跑**）：三个工具
`vibe_lens_scan(repo) -> findings 摘要`、`vibe_lens_trace(repo, keyword)`、`vibe_lens_diff(repo, prev)`；
参数只有仓路径与关键词，**不接受写入类参数**。

## 边界 / 不做什么

- **不传源码**：接口返回路径、计数、结论，不返回源码正文（沙盘内嵌源码是本地文件，不是接口）。
  与边界 10「永不上传」一致。
- **不让 agent 替工具"判"**：接口不说"这个死码该删"，只说"它零引用，且名字还出现在测试里"。
- **不做流式/服务化**：一个仓一次快照，读完即走；不提供常驻服务（watch 是 #11，另算）。

## 验收线

- 机器查：自检里已有"产物键存在"类断言；v1 要做的是**键清单断言**（上面那段 JSON 的键必须都在，
  缺一个就红），以及"`schema_version` 变了但 CHANGELOG 没写"的报错。
- 查不了：agent 拿到这份摘要能不能少走三成弯路 → 标「人工 review」，不假装能自动验。
