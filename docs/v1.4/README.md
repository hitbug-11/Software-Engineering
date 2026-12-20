# v1.4.0 验收记录

本次发布复测于 2026 年 12 月 20 日在 macOS 上完成。环境为 Python 3.12.14、Flask 3.1.3、SQLite 3.53.1 和 coverage.py 7.18.0。测试使用独立临时数据库和虚构用户。

[版本下载](https://github.com/hitbug-11/Software-Engineering/releases/tag/v1.4.0) · [变更记录](../../CHANGELOG.md) · [使用指南](../guide.md) · [验收条件](../requirements.md)

## 核心业务

| 检查场景 | 实际结果 | 对应测试 |
| --- | --- | --- |
| 岗位重新送审，管理员仍在旧页面操作 | 旧版本审核被拦截，重新核对后可通过 | [Web 测试](../../tests/test_web.py) |
| 学生撤回后再次投递 | 保留申请编号，提交时间更新，状态回到待处理 | [申请管理](../../tests/test_applications.py) |
| 两个独立连接争夺最后一个名额 | 一方录用成功，另一方收到 `QUOTA_FULL`，没有超额 | [IT08](../../tests/test_integration.py) |
| 写入成功审计时注入故障 | 录用回滚，失败日志保留，解除故障后重试成功 | [IT07](../../tests/test_integration.py) |
| 账号停用、申诉、驳回、补充说明后恢复 | 重新登录可查看原录用结果，已关闭岗位不会自行重开 | [申诉测试](../../tests/test_appeals.py) |
| 旧库升级与快照恢复 | 保留原有业务记录，恢复后可查询备份时的状态 | [命令行](../../tests/test_cli.py)与 [Web 测试](../../tests/test_web.py) |

## 测试与覆盖率

[94 项测试](tests.txt)全部通过。按[覆盖率配置](../../.coveragerc)统计 `campus_jobs`，排除历史命令行演示入口 `__main__.py`。模板、CSS 和 JavaScript 由浏览器单独验证。详见[逐文件报告](coverage.txt)。

| 指标 | 已覆盖 / 总数 | 覆盖率 |
| --- | --- | --- |
| 可执行语句 | 912 / 933 | 97.75% |
| 分支 | 226 / 238 | 94.96% |
| 语句与分支合计 | 1,138 / 1,171 | 97.18% |

## 页面与动效

[登录页](../images/v1.4/login.png) · [岗位大厅](../images/v1.4/jobs.png) · [手机大厅](../images/v1.4/mobile.png) · [审核详情](../images/v1.4/review.png) · [录用结果](../images/v1.4/result.png)

[学生资料](../images/v1.4/student-profile.png) · [手机资料页](../images/v1.4/student-mobile.png) · [招聘方资料](../images/v1.4/employer-profile.png) · [管理员资料](../images/v1.4/admin-profile.png)

Chrome 159 和 Playwright WebKit 27.2 均完成了资料修改、发布、审核、筛选、投递、撤回、重投、录用、审计和申诉恢复流程。两种引擎都验证了动效开关、偏好保存及系统“减少动态效果”设置。截图在 Chrome 中暂停动画后采集。

Chrome 额外核对 15 个页面在 320、360、390、430、768、1024 和 1390 像素宽度下的布局。105 组均无整页横向溢出。视口模拟不能替代实体手机测试，原生 Safari 未单独验证。详见[浏览器日志](browser.txt)。

## 本机 HTTP 性能

预置 1,000 个岗位和 3,000 条申请。10 个独立客户端各完成两轮按编号查询和投递，最终有 3,020 条申请。每类操作的验收条件为 20 次中至少 19 次在规定时间内完成。

| 操作 | 时间要求 | 达标数 | P95 |
| --- | --- | --- | --- |
| 查询岗位 | 2 秒内 | 20 / 20 | 13.8 毫秒 |
| 提交申请 | 3 秒内 | 20 / 20 | 134.2 毫秒 |

[原始数据](benchmark.txt)包含本机 HTTP 响应和重定向耗时，不包含页面绘制。P95 取每组 20 个样本升序排列后的第 19 个值。结果仅适用于上述单机环境和数据规模。

## 如何复测

在仓库根目录激活虚拟环境，先运行以下命令。

```bash
python -m pip install -e '.[dev]'
python -m coverage run -m unittest discover -s tests -v
python -m coverage report
python scripts/benchmark.py
```

浏览器验收还需要本机 Google Chrome 和 Playwright 的 WebKit。脚本会在本机随机端口启动服务并更新 `docs/images/v1.4/` 的截图。若想保留原图，请在单独的源码副本运行。

```bash
python -m pip install playwright
python -m playwright install webkit
python scripts/accept_browser.py
```
