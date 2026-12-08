# 团队协作规范

本项目由陈浩佳个人完成。实验七采用两个独立本地克隆，模拟开发者 A、开发者 B
及集成负责人的协作流程；使用同一真实 GitHub 账号推送。
Git 作者名中的 `Simulated` 明确标记模拟角色，不代表真实团队成员或独立账号审核。

## 角色与分支

| 角色 | 工作内容 | 分支 |
| --- | --- | --- |
| Simulated Developer A | 用户模块：撤销会话及失效验证 | `feature/user-session` |
| Simulated Developer B | 岗位模块：可申请岗位查询及过滤验证 | `feature/job-query` |
| 集成负责人 | 检查差异、运行测试、处理冲突、集成发布 | `dev`、`main` |

`main` 沿用原仓库的稳定分支名称，对应实验要求中的 `master` 职责；
`dev` 用于集成；`feature/*` 从同一个已同步的 `dev` 提交创建。
功能分支通过检查后使用 `git merge --no-ff` 合入 `dev`，保留双父合并提交。
集成验证通过后，再以相同方式将 `dev` 合入 `main`。
本次保留远程功能分支作为实验记录，不删除已有历史，不强制推送。

## 提交与同步

1. 开始工作前执行 `git status` 和 `git fetch origin`，确认工作区状态及最新分支。
2. 每完成一个可独立说明和验证的小功能即提交；每次工作结束前推送已验证的提交。
   不按固定分钟数堆积空提交，不将无关修改混在一个提交中。
3. 提交信息采用 `类型(模块): 具体变化`，例如
   `feat(users): support session revocation`、`test(jobs): cover quota filtering`。
4. 功能提交包含必要测试和文档说明；提交前检查 `git diff --check`，
   运行相关测试及语法检查。缓存、临时数据库、会话令牌和口令不得提交。
5. 更新共享分支前先获取远程变化；如远程推进，先集成并重新验证，再推送，禁止强推覆盖。

## 代码检查与合并

模拟由另一开发角色检查命名、接口职责、权限边界、参数化 SQL、异常行为及测试断言，
集成负责人记录具体检查项与结果。模拟角色检查属于个人自查，不标记为真实独立评审。
真实多人协作时，应通过 Pull Request 由另一位实际成员检查后合并。
此规范不等于已开启 GitHub 分支保护或强制审批规则。

每次合并后执行：

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall -q campus_jobs tests
python3 -m campus_jobs
git diff --check
```

## 冲突处理

发现冲突后先查看 `git status` 与 `git diff --cc`，对照共同祖先、当前分支和待合并分支，
理解两侧修改目的。按业务含义整合内容，不机械选择 `ours` 或 `theirs`。
清除冲突标记后运行相关测试与完整回归，再 `git add` 并创建合并提交。
合并提交说明冲突文件及保留的行为；检查 `git ls-files -u` 无未合并条目。
若无法确定正确结果，可用 `git merge --abort` 返回合并前状态，再协调方案。

参考：[Git merge 文档](https://git-scm.com/docs/git-merge)、
[Pro Git 分支与合并](https://git-scm.com/book/en/v2/Git-Branching-Basic-Branching-and-Merging)。
