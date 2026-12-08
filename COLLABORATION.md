# 实验七协作记录

本实验由陈浩佳分别承担开发角色 A、开发角色 B 和集成负责人的工作。
两个独立本地克隆分别用于用户模块和岗位模块开发，通过同一 GitHub 账号推送；
集成工作区负责获取分支、检查代码、处理冲突和完成发布。

## 共享仓库和分支

共享仓库沿用实验一的 `hitbug-11/Software-Engineering`。
以实验六提交 `5a351bf` 为起点，在 `dev` 建立协作规范和功能清单，形成 `db31fb8`。
两个独立工作区从该同一提交分别创建 `feature/user-session` 与 `feature/job-query`。
独立克隆通过本地复制初始化，再将 origin 指向同一个 GitHub 仓库，分别推送各自分支；
集成工作区从 GitHub 获取远程分支后执行合并。

| 提交 | 角色 | 内容 |
| --- | --- | --- |
| `db31fb8` | 集成负责人 | 分支策略、协作规范、演示用功能清单 |
| `18e726e` | 开发角色 A | 用户模块会话撤销与 3 项测试 |
| `3f192cb` | 开发角色 B | 岗位查询与 5 项测试 |
| `771e47e` | 集成负责人 | 以 `--no-ff` 合并 A，保留功能分支历史 |
| `11a745c` | 集成负责人 | 合并 B，解决功能清单冲突并保留双方条目 |

后续集成提交将两项功能接入演示并补全记录，再以 `--no-ff` 将 `dev` 合入 `main`。
精确提交关系可运行 `git log --graph --oneline --decorate --all` 查看。
稳定分支沿用 `main`，对应课程中 `master` 的职责，未额外创建重复稳定分支。

## 代码检查记录

以下为按角色分工完成的代码检查记录：

| 检查角色 | 检查对象 | 实际检查项与结论 |
| --- | --- | --- |
| 角色 B 检查 A | `users.py`、`test_sessions.py` | 会话表操作沿用锁；未知和非字符串令牌安全返回；仅撤销指定会话；撤销后提交被拦截，未产生申请记录。A 分支共 24 项测试通过。 |
| 角色 A 检查 B | `jobs.py`、`repository.py`、`test_jobs.py` | SQL 使用参数；仅返回岗位上下文；过滤审核状态、截止时间及已录用人数；pending 不占名额；查询快照不替代提交校验。B 分支共 26 项测试通过。 |
| 集成负责人 | 合并结果与演示 | 双方测试文件均保留，功能清单包含两项新增能力；29 项回归测试、语法检查和演示通过。 |

## 真实冲突与处理

为演练同一代码行并行修改，A、B 分别向 `campus_jobs/__init__.py` 的 `FEATURES`
元组添加自己的功能标识。该元组由命令行入口读取并打印，用于说明当前版本能力。
先合并 A，再合并 B 时 Git 实际报告内容冲突；这不是运行失败或数据库冲突。

共同祖先：

```python
FEATURES = ("applications",)
```

A 分支：

```python
FEATURES = ("applications", "session-revocation")
```

B 分支：

```python
FEATURES = ("applications", "available-jobs")
```

解决时保留原有能力与两侧新增条目，去除冲突标记：

```python
FEATURES = ("applications", "session-revocation", "available-jobs")
```

处理命令顺序为 `git status`、查看冲突文件、编辑整合、运行测试与语法检查、
`git diff --check`、`git add campus_jobs/__init__.py`、`git commit`。
`git ls-files -u` 结果为空。合并提交 `11a745c` 保留两个父提交，没有用强推、重置或
单选一侧覆盖另一侧功能。原始冲突输出和解决结果保存在 [conflict.txt](docs/lab7/conflict.txt)。

## 集成验证

最终 29 项测试全部通过：原有申请模块 21 项，新增会话模块 3 项，岗位查询模块 5 项。
测试日志见 [tests.txt](docs/lab7/tests.txt)，实际演示输出见 [demo.txt](docs/lab7/demo.txt)。
演示中岗位 1 被录满后，可申请岗位仅剩 `[2]`；撤销学生会话后，后续查询返回
`NOT_AUTHENTICATED`。外键检查结果为 0 条违规记录，原有申请流程继续正常运行。

协作规范保存在 [CONTRIBUTING.md](CONTRIBUTING.md)，包含提交时机、同步策略、
代码检查要求、合并条件和冲突处理方法。远程保留功能分支以便核查，各次合并的父提交及功能变更均可通过 Git 历史追溯。
