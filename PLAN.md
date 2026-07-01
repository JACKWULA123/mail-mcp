# Mail MCP Server 实现方案

## Context（为什么做这个）

需要一个本地 MCP server，让 AI 编码代理（Claude Code **和** OpenAI Codex CLI 都要能用）访问我的三个邮箱：
- `gmail-personal` — 个人 `@gmail.com`
- `gmail-uni` — 东大 ECC 学校邮箱（Google Workspace，安全严格，只能走 OAuth）
- `outlook` — 个人 `@outlook.com`

**能力边界（已确认）**：只读 + 建草稿。**不发送、不删除、不打标签/归档**。需要能读取和下载附件。单一 server，通过账号昵称路由三个邮箱。传输方式 stdio（本地）。语言 Python。

预期产出：装好后，在 Claude Code 或 Codex 里可以自然地"搜某封邮件 / 读全文和附件 / 起一封草稿存到邮箱"。

---

## 两个必须记住的约束

1. **Gmail 无法用 scope 禁止发送。** 建草稿必须用 `gmail.compose`，它天然包含发送权限。"不发送"只能在**应用层**保证——我们不定义发送工具、不调用 `drafts.send` / `messages.send`。README 里明确写清这一点。
2. **东大学校账号很可能被管理员策略拦截（`admin_policy_enforced`）。** 与"未验证应用"警告是两道独立关卡；Testing 模式只能绕过前者，绕不过管理员的 API 访问管控。因此**先做快速验证再写大量代码**（见"实施顺序"第 3 步）。个人 Gmail 与个人 Outlook 一定可行，学校账号存疑。

---

## 已核实的技术事实（2026）

**MCP Python SDK**：包名 `mcp`（稳定线 1.28.x，不要用 `v2` alpha）。`from mcp.server.fastmcp import FastMCP`。工具用 `@mcp.tool()` 装饰普通函数，类型注解 + docstring 自动生成 JSON Schema。`mcp.run()` 默认即 stdio。

**Gmail API**：scope 用 `gmail.readonly`（读消息/线程/附件）+ `gmail.compose`（建草稿，含发送，仅应用层不用）。附件读取 `users.messages.attachments.get` + `base64.urlsafe_b64decode`。搜索用 Gmail 原生语法（`from:` `subject:` `has:attachment` `after:` `is:unread` 等）经 `users.messages.list` 的 `q`。建草稿 `users.drafts.create`（body 为 base64url 编码的 RFC 2822，用 `email.message.EmailMessage` 构造）。OAuth 用 `InstalledAppFlow.run_local_server(port=0)`（loopback 桌面流程），凭据自行 `Credentials.to_json()` 持久化、`Request` 刷新。库：`google-api-python-client` `google-auth` `google-auth-oauthlib`。注意 Testing 模式的 refresh token 7 天过期——建议把 consent screen 发布到 Production，或接受周期性重新授权。

**Microsoft Graph（个人 outlook.com）**：个人账号可读邮件/附件、可建草稿。scope 申请 `Mail.Read` `Mail.ReadWrite` `offline_access`，**不申请 `Mail.Send`**（令牌层堵死发送）。Azure 应用注册：受众选"仅个人 Microsoft 账户"，authority `https://login.microsoftonline.com/consumers`，注册为 public client，重定向 `http://localhost`。授权用 `msal.PublicClientApplication.acquire_token_interactive()`（浏览器 loopback），静默刷新 `acquire_token_silent`，令牌缓存用 `msal-extensions` 的 `PersistedTokenCache`。Graph 调用直接用 `httpx` 打 `https://graph.microsoft.com/v1.0`（不引重型 SDK）。端点：搜索 `/me/messages?$search=`；读信 `/me/messages/{id}`；线程 `/me/messages?$filter=conversationId eq '{id}'`；附件列表 `/me/messages/{id}/attachments`；下载 `.../attachments/{aid}/$value`；建草稿 `POST /me/messages`（含 `fileAttachment`，<3MB 内联；更大需上传会话，v1 不做）。库：`msal` `msal-extensions` `httpx`。

**客户端配置**：
- Claude Code：推荐 **user 作用域**（个人工具，全项目可用，不进仓库）。`claude mcp add --scope user mail --env MAIL_MCP_HOME=... -- <绝对路径python> -m mail_mcp`，或 `~/.claude.json` 顶层 `mcpServers`。
- Codex CLI：`~/.codex/config.toml` 的 `[mcp_servers.mail]`（TOML）。**关键差异：Codex 默认不转发父进程环境变量**，需 `env_vars = ["HOME","PATH"]`，或直接用绝对解释器路径。显式值放 `[mcp_servers.mail.env]` 子表。
- **两端都用绝对 python 路径 + 显式设置 `MAIL_MCP_HOME`**，令牌路径解析绝不依赖 cwd 或 `$HOME` 转发。

---

## 令牌与凭据存储

默认放在**项目外**的用户配置目录 `~/.config/mail-mcp/`（由 `MAIL_MCP_HOME` 指定），文件 `chmod 600`：
- `config.toml` — 账号昵称 → provider + 应用引用（无密钥）
- `secrets/gmail_client_secret.json` — Google 桌面 OAuth 客户端
- `secrets/graph_app.json` — Azure client id + authority
- `tokens/<nickname>.json` — 每账号令牌（gitignore，0600）

服务端解析：`base = os.environ.get("MAIL_MCP_HOME") or ~/.config/mail-mcp`，`Path(base).expanduser().resolve()`，运行时 `mkdir(parents=True, exist_ok=True)`。仓库 `.gitignore` 排除 `secrets/ tokens/ .venv/ __pycache__/`。

---

## 项目结构

```
mail_mcp/
  pyproject.toml                 # 依赖 + 入口点 mail-mcp
  README.md                      # OAuth 设置 + 两端客户端注册步骤
  .gitignore
  src/mail_mcp/
    __init__.py
    __main__.py / server.py      # FastMCP 实例 + 所有 @mcp.tool（薄层）
    cli.py                       # mail-mcp auth <nick> / accounts / serve
    config.py                    # 解析 MAIL_MCP_HOME、config.toml、账号注册表
    routing.py                   # nickname -> provider 实例
    models.py                    # MessageSummary/Message/Thread/AttachmentMeta/Draft
    storage.py                   # 路径、0600 读写、令牌序列化
    attachments.py               # 下载目录、安全文件名、大小限制
    errors.py                    # 规范化错误
    providers/
      base.py                    # MailProvider ABC（共同契约）
      gmail.py                   # GmailProvider
      graph.py                   # GraphProvider
    auth/
      google_auth.py             # InstalledAppFlow + 令牌存取刷新
      graph_auth.py              # MSAL PublicClientApplication + 缓存
  tests/                         # test_routing / test_gmail(mock) / test_graph(mock) / test_config
```

**Provider 抽象**（`providers/base.py`，两个实现共用契约）：
`search_messages(query, limit)` / `read_message(message_id, format)` / `read_thread(thread_id)` / `list_attachments(message_id)` / `download_attachment(message_id, attachment_id, dest_dir)` / `create_draft(to, subject, body, cc, bcc, reply_to_message_id, body_is_html, attachments)`。
搜索走 provider 原生语义：Gmail 传原生查询串，Graph 映射到 `$search`/`$filter`；文档里说明高级 Gmail 操作符仅 Gmail 可用。

---

## MCP 工具面（`server.py`）

除 `list_accounts` 外，每个工具首参 `account: str`（昵称），经 `routing.get_provider(account)` 解析。**全程无发送/删除/标签工具。**

- `list_accounts() -> list[dict]` — `{nickname, email, provider, authed}`
- `search_messages(account, query, limit=20)` — id/thread_id/from/subject/snippet/date/has_attachments/unread
- `read_message(account, message_id, format="text")` — 头 + 正文（text/html/full）+ 附件列表
- `read_thread(account, thread_id)` — 线程内有序消息
- `list_attachments(account, message_id)` — `{attachment_id, filename, mime_type, size_bytes}`
- `download_attachment(account, message_id, attachment_id, dest_dir=None, include_base64=False)` — 写入下载目录，**返回文件路径 + 元数据**（避免大文件 base64 撑爆上下文；小文件可选 base64）
- `create_draft(account, to, subject, body, cc=None, bcc=None, reply_to_message_id=None, body_is_html=False, attachments=None)` — `attachments` 为本地文件路径；返回 `{draft_id, web_link|message_id}`

---

## OAuth 设置步骤（写进 README）

**Gmail（两个账号）**：Google Cloud 建项目 → 启用 Gmail API → OAuth 同意屏幕（External，把两个 Gmail 加为测试用户，或发布到 Production 避免 7 天过期）→ 创建 OAuth 客户端"桌面应用" → 下载存为 `secrets/gmail_client_secret.json` → `mail-mcp auth gmail-personal` / `mail-mcp auth gmail-uni`。

**Outlook（个人）**：Azure → Entra ID → 应用注册（受众"仅个人 Microsoft 账户"）→ Authentication 加平台"移动/桌面应用"重定向 `http://localhost`、标记 public client → API 权限加 Delegated `Mail.Read` `Mail.ReadWrite` `offline_access`（**不加 `Mail.Send`**）→ client id 写入 `secrets/graph_app.json`，authority `.../consumers` → `mail-mcp auth outlook`。

**客户端注册**（stdio，命令示例）：
```json
{ "mcpServers": { "mail": {
  "type": "stdio",
  "command": "/Users/jackwula/Desktop/MAGI/mail_mcp/.venv/bin/python",
  "args": ["-m", "mail_mcp"],
  "env": { "MAIL_MCP_HOME": "/Users/jackwula/.config/mail-mcp" } } } }
```
```toml
[mcp_servers.mail]
command = "/Users/jackwula/Desktop/MAGI/mail_mcp/.venv/bin/python"
args = ["-m", "mail_mcp"]
env_vars = ["HOME", "PATH"]
[mcp_servers.mail.env]
MAIL_MCP_HOME = "/Users/jackwula/.config/mail-mcp"
```

---

## 依赖（pyproject）

`mcp>=1.28`, `google-api-python-client`, `google-auth`, `google-auth-oauthlib`, `msal`, `msal-extensions`, `httpx`, `pydantic`。Dev：`pytest` `ruff` `mypy`。入口点 `mail-mcp`（同时支持 `python -m mail_mcp`）。

---

## 实施顺序

1. 脚手架：`pyproject.toml`、`.gitignore`、`config.py`、`storage.py`、`models.py`。
2. `providers/base.py` + `errors.py`（先定契约）。
3. **优先做学校账号快速验证**（见下）——决定 `gmail-uni` 是否可行，再决定投入。同时先用个人 Gmail 打通 `auth/google_auth.py` + `providers/gmail.py` + CLI `auth`（个人账号最易授权）。
4. `auth/graph_auth.py` + `providers/graph.py` + Outlook 授权。
5. `routing.py` + `server.py` 工具，接 stdio。
6. 附件下载 + 两端 `create_draft`。
7. 注册到 Claude Code / Codex，端到端测试。

---

## 验证（Verification）

**A. 学校账号 5 分钟风险测试（最先做）**：用桌面 OAuth 客户端跑一次最小 `gmail.readonly` 授权，分别对**学校账号**和**个人 @gmail** 各来一次。
- 学校账号报 `Error 400: admin_policy_enforced` → 被管理员策略拦，需 IT 加白 client ID，个人项目通常不可行 → `gmail-uni` 暂缓，先上线另两个。
- 只弹"未验证应用"警告、点进去能过 → 可用。
- 个人账号必过（无管理员策略），用来隔离"是组织策略还是自己配置错"。

**B. 每 provider 单测**：mock API，覆盖搜索/读信/附件/建草稿的解析逻辑。

**C. 端到端手测**：
1. `mail-mcp auth <各账号>` 全部授权成功，`mail-mcp accounts` 显示 authed。
2. Claude Code 里 `claude mcp list` 显示 `mail ✓ Connected`；Codex 里 `/mcp` 能看到 mail。
3. 在两个客户端各跑一遍：`list_accounts` → `search_messages`（含 `has:attachment`）→ `read_message` → `download_attachment`（确认文件落到本地、大小正确）→ `create_draft`（去邮箱网页确认草稿存在、内容/附件正确、**未发送**）。
4. 确认没有任何发送/删除工具暴露。

---

## 风险与待观察

- **Gmail 发送只能应用层拦**（scope 拦不住）——README 明确声明。
- **学校账号可能整体不可行**（管理员策略），这是最大不确定项。
- **Gmail Testing 模式 refresh token 7 天过期**——发布 consent screen 或接受周期重授权。
- **Graph 大附件（>3MB）建草稿需上传会话**——v1 不做。
- **Codex 不转发父环境变量**——用绝对解释器路径 + 显式 `MAIL_MCP_HOME`。
- 跨 provider 统一搜索不 1:1，采用 provider 原生语义并在文档说明。
