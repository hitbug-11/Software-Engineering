# 系统设计与接口

浏览器通过本机 HTTP 提交表单。Flask 负责路由、会话和页面，Jinja 输出转义后的 HTML。业务层处理身份、岗位和申请规则，SQLite 负责约束与事务。所有资源随 Python 包安装，无前端构建步骤。

```mermaid
flowchart TD
  UI[浏览器] --> W[Flask 路由与 Jinja 页面]
  W --> M[账号与岗位管理]
  W --> A[申请服务]
  A --> U[身份与岗位校验]
  A --> R[申请仓储与审计]
  U --> R
  M --> DB[(SQLite)]
  R --> DB
  W --> L[列表查询 listings.py]
  L --> DB
```

## 请求与权限

| 方法与路径 | 可用角色 | 行为 |
| --- | --- | --- |
| GET、POST `/auth/register`、`/auth/login` | 访客 | 注册或登录 |
| POST `/logout` | 已登录 | 撤销当前会话 |
| GET `/`、`/jobs/<id>` | 已登录 | 按角色过滤岗位。列表支持 title、location、pay_unit、id、page 和 sort。学生可用 available=1，招聘方和管理员可按 status 筛选 |
| GET `/profile`、POST `/actions/profile` | 已登录 | 维护本人姓名、学校或单位、联系方式及角色相关的选填资料 |
| GET `/publish`、POST `/actions/save` | 招聘方 | 新增或重新送审 |
| POST `/actions/review` | 管理员 | 通过或驳回 |
| POST `/actions/close` | 岗位所有者、管理员 | 关闭并保留历史 |
| GET `/applications` | 学生、招聘方 | 按归属查看申请，按岗位名 q、申请状态 status 和页码 page 筛选 |
| POST `/actions/apply`、`/actions/withdraw` | 学生 | 投递或撤回 |
| POST `/actions/decide` | 招聘方 | 录用或拒绝 |
| GET `/accounts`、`/audit`，POST `/actions/disable` | 管理员 | 管理账号、查看操作日志。两张列表均支持 q、status 与 page |
| GET、POST `/appeal` | 已核验身份的停用用户 | 查看本人状态或提交理由，限当前停用期间 |
| GET `/appeals` | 管理员 | 查看待审核列表，使用 `?view=history` 查看处理记录 |
| POST `/actions/review-appeal` | 管理员 | 传入申诉 id 和 decision（approve 或 reject），驳回时 reply 必填 |

写请求携带会话绑定的 csrf 字段。对象操作传 id，审核和修改携带 revision，拒绝、关闭及停用填写 reason。成功后重定向，输入错误返回 400，未认证写入返回 401 或因令牌失效返回 403，越权返回 403，岗位不存在返回 404，存储失败返回 503。

## 实现取舍

- [列表查询](../../campus_jobs/listings.py)在同一读事务内按角色限定范围。岗位每页 12 条，默认按提交时间倒序，传入 `sort=deadline` 时按截止时间升序，同一截止时间按编号升序。申请和账号每页 20 条，日志每页 100 条，额外读取一条记录判断是否还有下一页。
- 学生大厅按审核状态和截止时间判断可见性，已满岗位仍可查看。“仅看可申请”要求尚有名额，且学生从未投递或已撤回。提交时仍要重新判断资料和名额。旧接口 list_available_jobs 只返回还有名额的岗位，供命令行和既有调用方使用。
- 管理操作在写事务内复查权限和当前时间。到达申请截止时刻后仅可驳回待审核岗位。审核和修改比对页面内容摘要，避免旧页面批准已经变更的内容。停用招聘方与关闭其已通过岗位在同一事务提交。
- 申请沿用 ApplicationService。写事务先取得 SQLite 写锁，再检查名额和状态。成功日志与业务更新一起提交，失败后单独写入失败日志。
- 在用户、岗位、申请、审核、审计五张表的基础上，1.1.0 增加[账号申诉表](../../campus_jobs/appeals.sql)。申诉关联本次停用日志，审核决定、账号更新和成功审计同事务提交。金额以分保存。申请由学生和岗位联合唯一，录用数实时统计。字段及索引以 [schema.sql](../../campus_jobs/schema.sql) 为准。
- 1.3.0 启动时由 [profiles.py](../../campus_jobs/profiles.py) 在同一事务中补齐 users 表缺少的字段。display_name 保存姓名，organization 保存学校或单位。department、major、grade、position 依角色使用。phone 与 email 分别保存，contact 同步保存首选联系方式以兼容原申请服务。两者均有值时优先使用手机号。
- 本机单进程保存会话，重启后重新登录。业务数据独立存储。若改为多进程部署，需重新设计共享会话、密钥和并发存储。

## 设计源文件

以下 draw.io 文件保留需求与设计阶段的视图。当前实现的路径和模块名以上表及源码为准。

- [用例图](use-cases.drawio)
- [系统结构与依赖](architecture.drawio)
- [类图、时序图、活动图与数据库设计](detailed-design.drawio)
