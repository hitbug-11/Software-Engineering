# 1.3.0 个人资料验收

在 macOS、Python 3.12.14、Flask 3.1.3、SQLite 3.53.1 环境下，以虚构账户和独立临时数据库复测。

[学生资料](../images/v1.3/student-profile.png) · [手机布局](../images/v1.3/student-mobile.png) · [招聘方资料](../images/v1.3/employer-profile.png) · [管理员资料](../images/v1.3/admin-profile.png)

## TC-16 资料填写与使用

| 场景 | 结果 |
| --- | --- |
| 只填写姓名和手机号，刷新页面后再改成姓名和邮箱 | 两种方式都可保存，清空的旧值不会再次出现 |
| 同时填写手机号和邮箱 | 两者分别保存，只有该岗位的招聘方可在申请处理页看到学生填写的联系方式 |
| 手机号与邮箱均留空，或其中一项格式错误 | 表单提示修正，保留已输入的字段，数据库中原资料不变 |
| 填写学生的学校、院系、专业和年级 | 重新打开资料页仍可查看。招聘方的申请列表未显示这些字段 |
| 招聘方分别填写联系人姓名和单位名称 | 大厅只显示单位，未填单位时显示用户名。管理员审核页可查看联系人及联系方式 |
| 旧库升级、重启与恢复 | 识别旧手机和邮箱。无法分类的原联系方式保留。重复启动未重复写入字段，已保存的扩展资料可随快照恢复 |

[自动化测试](tests.txt)共 94 项通过。[Python 综合覆盖率](coverage.txt)为 97.18%。[浏览器记录](browser.txt)覆盖 Chrome 和 Playwright WebKit 的表单、岗位、录用和申诉流程。Chrome 另测 15 个页面、7 种视口宽度，共 105 组。未单独验证原生 Safari 或真实手机。

[本机性能复测](benchmark.txt)沿用 1,000 条岗位和 3,000 条申请。10 个客户端发起的 20 次查询与 20 次提交均达到课程时间要求。计时包含重定向，不含页面绘制。

复测可在安装开发依赖和 Playwright 的环境下运行 `python -m unittest discover -s tests -v`、`python scripts/accept_browser.py` 和 `python scripts/benchmark.py`。浏览器脚本使用本机 Chrome 与 Playwright WebKit，并更新 `docs/images/v1.3/` 目录。
