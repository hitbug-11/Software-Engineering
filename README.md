# 校园职集 · Campus Jobs

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-08766b)](LICENSE)
[![Tests](https://github.com/hitbug-11/Software-Engineering/actions/workflows/tests.yml/badge.svg)](https://github.com/hitbug-11/Software-Engineering/actions/workflows/tests.yml)

面向校园兼职的本地 Web 应用。学生查找岗位并跟踪申请，招聘方发布岗位并处理投递，管理员审核信息和管理账号。采用 Flask、Jinja 与 SQLite，浏览器直接使用，无需单独安装数据库服务或构建前端。

[使用指南](docs/guide.md) · [需求](docs/requirements.md) · [架构与接口](docs/design/README.md) · [1.4.0 测试与截图](docs/v1.4/README.md) · [参与开发](CONTRIBUTING.md)

![学生岗位大厅](docs/images/v1.4/jobs.png)

[登录页](docs/images/v1.4/login.png) · [手机岗位大厅](docs/images/v1.4/mobile.png) · [管理员审核](docs/images/v1.4/review.png) · [申请结果](docs/images/v1.4/result.png)

## 快速体验

使用 Python 3.10 或以上版本。在仓库根目录执行以下命令。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
campus-jobs demo
```

Windows PowerShell 用 `.venv\Scripts\Activate.ps1` 激活环境。打开 [本机首页](http://127.0.0.1:5050/)，使用本次启动时终端显示的临时密码登录。每次启动 demo 都会重建演示数据并生成新密码。演示结束按 Ctrl+C，临时数据随服务退出清理。

| 用户名 | 角色 | 建议体验 |
| --- | --- | --- |
| employer | 招聘方 | 提交岗位、查看驳回原因、处理申请 |
| admin | 管理员 | 审核岗位、关闭岗位、停用账号、审核申诉、查看日志 |
| student | 学生 | 仅看可申请岗位、按截止时间排序、投递、撤回、查看录用结果 |

点击右上角的账号编辑[个人资料](docs/guide.md#个人资料)。姓名必填，手机号和电子邮箱至少填写一项。学校、单位等其他信息选填。

账号被停用后，输入原用户名和正确密码，点击“立即申诉”。管理员可在“申诉审核”决定是否恢复账号。详见[申诉操作与验收](docs/appeals.md)。

## 保存自己的数据

```bash
campus-jobs init --admin manager
campus-jobs serve
```

首次初始化时按提示设置管理员密码。后续只需运行 serve。学生和招聘方在登录页注册。数据库默认保存在当前目录的 `instance/`。备份恢复、切换端口和课堂演示步骤见[操作指南](docs/guide.md)。

## 开发与验证

```bash
python -m pip install -e '.[dev]'
python -m unittest discover -s tests -v
python -m build
```

| 路径 | 内容 |
| --- | --- |
| campus_jobs/ | 服务、数据库结构、Web 路由和命令行 |
| campus_jobs/templates/、static/ | 页面模板、样式和图形资源 |
| tests/ | 单元、集成、HTTP 与命令行测试 |
| scripts/ | 浏览器验收、性能测量和历史报告生成 |
| docs/ | [文档索引](docs/README.md)、设计源文件、验收记录与历史资料 |
| .github/ | 自动检查、问题与合并请求模板 |

本版本面向单机教学和开发，使用进程内会话和本地 HTTP。重启后需重新登录。公网部署、支付、即时通信与校级身份认证不在当前范围。历史命令行演示仍可通过 `python -m campus_jobs` 运行。

## 许可与反馈

项目使用 [MIT 许可证](LICENSE)。提交问题前请查看[贡献指南](CONTRIBUTING.md)和[安全说明](SECURITY.md)。版本变化见[更新记录](CHANGELOG.md)。
