# 实验九：集成测试

## 对象、策略与环境

以实验八完成后的 `fbfe05c` 为基线，沿用既有 GitHub 仓库。
参考《11 软件系统测试》第 5—6、8、19—20 页关于模块接口、增量集成和真实记录的要求，
在已有可运行系统上按“数据装载与存储→用户/岗位服务→申请与审计完整链路”逐步扩充测试。
这不是从零逐个接入尚未实现模块，也没有额外搭建 HTTP 服务。

使用 macOS、Python 3.12.14、SQLite 3.53.1、unittest、coverage.py 7.18.0。
每个测试方法创建独立临时 SQLite 文件，结束自动清理；业务时钟固定，服务与仓储均为真实实现。
可信测试夹具签发会话，不代表已实现密码登录。IT07 通过真实 SQLite 触发器注入失败，未使用 Mock 替代审计仓储。
接口无 HTTP/Web 入口，因此直接运行 Python 接口驱动，不使用 Postman。

## 用例与方法映射

下表均在 `tests/test_integration.py` 中实现。10 个方法全部通过；subTest 不重复计数。

| ID | 方法 | 交互与断言 |
| --- | --- | --- |
| IT01 | test_utc_seed_persists_business_timezone | UTC/北京时间的同一瞬间装载后，全部岗位时间及用户创建时间一致 |
| IT02 | test_utc_seed_preserves_deadline_across_interfaces | 装载后 20h 可查询并申请，到 24h 查询为空且新申请被拒绝 |
| IT03 | test_invalid_seed_clock_writes_nothing | 无时区、None、字符串时间在写入前被拒绝；用户和岗位表为空 |
| IT04 | test_application_lifecycle_updates_both_readers | 提交、双方查询、撤回、原 ID 恢复、录用、岗位列表变化、审计与外键 |
| IT05 | test_stale_listing_does_not_reserve_quota | 两服务间列表快照过期后，提交重新校验名额；失败不留下申请 |
| IT06 | test_identity_changes_reach_existing_services | 查询归属隔离、越权撤回、数据库停用、单会话撤销及其他会话保持有效 |
| IT07 | test_audit_failure_rolls_back_acceptance_and_allows_retry | SQL 触发器令成功审计失败；录用回滚、失败审计独立提交；移除触发器后重试成功 |
| IT08 | test_two_services_compete_for_one_remaining_place | 两服务、两线程、独立连接竞争一个名额，只一人录用；另一人 QUOTA_FULL；状态与日志一致 |
| IT09 | test_job_closure_blocks_new_but_keeps_pending_decisions | 关闭岗位后查询隐藏且拒绝新申请，原有待处理申请仍可处理 |
| IT10 | test_rejection_persists_across_service_reconstruction | 拒绝原因去空白并持久化；重建服务可读，禁止重新申请及撤回终态 |

覆盖申请管理的四个公开业务接口、会话撤销接口、可申请岗位查询接口，以及依赖的数据装载、用户校验、仓储、事务和审计。
IT08 使用 Barrier 同步起跑，不指定胜出者，也不声称验证了多进程或生产负载。

## 实际执行过程

1. 运行既有测试，53 项通过（`baseline-tests.txt`，0.190s）。
2. 将 UTC 时间输入装载模块并与真实业务读写串联，复现 LAB9-01。先提交两个失败测试和独立复现脚本（`e54a19d`），保留 `timezone-red.txt` 与 `reproduce-before.txt`。
3. Red 输出为 `Ran 2 tests; FAILED (failures=2, errors=1)`；两项方法未通过，failures/errors 是断言和异常计数。
4. 创建 GitHub Issue #1，记录环境、步骤、预期、实际、影响范围、原因和验收标准。
5. 在数据装载入口校验时区并统一转换，原两项回归通过；进一步扩充为上述 10 项真实集成测试。
6. 运行集成测试、全套回归、覆盖率、语法检查、差异检查和命令行演示，形成修复提交 `70d0c89`。
7. 将功能分支经 dev 集成至 main，更新 Issue 回归证据并以修复完成关闭；报告截图取自真实 GitHub Issue 页面。

## 缺陷与故障注入的区别

[Issue #1](https://github.com/hitbug-11/Software-Engineering/issues/1) 是原基线中实际存在的时间约定不一致。
初始化以 UTC 2026-12-08 01:00 开始，预期次日北京时间 09:00 截止，实际写成次日 01:00；
20 小时后原实现查询为空并返回 JOB_UNAVAILABLE，修复后返回 [1, 2] 和 pending。
修复只涉及 `bootstrap.py` 的输入校验和时间转换。完整条目正文见 `ISSUE_LAB9-01.md`。

IT07 的 `RAISE(ABORT, 'injected audit failure')` 是主动构造的测试条件，
用于核验真实审计写入失败时事务是否回滚，不计为第二个缺陷。数据库在每个测试结束清理，触发器不会进入运行数据库。
新集成测试首轮 10 项均通过，未再发现需要修改业务规则的问题。
原 53 项虽覆盖充分，却均以业务时区初始化，未组合 UTC 装载与后续读写，这是此次漏测原因。

## 实测结果

| 指标 | 仅本次 10 项集成测试 | 全套 63 项测试 |
| --- | --- | --- |
| 测试结果 | 全通过，0.045s | 全通过，0.286s |
| 语句覆盖 | 302/323，93.50% | 323/323，100.00% |
| 分支覆盖 | 45/64，70.31% | 63/64，98.44% |
| 综合覆盖 | 89.66% | 99.74% |

计时来自本次本机覆盖率采集运行，仅用于记录执行，不作为性能指标。
沿用实验八自定语句覆盖目标 90%，两种运行均达标；课题本身未规定百分比。
覆盖范围为 campus_jobs 包、排除 CLI `__main__.py`，未额外排除业务代码。
分母由实验八的 320 条语句/62 条分支增为 323/64，来自时区校验与转换。
全套唯一未覆盖分支仍为 database.py 异常发生时连接已不在事务中、无需再次回滚的保护分支（50→52）。
单独集成用例侧重模块组合，不重复穷举所有参数等价类，因此其分支覆盖低于含隔离单测和边界测试的全套结果。
原演示正常结束，成功审计 7 条、失败审计 4 条、外键违规 0 条。

## 复现命令

在项目根目录执行，避免覆盖实验八的覆盖率原始文件：

```bash
.venv/bin/python -m unittest tests.test_integration -v
.venv/bin/python -m docs.lab9.reproduce_timezone
COVERAGE_FILE=/tmp/campus-jobs-lab9.coverage .venv/bin/python -m coverage run -m unittest discover -s tests -v
COVERAGE_FILE=/tmp/campus-jobs-lab9.coverage .venv/bin/python -m coverage report
.venv/bin/python -m compileall -q campus_jobs tests
git diff --check
.venv/bin/python -m campus_jobs
```

若需重现修复前失败，在另一个克隆目录检出 e54a19d 后运行复现脚本（标准库即可）。
原始数据见本目录各 txt/json 文件；实验八归档结果未覆盖。

## 总结与范围

集成测试同时检查接口返回值、数据库最终状态和审计副作用，发现了单模块覆盖率没有暴露的输入约定差异。
固定时钟、临时数据库、可重现失败和修复后回归，使 Issue 能与代码及测试证据相互追溯。
测试对象是当前已实现的 Python 申请服务及协作者；未覆盖尚未实现的完整 Web 应用、密码登录及生产部署。
