## 问题描述

**LAB9-01：UTC 初始化与业务服务的时间约定不一致，岗位提前 8 小时截止。**

实验九集成测试将 `seed_demo_data → SQLite → JobService / ApplicationService` 串联后发现：数据初始化函数直接格式化 UTC 时间，业务服务却统一按 `Asia/Shanghai` 解释数据库时间。两个模块各自可以执行，但组合后的截止时间判断错误。

- 影响范围：使用 UTC（或其他非业务时区）时间装载的演示／测试数据；按北京时间初始化的原有演示不受此问题影响。
- 严重程度：一般功能缺陷；优先级：正常（影响跨时区数据装载与业务链路一致性）。
- 环境：macOS、Python 3.12.14、SQLite 3.53.1；无 HTTP/Web 模块。
- 缺陷基线：`fbfe05c`；可直接复现的测试提交：[`e54a19d`](https://github.com/hitbug-11/Software-Engineering/commit/e54a19d5f039bdf1f7cd91d09d9953f4642ca044)。

## 复现步骤

在独立克隆目录检出复现提交，避免影响已有工作区：

```bash
git clone https://github.com/hitbug-11/Software-Engineering.git lab9-repro
cd lab9-repro
git switch --detach e54a19d
python3 -m docs.lab9.reproduce_timezone
```

脚本只使用标准库，在临时数据库中执行以下操作，并在退出时清理：

1. 以 `2026-12-08 01:00 UTC`（北京时间 09:00）调用 `seed_demo_data`；岗位截止时间设为初始化时刻的下一天。
2. 将业务时钟推进 20 小时，至 `2026-12-08 21:00 UTC`（北京时间次日 05:00）。
3. 通过真实岗位模块查询可申请岗位，并由有效学生会话提交岗位 1 的申请。

## 预期结果与实际结果

| 检查项 | 预期结果 | 修复前实际结果 |
| --- | --- | --- |
| 岗位 1 的数据库截止时间（北京时间） | `2026-12-09 09:00:00` | `2026-12-09 01:00:00` |
| 初始化后 20 小时的可申请岗位 | `[1, 2]`，距截止还有 4 小时 | `[]`，被提前判定截止 |
| 学生提交岗位 1 | 成功，返回 `pending` | 抛出 `BusinessError`，错误码 `JOB_UNAVAILABLE` |
| 复现脚本结果 | `matches_expected: true`，退出码 0 | `matches_expected: false`，退出码 1 |

直接运行集成回归也可复现：

```bash
python3 -m unittest tests.test_integration.ClockIntegrationTests -v
```

原始输出为 `Ran 2 tests`、`FAILED (failures=2, errors=1)`。两项测试方法均未通过；计数包含子场景的断言失败与异常，不能理解为三项测试方法失败。

证据：[复现输出](https://github.com/hitbug-11/Software-Engineering/blob/e54a19d/docs/lab9/reproduce-before.txt)、[失败测试日志](https://github.com/hitbug-11/Software-Engineering/blob/e54a19d/docs/lab9/timezone-red.txt)。缺陷直接存在于原基线，未通过修改正确代码制造失败。

## 原因与修复方案

数据库设计要求时间统一存储为北京时间的 `YYYY-MM-DD HH:MM:SS`。`seed_demo_data` 的 `stamp()` 直接对传入时间做 `strftime`，丢失了时区信息；岗位服务和申请服务随后按北京时间比较，形成 8 小时偏移。

已在数据装载入口先校验时间带有效时区，再统一转换为 `Asia/Shanghai` 后计算和写入所有时间字段。保留现有表结构、业务规则和有效 UTC 时钟支持。

## 验收标准

- 同一时刻分别以 UTC 与北京时间初始化，用户及岗位的持久化时间一致。
- 初始化后 20 小时仍可查询并申请；到达准确截止时刻后查询与提交均拒绝新增申请。
- 无时区或错误类型的初始化时间在写入前被拒绝，数据库不产生部分数据。
- 集成用例和全部既有测试通过；真实事务、审计与名额竞争未退化。


## 修复与回归验证

修复提交：[`70d0c89`](https://github.com/hitbug-11/Software-Engineering/commit/70d0c891b32d61806d853e45a62939711e910e36)。

- 在 `seed_demo_data` 入口拒绝无时区及错误类型输入，并调用 `astimezone(BUSINESS_TIMEZONE)` 后再生成所有持久化时间。
- 相同脚本复测：截止时间恢复为 `2026-12-09 09:00:00`，20 小时后岗位列表为 `[1, 2]`，提交结果为 `pending`，`matches_expected: true`，退出码 0。
- 原两项失败回归转为通过；扩充后 **10 项集成测试全部通过**，全套 **63 项测试全部通过**。
- 全套语句覆盖 **323/323（100.00%）**，分支覆盖 **63/64（98.44%）**，综合覆盖 **99.74%**。单独运行集成测试的语句覆盖为 302/323（93.50%），不是全套覆盖率。
- 编译检查、差异检查和命令行演示通过；外键检查无违规。SQL 触发器故障注入验证了审计失败回滚，两服务并发验证了名额不会超分配。

[修复后复现输出](https://github.com/hitbug-11/Software-Engineering/blob/70d0c89/docs/lab9/reproduce-after.txt) · [集成测试日志](https://github.com/hitbug-11/Software-Engineering/blob/70d0c89/docs/lab9/integration-tests.txt) · [全套回归日志](https://github.com/hitbug-11/Software-Engineering/blob/70d0c89/docs/lab9/full-tests.txt) · [覆盖率报告](https://github.com/hitbug-11/Software-Engineering/blob/70d0c89/docs/lab9/coverage.txt)

**验收结论：上述验收标准均已满足，问题已修复。** 当前数据模型及业务规则保持不变。本次验证覆盖临时 SQLite 数据库中的服务交互，不作为生产环境压力测试结论。
