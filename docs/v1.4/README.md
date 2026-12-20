# 1.4.0 页面动效与界面验收

[登录页](../images/v1.4/login.png) · [岗位大厅](../images/v1.4/jobs.png) · [手机岗位大厅](../images/v1.4/mobile.png) · [审核详情](../images/v1.4/review.png) · [录用结果](../images/v1.4/result.png)

[学生资料](../images/v1.4/student-profile.png) · [手机资料页](../images/v1.4/student-mobile.png) · [招聘方资料](../images/v1.4/employer-profile.png) · [管理员资料](../images/v1.4/admin-profile.png)

## 动效与交互

登录、注册和岗位列表中，云、飞鸟、纸飞机与水面各自缓慢移动。岗位卡片在指针悬停时轻微上浮。表单、审核和日志页面保留浅色背景，便于阅读。装饰层不接收点击。

运行 `campus-jobs demo` 后可在页头切换动效。切换方式见[使用指南](../guide.md#页面动效)。截图取自 Chrome 的独立测试环境，截取时固定动画以便比较页面布局。

## 浏览器验收

| 场景 | 实测结果 |
| --- | --- |
| 开启动效后连续读取前景波纹的位置 | 两次读取的变换矩阵不同，波纹按时间移动 |
| 关闭页面动效并刷新 | 页面动画停止，开关保持关闭 |
| 再次开启并切换系统的减少动态效果设置 | 系统要求减弱动效时开关隐藏、动画停止，取消该设置后恢复原偏好 |
| 使用三个角色分别操作 | 资料填写、发布、审核、筛选、投递、撤回、重投、录用、审计、申诉与恢复均通过 |
| 在 Chrome 中测量页面 | 15 个页面分别检查 320、360、390、430、768、1024 和 1390 像素宽度，105 组均无整页横向溢出，三种角色的岗位筛选按钮保持单行 |

[浏览器记录](browser.txt)包含 Chrome 与 Playwright WebKit 的检查结果。手机布局使用浏览器视口模拟，未单独验证原生 Safari 和实体手机。[Python 自动化测试](tests.txt)共 94 项通过。

在已安装开发依赖、Playwright、本机 Chrome 与对应 WebKit 的环境中，执行 `python -m unittest discover -s tests -v` 和 `python scripts/accept_browser.py` 可复测。浏览器脚本使用独立临时数据库，更新本版本的截图。
