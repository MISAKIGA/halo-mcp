# -*- coding: utf-8 -*-
"""Halo MCP Server 的文章管理工具 - Halo 2.22 优化版。"""

import json
import re
from datetime import datetime
from typing import Any, Dict

import markdown
from loguru import logger
from slugify import slugify

from halo_mcp_server.client.halo_client import HaloClient
from halo_mcp_server.models.common import ToolResult


def markdown_to_html(md_text: str) -> str:
    """使用 markdown-it-py（含常用扩展）将 Markdown 转为 HTML。"""
    if not md_text:
        return ""
    try:
        from markdown_it import MarkdownIt
        from mdit_py_plugins.anchors import anchors_plugin
        from mdit_py_plugins.footnote import footnote_plugin
        from mdit_py_plugins.front_matter import front_matter_plugin
        from mdit_py_plugins.tasklists import tasklists_plugin
        from mdit_py_plugins.texmath import texmath_plugin

        md = (
            MarkdownIt("gfm-like", {"linkify": True, "breaks": False, "html": True})
            .use(anchors_plugin, max_level=6)
            .use(footnote_plugin)
            .use(front_matter_plugin)
            .use(tasklists_plugin)
            .use(texmath_plugin)
        )
        md.enable("table")
        return md.render(md_text)
    except Exception as e:
        logger.warning(f"markdown-it-py 渲染失败，回退到 Python-Markdown：{e}")
        try:
            return markdown.markdown(
                md_text,
                extensions=[
                    "markdown.extensions.extra",
                    "markdown.extensions.codehilite",
                    "markdown.extensions.toc",
                    "markdown.extensions.tables",
                ],
            )
        except Exception as e2:
            logger.warning(f"Markdown 转换为 HTML 失败：{e2}")
            return md_text


def looks_like_html(text: str) -> bool:
    """HTML 内容的启发式检测。"""
    if not text:
        return False
    sample = text.strip()
    if sample.startswith("<") and ">" in sample:
        html_tag_patterns = [
            "<p", "<div", "<span", "<h1", "<h2", "<h3", "<h4", "<h5", "<h6",
            "<ul", "<ol", "<li", "<a", "<img", "<code", "<pre", "<blockquote",
        ]
        lower = sample.lower()
        if any(tag in lower for tag in html_tag_patterns):
            return True
    return bool(re.search(r"</[a-zA-Z][^>]*>", sample))


def _validate_post_params(args: Dict[str, Any], required_fields: list = None) -> ToolResult:
    if required_fields:
        for field in required_fields:
            if field not in args or args[field] is None:
                return ToolResult.error_result(f"错误：缺少必填参数 '{field}'")

    title = args.get("title")
    if title and len(title) > 256:
        return ToolResult.error_result("错误：标题过长（最多 256 字符）")

    visible = args.get("visible")
    if visible and visible not in ["PUBLIC", "PRIVATE"]:
        return ToolResult.error_result("错误：可见性必须是 'PUBLIC' 或 'PRIVATE'")

    cf = args.get("content_format")
    if cf and cf not in ["MARKDOWN", "HTML", "AUTO"]:
        return ToolResult.error_result("错误：content_format 必须是 'MARKDOWN'、'HTML' 或 'AUTO'")

    return ToolResult.success_result("验证通过")


async def list_my_posts_tool(client: HaloClient, args: Dict[str, Any]) -> str:
    """列出用户的文章。"""
    try:
        page = args.get("page", 0)
        size = args.get("size", 20)
        publish_phase = args.get("publish_phase")
        keyword = args.get("keyword")
        category = args.get("category")

        logger.debug(f"正在列出文章：page={page}, size={size}")

        params = {"page": page, "size": size}
        if publish_phase:
            params["publishPhase"] = publish_phase
        if keyword:
            params["keyword"] = keyword
        if category:
            params["categoryWithChildren"] = category

        await client.ensure_authenticated()
        result = await client.get("/apis/uc.api.content.halo.run/v1alpha1/posts", params=params)
        return json.dumps(result, ensure_ascii=False, indent=2)

    except Exception as e:
        logger.error(f"列出文章时发生错误：{e}", exc_info=True)
        error_result = ToolResult.error_result(f"错误：{str(e)}")
        return error_result.model_dump_json()


async def get_post_tool(client: HaloClient, args: Dict[str, Any]) -> str:
    """获取文章详情。"""
    try:
        validation = _validate_post_params(args, required_fields=["name"])
        if not validation.success:
            return validation.model_dump_json()

        name = args.get("name")
        logger.debug(f"获取文章：{name}")

        await client.ensure_authenticated()
        result = await client.get(f"/apis/uc.api.content.halo.run/v1alpha1/posts/{name}")
        return json.dumps(result, ensure_ascii=False, indent=2)

    except Exception as e:
        logger.error(f"获取文章出错：{e}", exc_info=True)
        error_result = ToolResult.error_result(f"错误：{str(e)}")
        return error_result.model_dump_json()


async def create_post_tool(client: HaloClient, args: Dict[str, Any]) -> str:
    """
    创建一篇新文章 - Halo 2.22 优化版。
    
    关键修复：
    1. raw 字段存储原始内容（Markdown 或 HTML）
    2. content 字段存储转换后的 HTML
    3. rawType 正确标记内容类型
    """
    try:
        validation = _validate_post_params(args, required_fields=["title", "content"])
        if not validation.success:
            return validation.model_dump_json()

        title = args.get("title")
        raw_content = args.get("content")  # 原始内容
        slug = args.get("slug") or slugify(title)

        # 判定内容格式
        content_format = (args.get("content_format") or "AUTO").upper()
        if content_format not in ["MARKDOWN", "HTML", "AUTO"]:
            return ToolResult.error_result(
                "错误：content_format 必须是 'MARKDOWN'、'HTML' 或 'AUTO'"
            ).model_dump_json()
        
        if content_format == "AUTO":
            is_html = looks_like_html(raw_content)
            actual_format = "HTML" if is_html else "MARKDOWN"
        else:
            actual_format = content_format
            is_html = content_format == "HTML"

        # Halo 2.22 ContentUpdateParam 结构：
        # - raw: 原始内容（Markdown 或 HTML）
        # - content: HTML 渲染后的内容
        # - rawType: "HTML" 或 "MARKDOWN"
        if is_html:
            html_content = raw_content
        else:
            html_content = markdown_to_html(raw_content)

        content_obj = {
            "raw": raw_content,      # 原始内容
            "content": html_content,  # HTML 内容
            "rawType": actual_format, # 内容类型标记
        }

        # Halo 2.22 PostRequest 结构：
        # {
        #   "post": Post 对象,
        #   "content": ContentUpdateParam 对象
        # }
        post_data = {
            "post": {
                "apiVersion": "content.halo.run/v1alpha1",
                "kind": "Post",
                "metadata": {
                    "name": f"post-{datetime.now().strftime('%Y%m%d%H%M%S')}",
                    "annotations": {
                        # 标记内容类型，帮助 Halo 正确处理
                        "content.halo.run/content-json": json.dumps({
                            "raw": raw_content,
                            "content": html_content,
                            "rawType": actual_format,
                        })
                    },
                },
                "spec": {
                    "title": title,
                    "slug": slug,
                    # Halo 2.22 使用 Snapshot 机制，这些字段由系统管理
                    # 但创建时需要设置为空字符串
                    "releaseSnapshot": "",
                    "headSnapshot": "",
                    "baseSnapshot": "",
                    "owner": "",  # 将由系统自动设置为当前用户
                    "template": "",
                    "cover": args.get("cover", ""),
                    "deleted": False,
                    "publish": False,  # 先创建为草稿
                    "publishTime": None,
                    "pinned": args.get("pinned", False),
                    "allowComment": args.get("allow_comment", True),
                    "visible": args.get("visible", "PUBLIC"),
                    "priority": args.get("priority", 0),
                    "excerpt": {
                        "autoGenerate": not args.get("excerpt"),  # 如果没有提供摘要则自动生成
                        "raw": args.get("excerpt", ""),
                    },
                    "categories": args.get("categories", []),
                    "tags": args.get("tags", []),
                    "htmlMetas": [],
                },
            },
            "content": content_obj,
        }

        logger.debug(f"正在创建文章：{title} (格式: {actual_format})")

        await client.ensure_authenticated()
        
        # 使用 api.console API 创建文章
        result = await client.post("/apis/api.console.halo.run/v1alpha1/posts", json=post_data)
        post_name = result.get("metadata", {}).get("name", "")

        if not post_name:
            logger.error(f"创建文章返回异常：{result}")
            return ToolResult.error_result("创建文章失败：无法获取文章 ID").model_dump_json()

        # 如果请求立即发布
        if args.get("publish_immediately", False):
            try:
                await client.put(
                    f"/apis/api.console.halo.run/v1alpha1/posts/{post_name}/publish",
                )
                success_result = ToolResult.success_result(
                    f"✓ 文章『{title}』创建并成功发布！",
                    data={"post_name": post_name, "published": True},
                )
                return success_result.model_dump_json()
            except Exception as pub_err:
                logger.warning(f"发布文章失败：{pub_err}")
                # 返回创建成功但未发布的消息
                return ToolResult.success_result(
                    f"✓ 文章『{title}』创建成功（草稿），但发布失败：{pub_err}",
                    data={"post_name": post_name, "published": False},
                ).model_dump_json()

        success_result = ToolResult.success_result(
            f"✓ 文章『{title}』创建成功（草稿）！",
            data={"post_name": post_name, "published": False},
        )
        return success_result.model_dump_json()

    except Exception as e:
        logger.error(f"创建文章出错：{e}", exc_info=True)
        error_result = ToolResult.error_result(f"错误：{str(e)}")
        return error_result.model_dump_json()


async def update_post_tool(client: HaloClient, args: Dict[str, Any]) -> str:
    """更新现有文章 - Halo 2.22 优化版。"""
    try:
        validation = _validate_post_params(args, required_fields=["name"])
        if not validation.success:
            return validation.model_dump_json()

        name = args.get("name")
        has_content_update = "content" in args

        # 获取当前文章
        await client.ensure_authenticated()
        post = await client.get(f"/apis/uc.api.content.halo.run/v1alpha1/posts/{name}")

        # 更新元数据字段
        spec = post.get("spec", {})
        metadata_updated = False

        if "title" in args:
            spec["title"] = args["title"]
            metadata_updated = True
        if "excerpt" in args:
            if "excerpt" not in spec:
                spec["excerpt"] = {"autoGenerate": False, "raw": ""}
            spec["excerpt"]["raw"] = args["excerpt"]
            spec["excerpt"]["autoGenerate"] = False
            metadata_updated = True
        if "categories" in args:
            spec["categories"] = args["categories"]
            metadata_updated = True
        if "tags" in args:
            spec["tags"] = args["tags"]
            metadata_updated = True
        if "cover" in args:
            spec["cover"] = args["cover"]
            metadata_updated = True
        if "allow_comment" in args:
            spec["allowComment"] = args["allow_comment"]
            metadata_updated = True
        if "pinned" in args:
            spec["pinned"] = args["pinned"]
            metadata_updated = True
        if "visible" in args:
            spec["visible"] = args["visible"]
            metadata_updated = True

        if metadata_updated:
            logger.debug(f"更新文章元数据：{name}")
            await client.put(f"/apis/uc.api.content.halo.run/v1alpha1/posts/{name}", json=post)

        # 如果更新内容，使用 Console API 更新草稿
        if has_content_update:
            raw_content = args["content"]
            
            # 判定内容格式
            content_format = args.get("content_format", "AUTO").upper()
            if content_format == "AUTO":
                is_html = looks_like_html(raw_content)
                actual_format = "HTML" if is_html else "MARKDOWN"
            else:
                actual_format = content_format
                is_html = content_format == "HTML"
            
            if is_html:
                html_content = raw_content
            else:
                html_content = markdown_to_html(raw_content)

            content_update = {
                "raw": raw_content,
                "content": html_content,
                "rawType": actual_format,
            }
            
            logger.debug(f"更新文章内容：{name} (格式: {actual_format})")
            
            # Halo 2.22 更新内容接口
            try:
                await client.put(
                    f"/apis/api.console.halo.run/v1alpha1/posts/{name}/content",
                    json=content_update,
                )
            except Exception as content_err:
                logger.warning(f"更新内容失败，尝试替代方案：{content_err}")
                # 备选：直接更新 post 的 annotations
                metadata = post.get("metadata", {})
                if "annotations" not in metadata:
                    metadata["annotations"] = {}
                metadata["annotations"]["content.halo.run/content-json"] = json.dumps(content_update)
                await client.put(f"/apis/uc.api.content.halo.run/v1alpha1/posts/{name}", json=post)

        success_result = ToolResult.success_result(
            f"✓ 文章『{spec.get('title', name)}』更新成功！",
            data={"post_name": name},
        )
        return success_result.model_dump_json()

    except Exception as e:
        logger.error(f"更新文章出错：{e}", exc_info=True)
        error_result = ToolResult.error_result(f"错误：{str(e)}")
        return error_result.model_dump_json()


async def publish_post_tool(client: HaloClient, args: Dict[str, Any]) -> str:
    """发布文章。"""
    try:
        validation = _validate_post_params(args, required_fields=["name"])
        if not validation.success:
            return validation.model_dump_json()

        name = args.get("name")
        logger.debug(f"发布文章：{name}")

        await client.ensure_authenticated()
        
        # Halo 2.22 发布接口
        await client.put(f"/apis/api.console.halo.run/v1alpha1/posts/{name}/publish")
        
        success_result = ToolResult.success_result(f"✓ 文章已发布！")
        return success_result.model_dump_json()

    except Exception as e:
        logger.error(f"发布文章出错：{e}", exc_info=True)
        error_result = ToolResult.error_result(f"错误：{str(e)}")
        return error_result.model_dump_json()


async def unpublish_post_tool(client: HaloClient, args: Dict[str, Any]) -> str:
    """取消发布文章。"""
    try:
        validation = _validate_post_params(args, required_fields=["name"])
        if not validation.success:
            return validation.model_dump_json()

        name = args.get("name")
        logger.debug(f"取消发布文章：{name}")

        await client.ensure_authenticated()
        
        # Halo 2.22 取消发布接口
        await client.put(f"/apis/api.console.halo.run/v1alpha1/posts/{name}/unpublish")
        
        success_result = ToolResult.success_result(f"✓ 文章已取消发布！")
        return success_result.model_dump_json()

    except Exception as e:
        logger.error(f"取消发布文章出错：{e}", exc_info=True)
        error_result = ToolResult.error_result(f"错误：{str(e)}")
        return error_result.model_dump_json()


async def delete_post_tool(client: HaloClient, args: Dict[str, Any]) -> str:
    """删除文章（移到回收站）。"""
    try:
        validation = _validate_post_params(args, required_fields=["name"])
        if not validation.success:
            return validation.model_dump_json()

        name = args.get("name")
        logger.debug(f"删除文章：{name}")

        await client.ensure_authenticated()
        
        # Halo 2.22 删除接口（移到回收站）
        await client.put(f"/apis/uc.api.content.halo.run/v1alpha1/posts/{name}/recycle")
        
        success_result = ToolResult.success_result(f"✓ 文章已移到回收站！")
        return success_result.model_dump_json()

    except Exception as e:
        logger.error(f"删除文章出错：{e}", exc_info=True)
        error_result = ToolResult.error_result(f"错误：{str(e)}")
        return error_result.model_dump_json()


async def get_post_draft_tool(client: HaloClient, args: Dict[str, Any]) -> str:
    """获取文章草稿内容。"""
    try:
        validation = _validate_post_params(args, required_fields=["name"])
        if not validation.success:
            return validation.model_dump_json()

        name = args.get("name")
        logger.debug(f"获取文章草稿：{name}")

        await client.ensure_authenticated()
        
        # 获取文章详情
        post = await client.get(f"/apis/uc.api.content.halo.run/v1alpha1/posts/{name}")
        
        # 尝试从 annotations 获取原始内容
        metadata = post.get("metadata", {})
        annotations = metadata.get("annotations", {})
        content_json = annotations.get("content.halo.run/content-json", "")
        
        if content_json:
            try:
                content_data = json.loads(content_json)
                post["draftContent"] = content_data
            except json.JSONDecodeError:
                pass
        
        return json.dumps(post, ensure_ascii=False, indent=2)

    except Exception as e:
        logger.error(f"获取文章草稿出错：{e}", exc_info=True)
        error_result = ToolResult.error_result(f"错误：{str(e)}")
        return error_result.model_dump_json()


async def update_post_draft_tool(client: HaloClient, args: Dict[str, Any]) -> str:
    """更新文章草稿内容。"""
    try:
        validation = _validate_post_params(args, required_fields=["name", "content"])
        if not validation.success:
            return validation.model_dump_json()

        name = args.get("name")
        raw_content = args["content"]
        
        # 判定内容格式
        content_format = args.get("content_format", "AUTO").upper()
        if content_format == "AUTO":
            is_html = looks_like_html(raw_content)
            actual_format = "HTML" if is_html else "MARKDOWN"
        else:
            actual_format = content_format
            is_html = content_format == "HTML"
        
        if is_html:
            html_content = raw_content
        else:
            html_content = markdown_to_html(raw_content)

        content_update = {
            "raw": raw_content,
            "content": html_content,
            "rawType": actual_format,
        }

        logger.debug(f"更新文章草稿：{name}")

        await client.ensure_authenticated()
        
        # 尝试使用 Console API 更新内容
        try:
            await client.put(
                f"/apis/api.console.halo.run/v1alpha1/posts/{name}/content",
                json=content_update,
            )
        except Exception:
            # 备选：更新 post annotations
            post = await client.get(f"/apis/uc.api.content.halo.run/v1alpha1/posts/{name}")
            metadata = post.setdefault("metadata", {})
            annotations = metadata.setdefault("annotations", {})
            annotations["content.halo.run/content-json"] = json.dumps(content_update)
            await client.put(f"/apis/uc.api.content.halo.run/v1alpha1/posts/{name}", json=post)
        
        success_result = ToolResult.success_result(f"✓ 草稿更新成功！")
        return success_result.model_dump_json()

    except Exception as e:
        logger.error(f"更新草稿出错：{e}", exc_info=True)
        error_result = ToolResult.error_result(f"错误：{str(e)}")
        return error_result.model_dump_json()


# 工具定义
POST_TOOLS = [
    {
        "name": "list_my_posts",
        "description": "列出当前用户的所有文章，支持按发布状态、关键词和分类筛选。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "page": {"type": "number", "description": "页码（默认：0）", "default": 0},
                "size": {"type": "number", "description": "每页数量（默认：20）", "default": 20},
                "publish_phase": {
                    "type": "string",
                    "description": "按发布状态筛选：DRAFT、PENDING_APPROVAL、PUBLISHED、FAILED",
                    "enum": ["DRAFT", "PENDING_APPROVAL", "PUBLISHED", "FAILED"],
                },
                "keyword": {"type": "string", "description": "搜索关键词"},
                "category": {"type": "string", "description": "按分类名称筛选（包含子分类）"},
            },
        },
    },
    {
        "name": "get_post",
        "description": "获取指定文章的详细信息。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "文章名称/标识符（必填）"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "create_post",
        "description": "创建一篇新的文章。支持 Markdown 和 HTML 格式。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "文章标题（必填）"},
                "content": {"type": "string", "description": "文章内容（必填）"},
                "content_format": {
                    "type": "string",
                    "description": "内容格式：MARKDOWN、HTML 或 AUTO（默认：AUTO）",
                    "enum": ["MARKDOWN", "HTML", "AUTO"],
                    "default": "AUTO",
                },
                "slug": {"type": "string", "description": "URL 别名（不提供则自动生成）"},
                "excerpt": {"type": "string", "description": "文章摘要/简介"},
                "cover": {"type": "string", "description": "封面图片 URL"},
                "categories": {"type": "array", "items": {"type": "string"}, "description": "分类列表"},
                "tags": {"type": "array", "items": {"type": "string"}, "description": "标签列表"},
                "visible": {"type": "string", "enum": ["PUBLIC", "PRIVATE"], "default": "PUBLIC"},
                "allow_comment": {"type": "boolean", "default": True},
                "pinned": {"type": "boolean", "default": False},
                "priority": {"type": "number", "default": 0},
                "publish_immediately": {"type": "boolean", "default": False},
            },
            "required": ["title", "content"],
        },
    },
    {
        "name": "update_post",
        "description": "更新现有文章的元数据或内容。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "文章名称/标识符（必填）"},
                "title": {"type": "string", "description": "新标题"},
                "content": {"type": "string", "description": "新内容"},
                "content_format": {"type": "string", "enum": ["MARKDOWN", "HTML", "AUTO"]},
                "excerpt": {"type": "string", "description": "新摘要"},
                "cover": {"type": "string", "description": "新封面图片 URL"},
                "categories": {"type": "array", "items": {"type": "string"}},
                "tags": {"type": "array", "items": {"type": "string"}},
                "visible": {"type": "string", "enum": ["PUBLIC", "PRIVATE"]},
                "allow_comment": {"type": "boolean"},
                "pinned": {"type": "boolean"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "publish_post",
        "description": "发布草稿文章，使其公开可见。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "文章名称/标识符（必填）"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "unpublish_post",
        "description": "取消发布文章，将其转换回草稿状态。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "文章名称/标识符（必填）"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "delete_post",
        "description": "删除文章（移至回收站）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "文章名称/标识符（必填）"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "get_post_draft",
        "description": "获取文章的草稿版本及可编辑内容。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "文章名称/标识符（必填）"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "update_post_draft",
        "description": "更新文章草稿内容，不会发布。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "文章名称/标识符（必填）"},
                "content": {"type": "string", "description": "草稿内容（必填）"},
                "content_format": {"type": "string", "enum": ["MARKDOWN", "HTML", "AUTO"]},
            },
            "required": ["name", "content"],
        },
    },
]
