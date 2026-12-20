# 校园职集 · Campus Jobs

[![版本 1.4.0](https://img.shields.io/badge/release-v1.4.0-006d60)](https://github.com/hitbug-11/Software-Engineering/releases/tag/v1.4.0)
[![Python 3.10 及以上](https://img.shields.io/badge/Python-3.10%2B-3776AB)](pyproject.toml)
[![主分支测试](https://github.com/hitbug-11/Software-Engineering/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/hitbug-11/Software-Engineering/actions/workflows/tests.yml)
[![MIT 许可证](https://img.shields.io/badge/license-MIT-006d60)](LICENSE)

校园职集是一个可在本机运行的校园兼职信息管理平台。招聘方发布岗位，管理员审核，学生筛选并投递，三方可以跟踪从送审到录用的全过程。系统采用 Flask、Jinja 和 SQLite，无需额外安装数据库服务或前端构建工具。

**[下载 v1.4.0](https://github.com/hitbug-11/Software-Engineering/releases/tag/v1.4.0)** · [使用指南](docs/guide.md) · [系统设计](docs/design/README.md) · [测试与截图](docs/v1.4/README.md) · [版本记录](CHANGELOG.md)

![学生端岗位大厅，可按标题、地点和计薪方式筛选，并查看剩余名额](docs/images/v1.4/jobs.png)

[登录页](docs/images/v1.4/login.png) · [手机端大厅](docs/images/v1.4/mobile.png) · [管理员审核](docs/images/v1.4/review.png) · [录用结果](docs/images/v1.4/result.png)

## 快速开始

需要 Python 3.10 或更高版本。建议在新目录中创建虚拟环境，以下命令安装指定版本及其依赖。

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install https://github.com/hitbug-11/Software-Engineering/releases/download/v1.4.0/campus_jobs_local-1.4.0-py3-none-any.whl
campus-jobs demo
```

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install https://github.com/hitbug-11/Software-Engineering/releases/download/v1.4.0/campus_jobs_local-1.4.0-py3-none-any.whl
.\.venv\Scripts\campus-jobs.exe demo
```

打开 [http://127.0.0.1:5050](http://127.0.0.1:5050)，使用终端本次显示的随机密码登录。按 Ctrl+C 停止服务。若从源码运行，请在仓库根目录的虚拟环境中执行 `python -m pip install .`，然后启动服务。

| 登录账号 | 身份 | 可以尝试的操作 |
| --- | --- | --- |
| `employer` | 招聘方 | 发布一个只招 1 人的岗位，保存岗位编号，查看审核反馈、处理投递 |
| `admin` | 管理员 | 审核该岗位，查看操作日志，处理账号停用和申诉 |
| `student` | 学生 | 在岗位大厅按编号查找，投递、撤回、重投，查看录用结果 |

**需要保留账号和投递记录？** `demo` 每次启动都会生成新的密码和数据。长期使用请执行下面的命令。初始化只需一次，之后从同一目录执行 `campus-jobs serve` 即可。Windows 用户可将命令名替换为 `.\.venv\Scripts\campus-jobs.exe`。

```bash
campus-jobs init --admin manager
campus-jobs serve
```

初始化时设置管理员密码，学生和招聘方在网站注册。数据库默认保存在当前目录的 `instance/campus.sqlite3`。升级前请先阅读[备份、升级与恢复说明](docs/guide.md#持久化与恢复)。

## 业务规则

- **审核内容有变时重新核对。** 招聘方改动时薪、时间等信息后，管理员从旧页面提交的审核会被拦截。服务端在写事务中核对岗位状态与内容摘要。
- **同一学生向同一岗位只提交一份申请。** 撤回后可以按原编号重投。系统重新检查截止时间和名额，更新提交时间，保留操作日志。
- **录用时才占用名额。** 两个请求争夺最后一个名额时，系统在取得 SQLite 写锁后复核余量。成功审计与录用一起提交，审计写入失败时回滚录用。
- **停用后可以申诉。** 用户核验身份后查看原因和进度，管理员可以恢复账号或说明驳回理由。[查看申诉流程](docs/appeals.md)

## 验证与开发

v1.4.0 的本机回归通过 **94 项自动化测试**。Python 包语句与分支综合覆盖率为 **97.18%**。Chrome 和 Playwright WebKit 均已走通主要业务流程，Chrome 的 15 个页面在 7 种视口宽度下均无整页横向溢出。查看[验证方法、原始日志和适用范围](docs/v1.4/README.md)。

| 目录 | 内容 |
| --- | --- |
| [campus_jobs/](campus_jobs/) | Web 路由、业务服务、SQLite 表结构、页面模板与静态资源 |
| [tests/](tests/) | 单元、集成、HTTP 与命令行测试 |
| [scripts/](scripts/) | 浏览器验收与本机性能测试脚本 |
| [docs/](docs/README.md) | 使用指南、需求、设计源图、版本验收与课程记录 |
| [.github/](.github/) | 自动检查工作流、Issue 和 Pull Request 模板 |

在源码根目录激活虚拟环境后运行以下命令。完整流程见[贡献指南](CONTRIBUTING.md)。

```bash
python -m pip install -e '.[dev]'
python -m unittest discover -s tests -v
```

## 使用范围与许可

当前版本适合本机教学与开发，使用本地 HTTP 和进程内会话。重启后需要重新登录。请勿直接作为公网服务部署，数据库和备份请保存在受限目录。

采用 [MIT 许可证](LICENSE)。[反馈问题](https://github.com/hitbug-11/Software-Engineering/issues/new/choose) · [安全说明](SECURITY.md) · [参与开发](CONTRIBUTING.md)
