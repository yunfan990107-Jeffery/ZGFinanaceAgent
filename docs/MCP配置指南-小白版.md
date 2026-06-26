# Claude Code MCP 配置指南（小白友好版）

> 读完这篇指南，你就能自己给 Claude Code 装各种 MCP 插件了。

---

## 一、什么是 MCP？（用大白话讲）

**MCP = Model Context Protocol**，翻译过来就是"模型上下文协议"。

给你打个比方：

- **Claude 本体** 就像一个大学毕业生，知识丰富但只会动嘴
- **MCP 服务器** 就像给这个大学生配上的各种工具——给他一台电脑他就能上网查资料，给他一把扳手他就能修水管
- **配置 MCP** = 告诉 Claude "喂，我给了你一个新工具，你以后可以用它干活了"

常见的 MCP 工具能干什么？
- 📁 操作你电脑上的文件
- 🌐 帮你部署网页到线上
- 🗄️ 连接数据库查数据
- 🔍 搜索网页内容
- ...还有很多

---

## 二、两种 MCP 服务器的区别

Claude Code 支持两种连接 MCP 的方式：

### 方式 A：本地进程模式（Stdio）

Claude 在本地启动一个程序，通过"标准输入输出"跟它通信。

```json
{
  "command": "npx",           // 用什么命令启动
  "args": ["some-mcp-tool"],  // 启动参数
  "env": {                    // 可选：环境变量
    "API_KEY": "你的密钥"
  }
}
```

**特点**：程序跑在你电脑上，每次打开 Claude Code 都会启动。

### 方式 B：远程 HTTP 模式

Claude 通过网络连接到远程服务器。

```json
{
  "type": "http",
  "url": "https://api.xxx.com/mcp",
  "headers": {
    "Authorization": "Bearer 你的Token"
  }
}
```

**特点**：服务器在别人机器上，不用本地跑进程。推荐方式。

---

## 三、MCP 配在哪里？（三个位置）

这是最容易搞混的地方，请仔细看：

```
你的 Claude Code 项目/
│
├── .mcp.json              ← 位置① 项目共享配置（团队成员都能用）
├── .claude/
│   └── settings.local.json ← 位置② 项目私有设置
│
C:\Users\你的用户名\
├── .claude.json            ← 位置③ 全局配置（所有项目都生效）
└── .claude/
    └── settings.json       ← 全局设置（不含MCP！）
```

| 位置 | 文件 | 适合放什么 | 要不要提交 git |
|------|------|-----------|:---:|
| ① 项目共享 | `.mcp.json` | 团队都用得上的 MCP | ✅ 提交 |
| ② 项目私有 | `~/.claude.json` → `projects["项目路径"]` | 你自己的密钥类 MCP | ❌ 不提交 |
| ③ 全局通用 | `~/.claude.json` → 顶层 `mcpServers` | 所有项目都想用的 MCP | ❌ 不提交 |

> ⚠️ **重要**：MCP 配置 **不能** 放在 `settings.json` 里！放在那里会报错。

---

## 四、实操：给项目添加一个 MCP

假设你找到一个叫 `my-cool-tool` 的 MCP，用 npx 启动。配置步骤如下：

### Step 1: 在项目根目录创建 `.mcp.json`

```json
{
  "mcpServers": {
    "my-cool-tool": {
      "command": "npx",
      "args": ["my-cool-tool"]
    }
  }
}
```

- `"my-cool-tool"` 是你给这个 MCP 取的名字（随便取，别重复就行）
- `"command"` 是启动命令
- `"args"` 是传给命令的参数

### Step 2: 在 `.claude/settings.local.json` 中启用

```json
{
  "enableAllProjectMcpServers": true
}
```

或者精确控制只启用某些：

```json
{
  "enabledMcpjsonServers": ["my-cool-tool"]
}
```

### Step 3: 在终端验证

```bash
# 查看所有 MCP（包括是否连接成功）
claude mcp list

# 查看某个 MCP 的详情
claude mcp get my-cool-tool
```

如果看到 `✓ Connected`，说明配置成功！

### Step 4: 在 Claude Code 中使用

在对话中按 `/` 输入 `/mcp`，会弹出 MCP 面板，你能看到所有已连接的 MCP 及其提供的工具。

---

## 五、配置模板速查

### 模板 A：npx 启动的本地工具

```json
{
  "mcpServers": {
    "server-name": {
      "command": "npx",
      "args": ["package-name"],
      "env": {
        "API_KEY": "your-api-key"
      }
    }
  }
}
```

### 模板 B：需要 API Token 的 HTTP 工具

```json
{
  "mcpServers": {
    "server-name": {
      "type": "http",
      "url": "https://mcp.example.com/api",
      "headers": {
        "Authorization": "Bearer sk-xxxxxxxxxxxx"
      }
    }
  }
}
```

### 模板 C：使用环境变量（推荐，避免泄露密钥）

```json
{
  "mcpServers": {
    "server-name": {
      "type": "http",
      "url": "https://mcp.example.com/api",
      "headers": {
        "Authorization": "Bearer ${MY_API_TOKEN}"
      }
    }
  }
}
```

然后在你的系统环境变量中设置 `MY_API_TOKEN=sk-xxxx`，这样密钥就不会明文写进文件里。

---

## 六、安全提示

1. **`.mcp.json` 会提交到 git**，不要在里面的 `env` 或 `headers` 明文写密钥！用 `${ENV_VAR}` 引用系统环境变量。
2. **首次使用 `.mcp.json` 中的 MCP**，Claude Code 会弹窗询问你"是否信任"，这是安全机制。
3. **MCP 能在你电脑上跑命令**，只安装你信任的来源。

---

## 七、常见问题排查

| 症状 | 可能原因 | 解决方法 |
|------|---------|---------|
| `/mcp` 面板里看不到 | 还没重启 Claude Code | 重启 Claude Code |
| 显示 `✗ Failed` | npx 包拉不下来 | 先手动跑 `npx package-name` 看报错 |
| 显示 `Connected` 但没工具 | MCP 本身没有提供 tools | 跑 `claude mcp get xxx` 看详情 |
| `enableAllProjectMcpServers` 不生效 | 设在了 `settings.json` 而非 `settings.local.json` | 改到 `settings.local.json` |
| npm 报权限错误 | npm 权限问题 | 试试 `npx -y package-name`（自动确认安装） |

---

## 八、进阶：删除/禁用 MCP

```bash
# 删除某个 MCP
claude mcp remove "server-name" -s project

# 只禁用不删除：在 settings.local.json 中
{
  "disabledMcpjsonServers": ["server-name"]
}
```

---

## 九、本次配置实战回顾

这次给你装的是 **edgeone-pages-mcp-server**（腾讯 EdgeOne Pages 部署工具）。

**做了什么：**
1. 在 `D:\Agent\FinanceAgent\.mcp.json` 中添加了配置
2. 在 `.claude\settings.local.json` 中加了 `enableAllProjectMcpServers: true`
3. 运行 `claude mcp list` 验证 → `✓ Connected`

**这个 MCP 能做什么：**
- 把你写的 HTML 一键部署到公网，获得可访问的 URL
- 把整个文件夹/前端项目部署上线

---

> 💡 **记住三个关键文件就够了：**
> - `.mcp.json` → 写 MCP 配置
> - `.claude/settings.local.json` → 启用 MCP
> - `claude mcp list` → 检查状态
