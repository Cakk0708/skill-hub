---
name: op-item-get
description: |
  OP 1Password 条目获取
  涉及到"op"、"1password"、"op cli"、使用 1Password 获取 SSH/数据库/API 凭据时触发
---

允许 Agent 使用 1Password 的 OP CLI 工具获取 SSH、数据库或服务登录凭据，避免用户重复手动输入密码或多次触发 1Password 授权弹窗。

## 核心规则（严禁反复索要授权）

1. **同一会话内，每个 UUID 最多调用一次 `op item get`**：严禁在连续多个独立命令 / 子 shell 中反复执行 `op item get <同一UUID>`。
2. **严禁把明文密码、密钥、Token 打印到终端输出或对话上下文**：跨命令复用凭据必须通过持久化连接或受限临时文件，而不是回显到聊天记录。
3. **任务结束立即清理**：关闭持久 SSH 控制连接并删除临时目录/文件。

## 用法

```bash
op item get <uuid> --format json
```

### SSH 连接（必须复用 ControlMaster 长连接）

当需要对同一主机执行多次 SSH / SCP 操作时，**仅在首次连接时调用一次 `op item get`**，建立后台 ControlMaster 套接字，后续所有命令直接复用 `-S` 套接字，不再触发 `op`：

```bash
# 1. 首次建立 ControlMaster（仅此一次调用 op）
sock_dir=$(mktemp -d /tmp/op-ssh.XXXXXX)
chmod 700 "$sock_dir"
# 用 SSH_ASKPASS + -MNf -S "$sock_dir/ctl" -o ControlPersist=30m 建立主连接，随后立即销毁 askpass 文件

# 2. 后续所有命令直接复用（不再调用 op）
ssh -T -S "$sock_dir/ctl" -o BatchMode=yes -p "$port" "$user@$ip" '...'

# 3. 全部操作完成后主动关闭主连接并清理目录
ssh -S "$sock_dir/ctl" -O exit -p "$port" "$user@$ip" 2>/dev/null || true
rm -rf "$sock_dir"
```

- item 对象为 SSH 密钥时，同样优先复用 ControlMaster 或单次加载；
- item 对象为 SSH 账号密码时，按上述流程一次性建立 ControlMaster 后复用。

### 数据库 / API 凭据复用

- 一次性通过 `op item get <uuid> --format json` 获取后，优先在同一脚本内完成全部操作；
- 若确需跨命令复用，写入 `chmod 600` 的受限临时文件（不打印内容），后续命令直接读取该文件，任务结束后立即删除。

