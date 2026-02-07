# Halo MCP Server 优化说明 - Halo 2.22 兼容版

## 问题分析

### Halo 2.22 API 关键变化

1. **ContentUpdateParam 结构变化**
   ```json
   {
     "raw": "原始内容（Markdown/HTML）",
     "content": "HTML 渲染后的内容",
     "rawType": "MARKDOWN" | "HTML"
   }
   ```

2. **PostRequest 结构**
   ```json
   {
     "post": Post 对象,
     "content": ContentUpdateParam 对象
   }
   ```

3. **Snapshot 机制**
   - Halo 2.22 使用 Snapshot 管理内容版本
   - 创建文章时系统会自动创建关联的 Snapshot
   - `releaseSnapshot`, `headSnapshot`, `baseSnapshot` 由系统管理

## 原 MCP 代码问题

1. **raw/content 混淆**
   - 原代码：`raw` 和 `content` 都存储 HTML
   - 正确做法：`raw` 存原始 Markdown，`content` 存 HTML

2. **rawType 设置错误**
   - 原代码：始终设置为 `"HTML"`
   - 正确做法：根据输入格式设置为 `"MARKDOWN"` 或 `"HTML"`

3. **缺少 annotation 标记**
   - Halo 2.22 可能需要 `content.halo.run/content-json` annotation

## 优化内容

### post_tools_v2.py 主要改进

1. **正确处理 Content 结构**
   ```python
   content_obj = {
       "raw": raw_content,        # 原始内容（Markdown 或 HTML）
       "content": html_content,    # HTML 渲染后的内容
       "rawType": actual_format,   # "MARKDOWN" 或 "HTML"
   }
   ```

2. **自动检测内容格式**
   - 支持 `AUTO` 模式自动检测 HTML/Markdown
   - 支持显式指定 `MARKDOWN` 或 `HTML`

3. **添加 annotation 标记**
   ```python
   "annotations": {
       "content.halo.run/content-json": json.dumps(content_obj)
   }
   ```

4. **修正 API 端点**
   - 创建文章：`POST /apis/api.console.halo.run/v1alpha1/posts`
   - 发布文章：`PUT /apis/api.console.halo.run/v1alpha1/posts/{name}/publish`
   - 取消发布：`PUT /apis/api.console.halo.run/v1alpha1/posts/{name}/unpublish`
   - 删除文章：`PUT /apis/uc.api.content.halo.run/v1alpha1/posts/{name}/recycle`

5. **增强错误处理**
   - 发布失败时返回部分成功信息
   - 内容更新失败时尝试备选方案

## 使用方式

### 备份原文件
```bash
cd /root/.mcp-servers/halo/src/halo_mcp_server/tools
cp post_tools.py post_tools.py.bak
cp /root/.openclaw/workspace/halo-mcp-analysis/src/halo_mcp_server/tools/post_tools_v2.py post_tools.py
```

### 重启 MCP 服务
```bash
cd /root/.mcp-servers/halo
# 如果使用 systemd
sudo systemctl restart halo-mcp
# 或者手动重启
pkill -f halo_mcp_server
# 重新启动...
```

## 测试验证

### 测试 Markdown 文章创建
```json
{
  "title": "测试 Markdown 文章",
  "content": "# 标题\n\n这是 **粗体** 和 *斜体*。",
  "content_format": "MARKDOWN",
  "publish_immediately": true
}
```

### 测试 HTML 文章创建
```json
{
  "title": "测试 HTML 文章",
  "content": "<h1>标题</h1><p>这是 <strong>粗体</strong>。</p>",
  "content_format": "HTML",
  "publish_immediately": true
}
```

### 验证后台显示
创建后登录 Halo 后台检查：
1. 文章列表中显示正常
2. 文章编辑器中能正确显示内容
3. 前台页面渲染正常

## 注意事项

1. **Halo 2.22 Snapshot 机制**
   - 创建文章后会自动生成 Snapshot
   - 不需要手动管理 Snapshot 字段

2. **内容格式标记**
   - 正确设置 `rawType` 对 Halo 编辑器很重要
   - Markdown 内容应标记为 `"MARKDOWN"`

3. **发布流程**
   - 先创建草稿（`publish: false`）
   - 再调用 publish API 发布
   - 这样可以确保内容正确保存到 Snapshot

## 相关 API 端点（Halo 2.22）

| 操作 | 端点 | 方法 |
|------|------|------|
| 列出文章 | /apis/uc.api.content.halo.run/v1alpha1/posts | GET |
| 创建文章 | /apis/api.console.halo.run/v1alpha1/posts | POST |
| 获取文章 | /apis/uc.api.content.halo.run/v1alpha1/posts/{name} | GET |
| 更新文章 | /apis/uc.api.content.halo.run/v1alpha1/posts/{name} | PUT |
| 发布文章 | /apis/api.console.halo.run/v1alpha1/posts/{name}/publish | PUT |
| 取消发布 | /apis/api.console.halo.run/v1alpha1/posts/{name}/unpublish | PUT |
| 删除文章 | /apis/uc.api.content.halo.run/v1alpha1/posts/{name}/recycle | PUT |
