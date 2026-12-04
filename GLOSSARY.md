# 术语表

个人代理与共享记忆系统的领域术语。只写含义，不写实现。

## 记忆域
记忆按用途划分的分类（英文 memory profile，代码中 `profile_id`）。v1 有两个：`coding`（编码与 homelab 运维）和 `personal`（个人生活）。每条记忆属于且只属于一个记忆域，由写入它的模型判断归属。记忆域是组织和检索用的标签，不是访问边界。
Not to be confused with: Orca 的浏览器 profile 和账号 profile、Claude 的 profile 指针 —— 那些是工具的运行配置，与记忆无关。

## 核心记忆
每次会话开始时由 hook 推送进上下文的一小块记忆：所有记忆域里长期稳定、来源可信的 pinned 条目，加上当前会话所在记忆域的主题索引。其余记忆靠模型按需检索。
Not to be confused with: 全部记忆 —— 核心记忆只是其中经过挑选、不含不可信来源内容的一小部分。

## 遗忘（forget）
模型在用户要求时把一条记忆标记为已遗忘：它不再参与检索，但数据仍在库里，可以恢复。
Not to be confused with: 清理（cleanup）—— 定期自动运行；彻底删除（purge）—— 立即、不可恢复。

## 清理（cleanup）
定期运行的后台任务，按使用情况和时效淘汰、合并记忆，并真正删除已遗忘的数据。v1 之后的下一个模块。
Not to be confused with: 遗忘（forget）—— 针对单条记忆、由一次明确的请求触发。

## 彻底删除（purge）
由人通过管理命令立即、不可恢复地删除一条记忆及其历史和向量，用于误记了密钥等必须马上删掉的情况。不对模型开放。
Not to be confused with: 遗忘（forget）—— 可以恢复。

## 写入者（actor）
一次改动是谁做的，记在每条记忆和每个事件上。取自经过校验的访问令牌，格式为 `<client_id>|<sub>`：`client_id` 是 iam-login 登记的客户端（CIMD 客户端是其元数据文档的 URL），`sub` 是用户在 iam-login 里稳定不变的 UUID。只作出处，模型不能自报，也不能在工具参数里改。
Not to be confused with: 记忆域 —— 写入者说"谁写的"，记忆域说"属于哪种用途"；`source_kind` —— 说"以什么方式写入"，由服务端按调用路径决定。
