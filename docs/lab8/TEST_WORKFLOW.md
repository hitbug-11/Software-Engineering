# 实验八实际测试流程

![实际测试流程](test-workflow.png)

流程图使用本机 draw.io 导出，可编辑源文件：[test-workflow.drawio](test-workflow.drawio)。

## 1. 准备环境并建立基线。

在 project 根目录检查工作区与原有测试文件，使用独立 .venv 环境和 requirements-dev.txt 中固定版本的 coverage.py。先运行实验七代码已有的 29 项测试，结果全部通过；再记录 314/319 条语句、59/62 条分支的基线数据，分别保存于 baseline-tests.txt 与 baseline-coverage.json。这样可以区分本次新增检查发现的问题与原有功能是否退化。

## 2. 先构造边界用例。

在 tests/test_integer_boundaries.py 的 setUp 中，为每个方法新建临时 boundary.db，初始化表结构并装入测试数据；建立学生 1、招聘方 3 的有效会话，将业务时钟固定为 2026-12-08 09:00（业务时区）。这样输入非法 ID 时不会先被登录或权限校验拦截，也不会因真实日期变化导致岗位过期。使用结束后由 addCleanup 清理临时目录。

## 3. 运行新用例并记录失败。

分别将 2**63 传入提交、撤回、处理接口的记录 ID，以及查询接口的 offset；预期均抛出 BusinessError，错误码为 INVALID_INPUT。另检查申请表仍为空、三次非法 ID 操作产生三条失败审计。实际运行时出现整数溢出和审计数量不符，完整保留在 tdd-red.txt；先提交测试，再修改业务代码。

## 4. 定位、修复并重跑相同用例。

沿异常栈从公开业务接口追踪到 repository.py 的 tx.execute，确认缺陷是输入校验缺少数据库整数上界。在 applications.py 增加统一上限后，重新运行同一组 4 项边界测试，不改变预期断言。结果全部通过，并验证 2**63-1 仍能被正常绑定，防止修复时把合法边界一并拒绝。具体失败现象和修复依据见第四部分。

## 5. 扩充隔离测试。

在 tests/test_application_unit.py 中按“准备条件—调用真实方法—核对结果”组织 20 项用例。以正常提交为例：Mock 返回合法学生、已审核岗位、尚有名额、无历史申请；调用真实 submit_application 后，检查返回 pending 申请，并核对 create_application 与 audit.record 各被调用一次且参数正确。满额场景则将已录用人数设为 1，断言 QUOTA_FULL，且 create_application 未被调用。

## 6. 全量回归并核对覆盖数据。

将新增 24 项与原有 29 项一起运行，得到 53 项全部通过。除查看 OK 外，还核对错误码、状态与审计断言；执行 compileall、git diff --check 和命令行演示，确认重复申请被拒绝、撤回后原 ID 恢复、满额录用被拒绝、失效会话被拦截，最终 foreign key violations 为 0。随后生成文本、JSON 和 HTML 覆盖率结果，保存原始日志及覆盖数据，并通过 Git 保留测试先行与修复提交。

## 原始问题证据

缺陷 LAB8-01：公开接口对 2**63 输入泄漏 OverflowError；三次非法 ID 操作的失败审计预期为 3，实际为 0。原始日志见 [tdd-red.txt](tdd-red.txt)。修复范围为整数上界校验；相同四项边界测试通过，见 [tdd-green.txt](tdd-green.txt)。

完整用例映射、统计范围与结果分析见 [TEST_REPORT.md](TEST_REPORT.md)。本记录整理既有实际运行过程，不代表另一次测试运行。
