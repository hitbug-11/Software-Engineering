# 贡献指南

## 开始开发

从最新 dev 创建 feature/ 或 fix/ 分支。使用独立虚拟环境，在仓库根目录安装开发依赖。

```bash
python -m pip install -e '.[dev]'
python -m unittest discover -s tests -v
```

## 提交变更

1. 先描述触发条件和预期结果。修复缺陷时加入能复现问题的测试。
2. 保持一次提交只解决一个问题，提交信息采用 `类型(模块): 变化`，例如 `fix(jobs): reject stale reviews`。
3. 数据库写操作在事务内重新检查权限和状态。SQL 使用参数绑定。模板保留默认转义。测试数据使用临时目录和虚构账号。
4. 更新相关需求、接口、使用说明和测试记录。Markdown 使用单一一级标题、逐级小标题、相对链接和带语言的代码块。历史日志按原版本保留。
5. 运行下列检查。页面改动另按[验收指南](docs/lab10/README.md)回归浏览器流程。

```bash
ruff check campus_jobs tests scripts
python -m unittest discover -s tests -v
python -m compileall -q campus_jobs tests scripts
python -m build
git diff --check
```

向 dev 提交 Pull Request，说明影响范围、验证结果及限制。集成通过后由维护者合入 main。共享分支保留合并历史，禁止强制推送。不要提交数据库、口令、会话、个人信息或本机缓存。

提交贡献即表示你有权按项目的 MIT 许可证提供相应内容。
