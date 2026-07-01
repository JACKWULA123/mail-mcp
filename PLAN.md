# mail-mcp 设计与现状

> 本文既是设计说明也是实现现状记录。面向使用者的安装/配置步骤见 `README.md`；面向在本仓库里工作的 AI 代理的约定见 `CLAUDE.md`。

## Context（为什么做）

一个本地 MCP server，让 AI 编码代理（Claude Code、Codex，或任意 MCP 客户端）访问多个邮箱：搜索、读信/读线程、读/下载附件、建草稿。三个目标邮箱按昵称路由：

- `gmail-personal` — 个人 Gmail
- `gmail-uni` — 大学 Google Workspace 邮箱（安全严格，只能走 OAuth）
- `outlook` — 个人 Outlook（outlook/hotmail）

能力边界（当前阶段）：**只读 + 建草稿**。不发送、不删除、不打标签——但架构让这些写操作**后续可按账号增量开启而不返工**（见"可扩展性设计"）。Python，stdio 传输，单 server。

## 实现现状

| 项目 | 状态 |
|------|------|
| 核心 server / provider 抽象 / 工具面 | ✅ 完成 |
| Gmail provider（读 + 草稿 + 附件） | ✅ 完成，两个账号已授权、真实读写验证 |
| `gmail-personal` / `gmail-uni` | ✅ 上线；大学号未被管理员策略拦截 |
| Graph provider（Outlook） | ✅ 代码完成；⏳ 待 Azure 应用注册后授权启用 |
| 单元测试 / ruff / mypy | ✅ 全绿（19 测试，离线） |
| Claude Code 集成 | ✅ 已注册（user 作用域） |
| Codex 集成 | ⏳ 未做（仅需加 `~/.codex/config.toml`，无需改代码） |

## 两个必须记住的约束

1. **Gmail 无法用 scope 禁止发送。** 建草稿必须用 `gmail.compose`，它天然含发送权限。"不发送"只能在**应用层**保证——不定义发送工具、不调 `drafts.send`/`messages.send`。相比之下 Graph 更干净：不申请 `Mail.Send`，令牌层即堵死。
2. **大学 Workspace 账号有两道独立关卡。** ①Google 的"未验证应用"警告（Testing 模式 + 自己设为测试用户可绕过）；②管理员的 API 访问管控（`admin_policy_enforced`，Testing 模式绕不过，只有 IT 能加白）。本项目的大学号实测**通过了第二道关**，但这是每个组织各异的经验性结果。

## 已核实的技术事实（2026）

**MCP Python SDK**：包 `mcp`（稳定线 1.28.x，勿用 `v2` alpha）。`from mcp.server.fastmcp import FastMCP`；`@mcp.tool()` 装饰普通函数，类型注解 + docstring 自动生成 JSON Schema；`mcp.run()` 默认 stdio。

**Gmail API**：scope = `gmail.readonly`（读消息/线程/附件）+ `gmail.compose`（建草稿，含发送、仅不用）。附件 `users.messages.attachments.get` + `base64.urlsafe_b64decode`。搜索用 Gmail 原生语法经 `users.messages.list` 的 `q`。建草稿 `users.drafts.create`（base64url 的 RFC 2822，`email.message.EmailMessage` 构造）。OAuth 用 `InstalledAppFlow.run_local_server(port=0)`，凭据 `Credentials.to_json()` 自持久化、`Request` 刷新。库：`google-api-python-client` `google-auth` `google-auth-oauthlib`。Testing 模式 refresh token 约 7 天过期——发布到 Production 或周期重授权。

**Microsoft Graph（个人 outlook.com）**：个人账号可读邮件/附件、可建草稿。scope `Mail.Read` `Mail.ReadWrite`（**不含 `Mail.Send`**），`offline_access` 由 MSAL 自动加。Azure 注册：受众"仅个人 Microsoft 账户"，authority `.../consumers`，public client，重定向 `http://localhost`。授权 `msal.PublicClientApplication.acquire_token_interactive()`，静默刷新 `acquire_token_silent`，令牌缓存 `SerializableTokenCache` 序列化到令牌文件。Graph 调用直接用 `httpx` 打 `https://graph.microsoft.com/v1.0`。端点：搜索 `/me/messages?$search=`；读信 `/me/messages/{id}`；线程 `?$filter=conversationId eq '{id}'`；附件 `/attachments`；下载取 `contentBytes` 或 `/$value`；建草稿 `POST /me/messages`（`fileAttachment` <3MB 内联，更大需上传会话，v1 不做）。库：`msal` `httpx`。

**客户端配置**：两端都用**绝对 python 路径 + 显式 `MAIL_MCP_HOME`**，令牌路径解析绝不依赖 cwd 或 `$HOME` 转发。Codex 默认不转发父环境变量，需 `env_vars = ["HOME","PATH"]`。具体片段见 `README.md`。

## 令牌与凭据存储

放在**项目外**的 `~/.config/mail-mcp/`（由 `MAIL_MCP_HOME` 指定），敏感文件 0600：

- `config.toml` — 账号昵称 → provider + 应用引用（无密钥）
- `secrets/gmail_client_secret.json` — Google 桌面 OAuth 客户端
- `secrets/graph_app.json`（可选） — Azure client id + authority
- `tokens/<nickname>.json` — 每账号令牌

服务端解析：`base = $MAIL_MCP_HOME or ~/.config/mail-mcp`，`Path(base).expanduser().resolve()`，运行时 `mkdir(parents=True, exist_ok=True)`。仓库 `.gitignore` 排除 `secrets/ tokens/ config.toml .venv/` 及各类缓存。

## 项目结构（实际）

```
mail_mcp/
  pyproject.toml                 # 依赖 + 入口点 mail-mcp
  README.md                      # 安装 / OAuth 设置 / 客户端注册
  CLAUDE.md                      # 在本仓库工作的代理约定
  PLAN.md                        # 本文
  config.example.toml            # 配置模板（真实 config.toml 不进仓库）
  src/mail_mcp/
    __main__.py                  # `python -m mail_mcp` -> serve()（客户端启动入口）
    server.py                    # FastMCP 实例 + 所有 @mcp.tool（薄层，含能力门控）
    cli.py                       # mail-mcp init/accounts/auth/serve
    config.py                    # 解析 MAIL_MCP_HOME、config.toml、账号注册表
    routing.py                   # Router：nickname -> provider 实例、账号状态
    capabilities.py              # Capability 枚举 + 解析（read/draft/send/modify）
    models.py                    # 规范化数据模型 + to_dict
    storage.py                   # 路径解析、0600 安全读写
    attachments.py               # 下载目录、安全文件名、大小限制
    errors.py                    # 规范化错误类型
    providers/
      base.py                    # MailProvider ABC（含 read/draft/send 全部签名）
      registry.py                # provider-type 字符串 -> 类；加新类型只改这里
      gmail.py                   # GmailProvider
      graph.py                   # GraphProvider
    auth/
      google_auth.py             # InstalledAppFlow + 令牌存取/刷新
      graph_auth.py              # MSAL PublicClientApplication + 缓存
  tests/                         # config / gmail 解析 / graph 解析 / attachments+routing
```

**Provider 抽象**（`providers/base.py`）：`search_messages` / `read_message` / `read_thread` / `list_attachments` / `download_attachment` / `create_draft`（读+草稿，今日使用）；`send_message` / `send_draft`（已声明，实现存在但被门控，不接工具）。搜索走 provider 原生语义：Gmail 传原生查询串，Graph 映射 `$search`；高级 Gmail 操作符仅 Gmail 可用。

## MCP 工具面（`server.py`）

除 `list_accounts` 外，每工具首参 `account: str`（昵称），经 `Router.get_provider` 解析，并用 `_require(...)` 校验该账号具备对应 Capability。**读/草稿工具始终注册；`send_message` 只有当某账号被授予 `send` 能力时才注册**——今日无账号开启，故不出现。这正是"以后开发送"的扩展缝。

- `list_accounts()` — 昵称/邮箱/provider/capabilities/authed
- `search_messages(account, query, limit=20)`
- `read_message(account, message_id, format="text")` — text/html/full
- `read_thread(account, thread_id, format="text")`
- `list_attachments(account, message_id)`
- `download_attachment(account, message_id, attachment_id, dest_dir=None, include_base64=False)` — 写盘并返回路径（避免大文件 base64 撑爆上下文）
- `create_draft(account, to, subject, body, cc, bcc, reply_to_message_id, body_is_html, attachments)` — attachments 为本地路径

## 可扩展性设计（已贯彻）

**一、加发送/写操作不返工**
- ABC 一开始就声明 `send_message` / `send_draft`（并预留 delete/label）；provider 已可实现，只是不接工具。
- `capabilities.py` 定义 `READ/DRAFT/SEND/MODIFY`；`server.py` 按能力**门控工具注册**。
- 每账号 `config.toml` 有 `capabilities`（默认 `["read","draft"]`）。开启发送 = 加 `"send"`（Gmail 无需换 scope；Graph 需补 `Mail.Send` 并重授权），`send_message` 工具随即出现。

**二、接更多邮箱不牵动核心**
- 同类型新账号 = 纯配置（加 `[accounts.<nick>]` + `mail-mcp auth <nick>`），不改代码。
- 全新邮箱类型 = 实现 `MailProvider` + 在 `providers/registry.py` 登记一行；`server.py`/`routing.py`/工具面不变。
- 工具面 provider-agnostic：只认 ABC，返回值用 `models.py` 的规范化 dataclass 屏蔽差异。

## 验证

- **单测**：`pytest`（离线，mock 掉网络；覆盖解析/配置/路由/能力门控），配合 `ruff`、`mypy`。
- **端到端**：`mail-mcp auth <账号>` 授权 → `mail-mcp accounts` 显示 authed → 客户端里 `list_accounts` → `search_messages`（含 `has:attachment`）→ `read_message` → `download_attachment`（核对落盘）→ `create_draft`（去网页确认草稿存在、**未发送**）。已在两个 Gmail 上跑通。

## 风险与待观察

- **Gmail 发送只能应用层拦**（scope 拦不住）——授予 `send` 前须知。
- **Gmail Testing 模式 refresh token 约 7 天过期**——发布 consent screen 或周期重授权。
- **Graph 大附件（>3MB）建草稿需上传会话**——v1 不做。
- **Graph 草稿的会话内回复**（`reply_to_message_id`）——接口留参，v1 未实现线程内 `/createReply`。
- **Codex 不转发父环境变量**——用绝对解释器路径 + 显式 `MAIL_MCP_HOME`。
- 跨 provider 统一搜索不 1:1，采用 provider 原生语义。
