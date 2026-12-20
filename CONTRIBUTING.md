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
5. 运行下列检查。页面改动另按[验收指南](docs/v1.4/README.md#如何复测)回归浏览器流程。

```bash
ruff check campus_jobs tests scripts
python -m coverage run -m unittest discover -s tests -v
python -m coverage report
python -m compileall -q campus_jobs tests scripts
python -m build
git diff --check
```

向 dev 提交 Pull Request，说明影响范围、验证结果及限制。集成通过后由维护者合入 main。共享分支保留合并历史，禁止强制推送。不要提交数据库、口令、会话、个人信息或本机缓存。

## 发布检查

1. 在 `dev` 上核对 [项目版本](pyproject.toml)、[变更记录](CHANGELOG.md)、首页安装链接和验收文档。使用独立数据库复测，截图仅展示虚构资料。
2. 将通过检查的版本合入 `main`。核对 [GitHub Actions](https://github.com/hitbug-11/Software-Engineering/actions/workflows/tests.yml) 中 Python 3.10、3.12、3.13 的静态检查、测试与构建结果。
3. 从已核对的提交构建 Wheel 和源码包。在新的虚拟环境安装 Wheel，离开源码目录运行测试，检查模板、静态资源和数据库脚本能否正确加载。
4. 从该提交创建对应的版本标签和 GitHub Release，附上安装包、源码包和 `SHA256SUMS`。复查下载地址、升级步骤与发布附件。

提交贡献即表示你有权按项目的 MIT 许可证提供相应内容。
