# 运行时透视（候选池 #9）

> **状态：已实现（v0.6.13）**。`--coverage` + `findings.coverage`；断言在自检「运行时透视 6 项」组。
> 这一篇保留"为什么这么定"——实现改了，不可逆决定要跟着改。

## 一句话

把"测试真的跑过哪些行"叠到图上：没亮的部分不是死的，**亮的部分是活的证据**——
静态判据说"没人 import"，运行时说"测试打过它"，两边打架的地方最值得看。

## 不可逆决定

1. **本工具永不执行目标仓代码**（边界：只读、不跑测试）。coverage 数据由用户跑完测试后
   **提供文件**（`--coverage <lcov.info|coverage.xml|.coverage>`），工具只解析。这条不破例：
   一旦自己跑测试，就接管了环境、依赖、超时和副作用，产品性质就变了。
2. **"跑过"只标事实，不反推死活**。`covered` / `not_covered` / `no_data` 三态；
   `not_covered` **不等于死码**（可能覆盖不全），这句话必须写在报告与页面上。
3. **打架是价值点**：静态死码（零引用）∩ 运行时跑过 → 标"动态入口，别删"——这正好补
   `dead_references` 的盲区（反射/字符串/路由）。

## 数据形状（v1 拟定）

```json
"coverage": {"source": "tests/lcov.info", "format": "lcov", "available": true,
             "files": {"ui/lib/src/x.dart": {"covered_lines": 12, "total_lines": 40}},
             "contradictions": [{"file": "ui/lib/src/x.dart", "static": "orphan", "runtime": "hit"}]}
```

节点上加 `runtime: "hit"|"miss"|"unknown"` 供页面染色；`contradictions` 单列，不并入 orphans。

## 边界 / 不做什么

- **不跑测试、不装依赖、不联网**（同 1）。
- **不把覆盖率当质量分**：只报"这段被跑过/没被跑过"，不做百分比评级。
- **不支持"反推测试用例"**：那是测试生成，另一件事。

## 验收线（已落成断言）

- 机器查：自检 **运行时透视 6 项**——lcov 解析成"文件 + 跑过几行" / 节点带 `hit|miss|unknown` 三态 /
  **静态死码 ∩ 跑过 = 动态入口**，进 `contradictions` 单列 / 修复单写"别直接删" /
  没给 coverage 时全 `unknown` 且写"没提供"（不是 0%）/ 格式不认识必抛。
- 查不了：覆盖率数据本身可不可信 → 「人工 review」。
