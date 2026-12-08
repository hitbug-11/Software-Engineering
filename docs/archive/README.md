# 历史版本说明

以下为实验九结束时的说明。当前安装与运行方式见[项目首页](../../README.md)。

# 校园兼职信息管理平台

《软件工程实验》课程项目。沿用实验一建立的 Git 仓库。
实验六依据实验五详细设计，实现可独立运行的**申请管理核心模块**：
提交申请、撤回申请、招聘方录用或拒绝、按当前用户查询申请。
实验七通过两个独立本地克隆开展分角色协作，新增会话撤销与可申请岗位查询，
保留 `main`、`dev` 和两个 `feature/*` 分支以及真实的冲突解决合并提交。

## 快速运行

运行程序和 unittest 测试需要 Python 3.10 或以上，仅使用 Python 标准库。
实验八的覆盖率统计另需安装 requirements-dev.txt 中的测试工具。
本次验证环境为 macOS、Python 3.12.14。系统需具备 Asia/Shanghai 时区数据
（macOS 自带；缺少系统时区数据库的平台需补充 IANA 时区数据）。
在仓库根目录运行：

```bash
python3 -m campus_jobs
python3 -m unittest discover -s tests -v
python3 -m compileall -q campus_jobs tests
```

演示和测试均创建独立临时 SQLite 文件，结束时自动清理，不覆盖已有数据库。
演示岗位的截止时间按运行日期生成，不会因日期变化失效。
`hello.py` 保留实验一的入门程序。

## 文件与职责

| 文件 | 职责 |
| --- | --- |
| `campus_jobs/__main__.py` | 命令行演示入口 |
| `campus_jobs/applications.py` | 申请业务、权限、状态转换与事务编排 |
| `campus_jobs/users.py` | 服务端会话解析、账号与学生资料校验 |
| `campus_jobs/jobs.py` | 向申请模块提供岗位上下文 |
| `campus_jobs/repository.py` | 参数化 SQL、条件更新与审计记录 |
| `campus_jobs/database.py` | 连接管理、外键设置、提交与回滚 |
| `campus_jobs/models.py` | 不可变数据对象、枚举、业务异常 |
| `campus_jobs/bootstrap.py` | 依赖组装和虚构演示数据 |
| `campus_jobs/schema.sql` | 沿用实验五的五张表与约束 |
| `tests/test_applications.py` | 实验六的 21 项自动化测试，含边界和并发场景 |
| `tests/test_sessions.py` | 实验七新增的 3 项会话撤销测试 |
| `tests/test_jobs.py` | 实验七新增的 5 项岗位查询测试 |
| `tests/test_application_unit.py` | 实验八新增的 20 项依赖隔离单元测试 |
| `tests/test_integer_boundaries.py` | 实验八新增的 4 项整数边界与分页回归测试 |
| `tests/test_integration.py` | 实验九新增的 10 项真实模块交互、事务与时区回归测试 |

调用关系：入口 → ApplicationService → UserService / JobService → Repository → SQLite。
ApplicationService 同时通过 Repository 访问申请记录，通过 AuditRepository 写日志。
服务依赖由 `build_service` 显式注入；岗位模块不反向调用申请模块。
事务由最外层业务操作统一控制，仓储方法不自行提交。

## 接口与设计对应

Python 实现将设计文档中的驼峰命名转换为 `snake_case`，业务含义不变。

| 设计接口 | Python 接口 | 返回内容 |
| --- | --- | --- |
| submitApplication | `submit_application(token, job_id)` | 新建或恢复后的申请 |
| withdrawApplication | `withdraw_application(token, application_id)` | 撤回后的申请 |
| decideApplication | `decide_application(token, application_id, decision, reason=None)` | 处理后的申请 |
| queryApplications | `query_applications(token, limit=20, offset=0)` | 本人权限范围内的申请列表 |
| readJobContext | `JobService.read_job_context(job_id, tx)` | 岗位归属、状态、截止时间和人数 |

`decision` 只接受 `accept` 或 `reject`。异常以 `BusinessError.code` 给出稳定错误码，
成功返回不可变的 `Application` 数据对象。SQL 使用占位参数，不拼接客户端输入。

`token` 是服务端 `SessionStore` 保存的随机会话标识，不是客户端提供的用户 ID。
`issue_for_authenticated_user` **只供已完成身份验证的可信服务端代码调用**，不能直接
暴露为登录接口。演示在本地为虚构用户签发会话，密码字段使用不可登录的占位标记。
本实验不实现密码登录、HTTP 路由或页面，不能将演示入口视为已完成认证的网络服务。
每次受保护调用均从数据库重新检查账号启用状态、当前角色和资源归属。

## 业务规则和事务

- 学生资料完整、岗位为 `approved`、当前时间严格早于截止时间且录用人数未满时，
  才能提交。多个 `pending` 申请不预占名额。
- `(student_id, job_id)` 唯一。`pending`、`accepted` 不允许重复提交；
  `rejected` 不允许重新申请；`withdrawn` 可恢复为 `pending`，保留原 ID、
  更新提交时间并清空处理时间和原因。
- 学生仅能撤回自己的 `pending` 申请；重复撤回已撤回的记录幂等返回，
  以 `already_withdrawn` 记录审计详情。
- 招聘方仅处理本人岗位的 `pending` 申请。录用时再校验名额；
  拒绝原因去除首尾空白后为 1 至 500 字。名额已满仍可拒绝，
  岗位关闭或超过截止时间后仍可处理已有待处理申请。
- 写操作先执行 `BEGIN IMMEDIATE`，再读取状态与录用人数。
  `UPDATE ... WHERE status='pending'` 配合受影响行数检查防止覆盖旧状态。
  真实并发测试使用两个独立连接竞争最后一个名额，结果只能一人录用。
- 成功审计与业务更新在同一事务提交。业务失败先回滚，再开启独立事务记录失败。
  无有效会话时 `actor_id` 为空，日志不保存口令或会话令牌。
  若数据库本身不可写，失败审计可能无法持久化，此时输出日志告警并保持操作失败。
- 时间使用服务端时钟，统一为 Asia/Shanghai 的 `YYYY-MM-DD HH:MM:SS`。
  时钟可以注入，便于精确验证截止时间边界。

记录 ID 的有效范围为 `1..2**63-1`，分页 offset 的有效范围为 `0..2**63-1`；
越界、布尔值或错误类型统一返回 `INVALID_INPUT`，避免 SQLite 整数绑定溢出。

主要错误码：`NOT_AUTHENTICATED`、`ACCOUNT_DISABLED`、`FORBIDDEN`、
`PROFILE_INCOMPLETE`、`JOB_NOT_FOUND`、`APPLICATION_NOT_FOUND`、
`JOB_UNAVAILABLE`、`DUPLICATE_APPLICATION`、`REAPPLICATION_FORBIDDEN`、
`QUOTA_FULL`、`STATE_CONFLICT`、`INVALID_INPUT`、`INVALID_REASON`、`STORAGE_ERROR`。

## 验证结果

63 项自动化测试全部通过（实验六 21 项、实验七 8 项、实验八 24 项、实验九 10 项）；
统计单位为测试方法，subTest 参数子用例不重复计数。覆盖：

| 检查范围 | 关键断言 |
| --- | --- |
| 模块接口 | 实际调用用户与岗位服务接口 |
| 申请生命周期 | 提交、重复、撤回重试、原 ID 恢复、拒绝后禁重申 |
| 边界输入 | 岗位状态、截止前一秒/截止时刻、资料、ID、分页、拒绝原因长度 |
| 访问控制 | 无效会话、停用账号、角色改变、学生/招聘方归属和查询隔离 |
| 事务可靠性 | 注入成功日志写入故障后回滚业务；条件更新零行时报冲突 |
| 真实并发 | 两人竞争一个名额；撤回与录用竞争同一记录 |
| 数据约束 | 唯一键有效、外键检查无错误、初始化不覆盖既有数据库 |

演示输出如下（不同运行的临时目录与令牌不输出）：

```text
features: applications, session-revocation, available-jobs
submit: id=1, status=pending
duplicate: DUPLICATE_APPLICATION
withdraw: withdrawn
repeat withdraw: withdrawn
reapply: id=1, same_id=True
second pending: id=2, no quota reserved
other employer: FORBIDDEN
accept first: accepted
accept second: QUOTA_FULL
reject second: rejected
student one query: 1 record, accepted
available jobs after acceptance: [2]
revoke student session: True
revoked session: NOT_AUTHENTICATED
audit failure: 4
audit success: 7
foreign key violations: 0
Demo completed; temporary database removed on exit.
```

## 实验七协作与新增接口

协作规范见 [CONTRIBUTING.md](CONTRIBUTING.md)，实际分工、检查与冲突处理记录见
[COLLABORATION.md](COLLABORATION.md)。实验按开发角色 A、开发角色 B
及集成负责人三个角色划分工作，通过同一 GitHub 账号完成分支推送和集成发布。

- `SessionStore.revoke(token)` 撤销单个会话；首次成功返回 `True`，重复或无效令牌
  返回 `False`。后续业务请求无法使用该令牌，不影响同一用户的其他会话；
  不中断已经完成身份解析的在途操作。
- `JobService.list_available_jobs(tx, now, limit=20)` 返回已审核通过、截止时间未到、
  尚有录用名额的岗位上下文，按截止时间和 ID 排序。`now` 来自可信服务端且带时区，
  `limit` 为 1 至 100 的整数。查询结果是快照，不预留名额，提交申请时仍须再次校验。
- 两项新增能力已接入原命令行演示。查询未包含用户联系方式、口令等字段；
  数据库结构保持实验五版本不变。

## 编码规范与实现范围

采用四空格缩进，模块、函数和变量使用 `snake_case`，类使用 `CapWords`，
常量使用大写下划线。业务接口附类型标注，模块及公共接口使用文档字符串，
注释重点说明事务和权限约束。业务代码、数据访问和演示入口分离，导入模块不运行演示。
Python 源码行长不超过 79 字符；SQL 结构文件保留实验五原稿。

当前交付为申请管理模块及其所需的用户、岗位查询接口。完整 Flask 应用、
注册登录、岗位发布审核、管理员管理页面属于后续扩展范围。
SQLite 通过串行写事务保证此单机实验的一致性，不代表已完成生产环境部署或性能测试。

参考规范：[PEP 8](https://peps.python.org/pep-0008/)、
[PEP 257](https://peps.python.org/pep-0257/)、
[SQLite Transactions](https://www.sqlite.org/lang_transaction.html)。

## 实验八：单元测试与覆盖率

新增 20 项依赖隔离单元测试与 4 项数据库边界回归测试；修复超出 SQLite 有符号
64 位整数范围的 ID、offset 泄漏 `OverflowError` 且未记失败审计的问题。
测试先于修复提交，失败与通过的原始记录分别见
[Red 阶段](../lab8/tdd-red.txt)、[Green 阶段](../lab8/tdd-green.txt)。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m coverage run -m unittest discover -s tests -v
.venv/bin/python -m coverage report
.venv/bin/python -m coverage html
```

覆盖范围为 `campus_jobs` 包，排除命令行演示入口 `__main__.py`；未排除任何业务分支。
实验八归档结果中，320 条可执行语句全部覆盖，61/62 条分支覆盖（98.39%）；
coverage 文本表中的 `Cover` 为语句与分支的综合指标（99.74%），不是单独的语句覆盖率。
申请核心模块的 131 条语句与 40 条分支均已覆盖。
完整分析见 [实验八测试报告](../lab8/TEST_REPORT.md)，
汇总页面见 [测试结果与修复对照](../lab8/summary.html)；
`.venv/bin/python scripts/render_test_report.py` 可从已保存日志重新生成汇总页面。
HTML 覆盖率报告在本地 `docs/lab8/htmlcov/index.html`，可由上列命令重新生成。


## 实验九：集成测试与缺陷跟踪

新增 10 项集成测试，使用真实服务、仓储和临时 SQLite 数据库，覆盖数据装载、
岗位查询、申请生命周期、会话与权限、审计回滚、并发名额和跨连接持久化。
发现并修复 [LAB9-01 / Issue #1](https://github.com/hitbug-11/Software-Engineering/issues/1)：
UTC 数据装载未转换为北京时间，导致岗位提前 8 小时截止。现在入口先校验有效时区，
再转换为 Asia/Shanghai 后写入。无时区或错误类型的初始化时间在任何写入前被拒绝。

```bash
.venv/bin/python -m unittest tests.test_integration -v
.venv/bin/python -m docs.lab9.reproduce_timezone
COVERAGE_FILE=/tmp/campus-jobs-lab9.coverage .venv/bin/python -m coverage run -m unittest discover -s tests -v
COVERAGE_FILE=/tmp/campus-jobs-lab9.coverage .venv/bin/python -m coverage report
```

10 项集成测试与全套 63 项测试均通过。全套覆盖 323/323 条语句及 63/64 条分支，
综合覆盖率 99.74%；单独运行集成测试的语句覆盖为 302/323（93.50%）。
覆盖率范围与实验八相同，分母变化来自初始化时间校验和转换；实验八数据保留为历史结果。
完整用例映射、执行过程、故障注入与真实缺陷的区别见
[实验九测试报告](../lab9/TEST_REPORT.md)。本项目没有 HTTP/Web 接口，测试直接调用 Python 服务接口。
