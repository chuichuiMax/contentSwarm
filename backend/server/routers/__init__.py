import os

from fastapi import APIRouter

from server.routers.auth_router import auth
from server.routers.agent_router import agent_router
from server.routers.chat_router import chat
from server.routers.dashboard_router import dashboard
from server.routers.auth_dept_router import department
from server.routers.mcp_router import mcp
from server.routers.model_provider_router import model_providers
from server.routers.skill_router import skills, user_skills
from server.routers.system_router import system
from server.routers.system_task_router import tasks
from server.routers.tool_router import tools
from server.routers.user_router import user_router
from server.routers.filesystem_router import filesystem_router
from server.routers.workspace_router import workspace
from server.routers.mention_router import mention_router
from server.routers.content_router import content
from server.routers.content_cover_router import content_covers
from server.routers.image_design_router import image_design
from server.routers.mp_image_design_router import mp_image_design
from server.routers.account_router import accounts
from server.routers.employee_router import employees
from server.routers.role_router import roles
from server.routers.content_type_router import content_types
from server.routers.creative_style_router import creative_styles
from server.routers.variable_router import content_variables
from server.routers.business_variable_router import content_business_variables
from server.routers.process_standard_router import content_process_standards
from server.routers.project_stage_router import content_project_stages
from server.routers.target_audience_router import content_target_audiences
from server.routers.resident_population_router import content_resident_populations
from server.routers.mp_router import mp
from server.routers.case_visit_router import case_visits
from server.routers.case_share_router import case_shares
from server.routers.requirement_list_router import requirement_lists
from server.routers.video_router import mp_video, video
from server.routers.material_library_router import material_library, public_share_router as public_share_router
from server.routers.material_audience_router import material_audiences
from server.routers.material_integration_router import material_integration
from server.routers.dangjia_router import dangjia
from server.routers.estate_building_router import estate_buildings
from server.routers.encyclopedia_router import encyclopedia

_LITE_MODE = os.environ.get("LITE_MODE", "").lower() in ("true", "1")

router = APIRouter()

# 基础系统接口：健康检查、配置、认证与聊天主链路。
router.include_router(system)  # /api/system/* 系统状态与全局配置
router.include_router(auth)  # /api/auth/* 登录与用户信息
router.include_router(agent_router)  # /api/agent/* 智能体管理与运行态
router.include_router(chat)  # /api/chat/* 对话线程、消息历史与附件

# 管理与工作台接口：后台任务、权限域以及工具体系配置。
router.include_router(dashboard)  # /api/dashboard/* 仪表盘聚合数据
router.include_router(department)  # /api/departments/* 部门与权限相关数据
router.include_router(tasks)  # /api/tasks/* 后台任务查询与管理
router.include_router(mcp)  # /api/system/mcp-servers/* MCP 服务管理
router.include_router(model_providers)  # /api/system/model-providers/* 独立模型配置
router.include_router(skills)  # /api/system/skills/* Skills 管理
router.include_router(user_skills)  # /api/skills/* 用户可用 Skills
router.include_router(tools)  # /api/system/tools/* 工具列表与配置
router.include_router(user_router)  # /api/user/* 用户级配置与凭据
router.include_router(filesystem_router)  # /api/viewer/filesystem/* 工作台文件系统视图
router.include_router(workspace)  # /api/workspace/* 用户个人工作区
router.include_router(mention_router)  # /api/mention/* 提及文件搜索接口
router.include_router(content)  # /api/content/* 通用内容策略工作台
router.include_router(content_covers)  # /api/content/covers/* 封面生成
router.include_router(image_design)  # /api/image-design/* 图片设计
router.include_router(mp_image_design)  # /api/mp/image-design/* 小程序图片设计
router.include_router(accounts)  # /api/accounts/* 内容发布账号管理
router.include_router(employees)  # /api/employees/* 内容发布员工管理
router.include_router(roles)  # /api/roles/* 内容发布角色与权限配置
router.include_router(content_types)  # /api/content-types/* 内容类型配置
router.include_router(creative_styles)  # /api/creative-styles/* 创作风格管理
router.include_router(content_target_audiences)  # /api/content-target-audiences/* 目标人群配置
router.include_router(content_resident_populations)  # /api/content-resident-populations/* 居住人口配置
router.include_router(content_variables)  # /api/content-variables/* 业务参数配置
router.include_router(content_business_variables)  # /api/content-business-variables/* 业务变量配置
router.include_router(content_process_standards)  # /api/content-process-standards/* 工艺类型列表
router.include_router(content_project_stages)  # /api/content-project-stages/* 项目阶段配置
router.include_router(material_library)  # /api/material-library/* 素材库
router.include_router(material_audiences)  # /api/material-audiences/* 企业图库受众
router.include_router(material_integration)  # /api/integrations/material-library/* 素材库对外只读
router.include_router(mp)  # /api/mp/* 获客小程序
router.include_router(case_visits)  # 访客预约与客资报表
router.include_router(case_shares)  # PC 案例分享统计
router.include_router(requirement_lists)  # PC / 公开访客提交 /api/requirement-lists/*
router.include_router(dangjia)  # /api/dangjia/* 当家外部内容接入
router.include_router(estate_buildings)  # /api/estate-buildings/* 楼盘管理
router.include_router(encyclopedia)  # /api/encyclopedia/* 鸿扬百科文档识别
router.include_router(video)  # /api/video/* 视频生产、配置与积分
router.include_router(mp_video)  # /api/mp/video/* 小程序视频生产

if not _LITE_MODE:
    from server.routers.graph_router import graph
    from server.routers.knowledge_router import knowledge
    from server.routers.knowledge_eval_router import evaluation

    # 知识库与图谱能力依赖较重，LITE 模式下跳过这组接口。
    router.include_router(knowledge)  # /api/knowledge/* 知识库管理与检索
    router.include_router(evaluation)  # /api/evaluation/* 知识库评估
    router.include_router(graph)  # /api/graph/* 图谱查询与管理
