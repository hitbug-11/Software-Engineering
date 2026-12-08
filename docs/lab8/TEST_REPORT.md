# 实验八：单元测试报告

测试日期：2026-12-08（Asia/Shanghai）。对象：校园兼职信息管理平台的申请核心模块及其依赖。
测试环境：macOS、Python 3.12.14、unittest、unittest.mock、coverage.py 7.18.0、SQLite。

## 目标与范围

依据课程《10 软件测试基础》第 26 页的单元测试定义、第 52—53 页的语句/分支覆盖，
以及第 70 页起的等价类与边界值方法设计用例。课程模板未给出数值门槛，
本次自定核心业务语句覆盖率不低于 90%，并同时报告分支覆盖率。
覆盖统计包含 campus_jobs 下的业务、持久化、模型、依赖组装代码，
仅排除单独运行的命令行演示入口 __main__.py，不把测试代码纳入分母。

## 测试分层与设计

实际执行顺序、测试数据准备及问题定位过程见 [TEST_WORKFLOW.md](TEST_WORKFLOW.md)，
其中附有使用本机 draw.io 绘制的[测试流程图](test-workflow.drawio)。

- 既有测试 29 项：保留实验六的 21 项与实验七的 8 项，包括真实 SQLite 事务、权限、
  状态转换、并发竞争与会话/岗位接口测试。不能把其中的数据库集成检查都称为隔离单元测试。
- 新增隔离单元测试 20 项：使用 create_autospec 注入用户、岗位、仓储、审计和事务依赖，
  固定时钟；验证输出、错误码、依赖调用参数以及“拒绝后不得写入”等副作用。
  不连接 SQLite，不创建数据库文件。Mock 只隔离协作者，不替换被测业务逻辑。
- 新增边界回归 4 项：通过真实临时 SQLite 文件验证输入校验、数据库整数上限和失败审计。
  各测试独立创建并清理数据库；子用例 subTest 不额外计入 53 项方法总数。

| 编号 | 场景/输入 | 预期结果 | 对应新增测试方法 |
| --- | --- | --- | --- |
| U01 | 合法学生、已审核岗位、有剩余名额 | 新建 pending，成功审计与参数正确 | test_submit_creates_pending_and_success_audit |
| U02 | 已有 pending/accepted/rejected | 分别返回重复申请/禁止重申，禁止新建 | test_existing_nonwithdrawn_application_blocks_creation |
| U03 | 原申请 withdrawn | 保留原 ID 恢复；条件更新失败则冲突 | test_withdrawn_application_restores_original_id；test_lost_restore_race_has_no_success_audit |
| U04 | closed、截止时刻、满额岗位 | JOB_UNAVAILABLE 或 QUOTA_FULL，无新记录 | test_unavailable_or_deadline_job_does_not_create；test_full_quota_blocks_submission |
| U05 | 首次撤回/重复撤回 | 仅首次更新；重复操作幂等 | test_withdraw_pending_transitions_once；test_repeated_withdrawal_does_not_rewrite_state |
| U06 | 招聘方录用、有名额/满额 | accepted / QUOTA_FULL | test_owner_can_accept_with_remaining_quota；test_full_quota_blocks_acceptance |
| U07 | 去空白后拒绝原因 0、1、500、501 字和错误类型 | 1、500 合法，其余 INVALID_REASON；拒绝不读取录用名额 | test_rejection_reason_valid_boundaries_are_trimmed；test_invalid_rejection_reasons_never_update |
| U08 | 管理员查询；学生分页查询 | 拒绝管理员；学生身份和 limit/offset 原样传给过滤接口 | test_admin_cannot_query_application_interface；test_query_forwards_actor_and_pagination |
| U09 | 数据写入异常；失败审计也异常；会话对应用户被删除 | STORAGE_ERROR；保留原拒绝并告警；匿名失败审计 | test_storage_failure_maps_to_stable_business_error；test_failure_audit_error_preserves_original_rejection；test_deleted_user_is_logged_with_anonymous_actor |
| U10 | UTC 时钟、无时区时钟、默认时钟 | UTC 正确换算；拒绝无时区配置；默认值带业务时区 | test_utc_clock_normalizes_before_persistence；test_naive_clock_is_a_configuration_error；test_default_business_clock_is_timezone_aware |
| B01 | ID=2**63，提交/撤回/处理接口 | INVALID_INPUT，无业务写入，三次失败审计 | test_id_above_sqlite_max_is_rejected |
| B02 | offset=2**63 | INVALID_INPUT，无 OverflowError 泄漏 | test_offset_above_sqlite_max_is_rejected |
| B03 | ID、offset=2**63-1 | ID 可绑定但查无记录；分页返回空列表 | test_sqlite_max_remains_a_valid_boundary |
| B04 | limit=1/100/0/101/True；offset=0/-1/True/字符串 | 仅合法边界通过，其余 INVALID_INPUT | test_pagination_lower_and_upper_limits |

## TDD 与缺陷修复

缺陷 LAB8-01：仅检查 ID 为正整数、offset 为非负整数，遗漏 SQLite INTEGER 的有符号
64 位上界。Python 整数可超过该范围，传入 2**63 后 SQLite 绑定参数抛出 OverflowError。
该错误不是 sqlite3.Error，不会进入原有业务异常转换及失败审计路径。

1. Red：先新增 tests/test_integer_boundaries.py，提交 5ee7eb4。4 个测试方法中 2 个未通过；
   三个 ID 子场景及一个 offset 场景均抛出 OverflowError，同时失败审计数量断言失败。
   unittest 原始汇总为 `FAILED (failures=1, errors=4)`，不是“5 个测试方法失败”。
2. Green：新增 SQLITE_INTEGER_MAX = 2**63 - 1；ID 限制为 1 到该上界，offset 限制为
   0 到该上界，同时保留严格 int 类型检查。业务入口在执行 SQL 前抛出 INVALID_INPUT，
   复用已有失败审计机制。没有扩大捕获为 Exception，也没有改变数据库结构。
3. Refactor/回归：复用统一整数常量与 ID 校验，保留边界方法，运行全套 53 项测试、
   语法编译检查与命令行演示。4 项边界回归均通过，原有申请和协作功能继续正常。

原始记录：[修复前](tdd-red.txt)、[修复后](tdd-green.txt)、[完整测试](tests.txt)。
Red 阶段不是故意修改正确代码来制造失败；缺陷存在于实验七基线代码中。

## 覆盖率与结果

| 指标 | 既有 29 项测试基线 | 修复并扩充后的 53 项测试 |
| --- | --- | --- |
| 可执行语句 | 314/319（98.43%） | 320/320（100.00%） |
| 分支 | 59/62（95.16%） | 61/62（98.39%） |
| coverage 综合 Cover | 97.90% | 99.74% |
| 申请模块语句/分支 | 125/130；38/40 | 131/131；40/40 |
| 本轮自动化结果 | 29 项通过 | 53 项通过 |

计数来自 coverage JSON，修复后增加一条常量定义，因此语句总数从 319 变为 320。
报告的 100% 是所列范围的语句覆盖率，不是所有路径或所有业务输入覆盖率。
唯一未覆盖分支为 database.py 的事务异常处理中连接已经不在事务内、无需再次回滚的
路径（50→52）。常规提交、异常回滚、审计失败回滚及并发场景已有验证；未为凑满分支
删除或排除该保护分支。HTML 可逐文件查看红/黄标记。

本次结果达到自定 90% 语句覆盖目标。基线已有 98.43% 语句覆盖，仍存在整数上界缺陷，
说明覆盖率只能说明哪些代码执行过；等价类、边界值、输出及副作用断言同样重要。
Mock 测试不能证明真实事务与 SQL 正确，因此继续保留数据库和并发回归。

完整覆盖数据：[基线](baseline-coverage.json)、[最终](coverage.json)、[文本表](coverage.txt)。
演示输出：[demo.txt](demo.txt)。HTML 通过 `.venv/bin/python -m coverage html` 本地生成。

## 复现

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m unittest tests.test_integer_boundaries -v
.venv/bin/python -m coverage run -m unittest discover -s tests -v
.venv/bin/python -m coverage report
.venv/bin/python -m coverage json -o docs/lab8/coverage.json
.venv/bin/python -m coverage html
.venv/bin/python -m compileall -q campus_jobs tests
.venv/bin/python -m campus_jobs
```

如需复现原始缺陷，可在独立克隆中检出 5ee7eb4 后执行边界测试；
该提交故意保留当时尚未修复的缺陷，以记录测试先行的开发过程，稳定分支包含修复。

结果汇总页面：[summary.html](summary.html)，由真实日志与覆盖率数据生成；
`scripts/render_test_report.py` 仅渲染已有记录，不替代重新执行测试。
浏览器实际页面截图保存在 screenshots/，其中覆盖率截图为 coverage 工具原生报告。
