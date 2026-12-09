"""Single-source command grammar registry, parameter metadata, and hint rendering."""

from __future__ import annotations

from dataclasses import dataclass

from .ui import Palette


@dataclass(frozen=True)
class ChoiceSpec:
    """One allowed enum choice and its concise explanation."""

    value: str
    summary: str


@dataclass(frozen=True)
class PositionalSpec:
    """Definition and user-facing meaning of one positional CLI argument."""

    name: str
    metavar: str
    summary: str
    required: bool = True
    default_hint: str = ""
    value_kind: str = "text"  # "dir" | "task" | "text"


@dataclass(frozen=True)
class OptionSpec:
    """Definition and user-facing meaning of one CLI flag/option."""

    flags: tuple[str, ...]
    summary: str
    metavar: str = ""
    default_hint: str = ""
    required: bool = False
    group: str = "专用选项"
    choices: tuple[ChoiceSpec, ...] = ()
    value_kind: str = "flag"  # "flag" | "dir" | "path" | "layers" | "choice" | "text" | "int"
    takes_value: bool = True
    deprecated_flags: tuple[str, ...] = ()
    action: str = "store"  # "store" | "store_true" | "append" | "nargs_plus" | "bool_pair"

    @property
    def primary_flag(self) -> str:
        for flag in self.flags:
            if flag.startswith("--"):
                return flag
        return self.flags[0]


@dataclass(frozen=True)
class CommandSpec:
    """Single source of truth for one canonical CLI `<domain> <action>` command."""

    domain: str
    action: str
    summary: str
    aliases: tuple[str, ...] = ()
    positionals: tuple[PositionalSpec, ...] = ()
    options: tuple[OptionSpec, ...] = ()
    examples: tuple[str, ...] = ()
    top_level_shortcut: bool = False
    legacy_commands: tuple[str, ...] = ()

    @property
    def canonical_name(self) -> str:
        return f"{self.domain} {self.action}"


DOMAIN_SUMMARIES: dict[str, str] = {
    "project": "项目装配、状态诊断、同步升级、重装、备份与移除",
    "task": "单任务建单、删除、导包、交接校验、CEO 审批/签收与机器门禁",
    "profile": "声明式 Profile 模板校验、发现与初始化",
}

REPL_SESSION_SUMMARIES: dict[str, tuple[str, str]] = {
    "help": ("/help [域|命令]", "查看命令总览，或指定查看参数明细卡片（如 /help task accept）"),
    "project": ("/project [dir|动作]", "绑定默认活动项目路径；无参显示当前目录；接动作执行 project 命令"),
    "wizard": ("/wizard", "启动交互式装配/同步/重装/备份/移除向导"),
    "clear": ("/clear", "清空终端屏幕"),
    "quit": ("/quit", "退出交互终端（别名 /exit, /q）"),
}

_LEVEL_CHOICES: tuple[ChoiceSpec, ...] = (
    ChoiceSpec("L0", "极简直派通道（跳过 Plan，直接施工与快速验收）"),
    ChoiceSpec("L1", "标准双会话通道（默认：Planner + Worker + 机器门禁）"),
    ChoiceSpec("L2", "高风险复杂度通道（默认开启独立 Watchdog 语义审计）"),
    ChoiceSpec("L3", "关键发布/跨模块通道（最严格审计与门禁要求）"),
)

_RISK_CHOICES: tuple[ChoiceSpec, ...] = (
    ChoiceSpec("R0", "极低风险（纯文案/注释或无副作用微调）"),
    ChoiceSpec("R1", "常规可控风险（单模块逻辑/常规测试可覆盖）"),
    ChoiceSpec("R2", "较高风险（跨边界、并发/状态机或核心规则重构）"),
    ChoiceSpec("R3", "高危关键变更（关键内核、持久化兼容或发布级风险）"),
)

_VALIDATE_ROLE_CHOICES: tuple[ChoiceSpec, ...] = (
    ChoiceSpec("planner", "规划前校验：检查 TaskBrief 等规划输入件是否齐备"),
    ChoiceSpec("worker", "施工交接校验（默认）：检查 APPROVED Plan、ApprovalRecord 与边界"),
    ChoiceSpec("watchdog", "审计阶段校验：检查 Worker 报告、门禁验收与 Diff 边界"),
    ChoiceSpec("archive", "归档前终检：检查签收、证据与台账一致性"),
)

_STAGE_ROLE_CHOICES: tuple[ChoiceSpec, ...] = (
    ChoiceSpec("planner", "导出规划期网页包（默认）"),
    ChoiceSpec("secretary", "导出知识整理期网页包"),
    ChoiceSpec("worker", "导出施工期最小白名单网页包（严守禁读规则）"),
    ChoiceSpec("watchdog", "导出 L2 独立审计网页包"),
)

_DECISION_CHOICES: tuple[ChoiceSpec, ...] = (
    ChoiceSpec("ACCEPT", "通过签收，自动归档 ProjectBoard 并追加 Metrics 统计"),
    ChoiceSpec("ACCEPT_WITH_FOLLOW_UP", "带后续改进项通过（需在 --note 说明跟进事项）"),
    ChoiceSpec("REJECT", "驳回返工，保留在活跃队列等待下一轮修复"),
)

# Shared common option definitions
_OPT_DRY_RUN = OptionSpec(
    ("-n", "--dry-run"),
    "仅预演并预览影响清单，不修改磁盘文件",
    group="通用控制",
    takes_value=False,
    action="store_true",
)
_OPT_YES = OptionSpec(
    ("-y", "--yes"),
    "跳过交互确认提示，直接执行写盘操作",
    group="通用控制",
    takes_value=False,
    action="store_true",
)
_OPT_JSON = OptionSpec(
    ("--json",),
    "以结构化 JSON 格式输出（便于脚本/CI 解析）",
    group="通用控制",
    takes_value=False,
    action="store_true",
)
_OPT_FORCE = OptionSpec(
    ("-f", "--force"),
    "允许覆盖已有审批/签收决定或强制执行",
    group="通用控制",
    takes_value=False,
    action="store_true",
)
_OPT_ALLOW_DIRTY = OptionSpec(
    ("--allow-dirty",),
    "允许在存在未提交改动的 Git 工作区中继续操作",
    group="安全开关",
    takes_value=False,
    action="store_true",
)
_OPT_ACCEPT_PROTECTED = OptionSpec(
    ("--accept-protected",),
    "确认接受对受保护文件/规则（依赖、配置、资产）的变更",
    group="安全开关",
    takes_value=False,
    action="store_true",
)
_OPT_PROFILE_ROOT = OptionSpec(
    ("--profile-root",),
    "追加外部自定义 profile 搜索根目录（可重复传入）",
    metavar="DIR",
    value_kind="dir",
    action="append",
)
_OPT_KIT_ROOT = OptionSpec(
    ("--kit-root",),
    "指定套件源目录（用于项目外触发 sync/reinstall 时定位源）",
    metavar="DIR",
    value_kind="dir",
    deprecated_flags=("--from",),
)
_OPT_BACKUP_TO = OptionSpec(
    ("--backup-to",),
    "指定备份输出目录或 .zip 压缩包路径",
    metavar="PATH",
    value_kind="path",
)
_OPT_UPDATE_SEEDED = OptionSpec(
    ("--update-seeded",),
    "同步或覆盖尚未被用户修改过的 SEEDED 初始模板",
    takes_value=False,
    deprecated_flags=("--with-seeded",),
    action="store_true",
)
_OPT_GIT_TRACK = OptionSpec(
    ("--git-track", "--no-git-track"),
    "是否在 Git 中追踪工作流文件（--no-git-track 将忽略工作流目录）",
    group="安全开关",
    takes_value=False,
    deprecated_flags=("--git-track-workflow", "--no-git-track-workflow"),
    action="bool_pair",
)
_OPT_GIT_LFS = OptionSpec(
    ("--git-lfs", "--no-git-lfs"),
    "为 Unity 二进制资产启用 Git LFS 规则（默认关闭）",
    group="安全开关",
    takes_value=False,
    action="bool_pair",
)
_OPT_PROJECT = OptionSpec(
    ("-p", "--project"),
    "目标项目根目录（当 <task> 仅传 tsk-NN 短 ID 时用于定位）",
    metavar="DIR",
    default_hint="当前目录（或 REPL 已绑定项目）",
    value_kind="dir",
)

COMMAND_SPECS: tuple[CommandSpec, ...] = (
    # --- project domain ---
    CommandSpec(
        domain="project",
        action="create",
        summary="在空目录或 Unity Hub 空工程中初始化工作流装配",
        legacy_commands=("create",),
        positionals=(
            PositionalSpec("path", "<path>", "待新建或初始化的项目根目录", required=True, value_kind="dir"),
        ),
        options=(
            OptionSpec(("--layers",), "装配层组合（逗号分隔，如 core,generic,python）", metavar="LAYERS", value_kind="layers", action="append"),
            OptionSpec(("--name",), "项目显示名称（写入 Profile 与文档标题）", metavar="NAME"),
            OptionSpec(("--variable",), "覆盖模板变量（格式 key=value，可多次传入）", metavar="KEY=VAL", action="append"),
            _OPT_PROFILE_ROOT,
            OptionSpec(("--git-init",), "若目标尚无 Git 仓库则自动执行 git init -b main", group="安全开关", takes_value=False, action="store_true"),
            OptionSpec(("--install-python-deps",), "装配含 python 层时自动运行 uv sync", group="安全开关", takes_value=False, action="store_true"),
            _OPT_GIT_TRACK,
            _OPT_GIT_LFS,
            _OPT_ALLOW_DIRTY,
            _OPT_ACCEPT_PROTECTED,
            _OPT_DRY_RUN,
            _OPT_YES,
            _OPT_JSON,
        ),
        examples=(
            'workflow-cli project create ../my-app --layers core,generic,python -y',
            'workflow-cli project create ../my-game --layers core,generic,unity2d --git-lfs -y',
        ),
    ),
    CommandSpec(
        domain="project",
        action="attach",
        summary="向已有代码库装配工作流，或对已装配项目追加非 starter 层",
        legacy_commands=("attach",),
        positionals=(
            PositionalSpec("path", "<path>", "已有代码库或 Unity 工程根目录", required=True, value_kind="dir"),
        ),
        options=(
            OptionSpec(("--layers",), "装配层组合（逗号分隔，如 core,generic,python）", metavar="LAYERS", value_kind="layers", action="append"),
            OptionSpec(("--add-layers",), "为已装配项目增量追加非 starter 层（如 unity2d）", metavar="LAYERS", value_kind="layers", action="append"),
            OptionSpec(("--name",), "项目名称（首次 attach 时生效）", metavar="NAME"),
            OptionSpec(("--variable",), "覆盖模板变量（格式 key=value，可多次传入）", metavar="KEY=VAL", action="append"),
            _OPT_PROFILE_ROOT,
            OptionSpec(("--git-init",), "若尚无 Git 仓库则执行 git init -b main", group="安全开关", takes_value=False, action="store_true"),
            OptionSpec(("--install-python-deps",), "运行 uv sync 安装 Python 依赖", group="安全开关", takes_value=False, action="store_true"),
            _OPT_GIT_TRACK,
            _OPT_GIT_LFS,
            _OPT_ALLOW_DIRTY,
            _OPT_ACCEPT_PROTECTED,
            _OPT_DRY_RUN,
            _OPT_YES,
            _OPT_JSON,
        ),
        examples=(
            "workflow-cli project attach ../existing-repo --layers core,generic,python -y",
            "workflow-cli project attach ../existing-repo --add-layers python -y",
        ),
    ),
    CommandSpec(
        domain="project",
        action="status",
        summary="只读检查项目托管文件与 SEEDED 模板的完整性及漂移状态",
        top_level_shortcut=True,
        legacy_commands=("status",),
        positionals=(
            PositionalSpec("path", "[path]", "目标项目根目录", required=False, default_hint=".", value_kind="dir"),
        ),
        options=(_OPT_JSON,),
        examples=(
            "workflow-cli project status .",
            "workflow-cli status ../my-app --json",
        ),
    ),
    CommandSpec(
        domain="project",
        action="doctor",
        summary="运行离线完整性自检（锁文件、技能完整性、托管块与模板校验）",
        top_level_shortcut=True,
        legacy_commands=("doctor",),
        positionals=(
            PositionalSpec("path", "[path]", "目标项目根目录", required=False, default_hint=".", value_kind="dir"),
        ),
        options=(_OPT_JSON,),
        examples=(
            "workflow-cli project doctor .",
            "workflow-cli doctor ../my-app --json",
        ),
    ),
    CommandSpec(
        domain="project",
        action="sync",
        summary="检查或同步工作流套件更新（默认仅预览差异，传入 --apply 写入）",
        legacy_commands=("sync",),
        positionals=(
            PositionalSpec("path", "[path]", "目标项目根目录", required=False, default_hint=".", value_kind="dir"),
        ),
        options=(
            OptionSpec(("--apply",), "实际将检测到的套件更新写入磁盘（默认仅检查预览）", takes_value=False, deprecated_flags=("--check",), action="store_true"),
            OptionSpec(("--diff",), "输出待更新托管文件的文本差异（unified diff）", takes_value=False, action="store_true"),
            _OPT_UPDATE_SEEDED,
            _OPT_KIT_ROOT,
            _OPT_PROFILE_ROOT,
            _OPT_ALLOW_DIRTY,
            _OPT_ACCEPT_PROTECTED,
            _OPT_JSON,
        ),
        examples=(
            "workflow-cli project sync . --diff",
            "workflow-cli project sync . --apply --update-seeded",
        ),
    ),
    CommandSpec(
        domain="project",
        action="reinstall",
        summary="保留业务代码，清理旧残留并按指定层重新装配工作流文件",
        legacy_commands=("reinstall",),
        positionals=(
            PositionalSpec("path", "<path>", "待重装的项目根目录", required=True, value_kind="dir"),
        ),
        options=(
            OptionSpec(("--layers",), "覆盖重装后的装配层组合", metavar="LAYERS", value_kind="layers", action="append"),
            OptionSpec(("--name",), "覆盖项目名称", metavar="NAME"),
            OptionSpec(("--variable",), "模板变量（key=value，可多次传入）", metavar="KEY=VAL", action="append"),
            _OPT_PROFILE_ROOT,
            _OPT_KIT_ROOT,
            _OPT_GIT_TRACK,
            _OPT_GIT_LFS,
            _OPT_UPDATE_SEEDED,
            OptionSpec(("--backup",), "重装执行前先备份当前工作流资产", takes_value=False, action="store_true"),
            _OPT_BACKUP_TO,
            _OPT_ALLOW_DIRTY,
            _OPT_ACCEPT_PROTECTED,
            _OPT_DRY_RUN,
            _OPT_YES,
            _OPT_JSON,
        ),
        examples=(
            "workflow-cli project reinstall ../my-app --layers core,generic,python -n",
            "workflow-cli project reinstall ../my-app --backup --update-seeded -y",
        ),
    ),
    CommandSpec(
        domain="project",
        action="backup",
        summary="打包备份项目中的工作流文件、台账与上下文目录",
        legacy_commands=("backup",),
        positionals=(
            PositionalSpec("path", "[path]", "目标项目根目录", required=False, default_hint=".", value_kind="dir"),
        ),
        options=(
            OptionSpec(
                ("--backup-to",),
                "指定备份输出目录或 .zip 压缩包路径",
                metavar="PATH",
                value_kind="path",
                deprecated_flags=("--to",),
            ),
            _OPT_DRY_RUN,
            _OPT_JSON,
        ),
        examples=(
            "workflow-cli project backup . -n",
            "workflow-cli project backup ../my-app --backup-to ../backups/wf.zip",
        ),
    ),
    CommandSpec(
        domain="project",
        action="remove",
        summary="从项目中安全移除工作流托管文件（保留业务代码与用户规则）",
        legacy_commands=("remove",),
        positionals=(
            PositionalSpec("path", "<path>", "待移除工作流的项目根目录", required=True, value_kind="dir"),
        ),
        options=(
            OptionSpec(("--keep-context",), "保留 AgentContext/ 台账与知识文档，仅移除托管骨架与脚本", takes_value=False, action="store_true"),
            OptionSpec(("--backup",), "删除前先创建备份包", takes_value=False, action="store_true"),
            _OPT_BACKUP_TO,
            _OPT_ALLOW_DIRTY,
            _OPT_DRY_RUN,
            _OPT_YES,
            _OPT_JSON,
        ),
        examples=(
            "workflow-cli project remove ../my-app -n",
            "workflow-cli project remove ../my-app --keep-context --backup -y",
        ),
    ),
    # --- task domain ---
    CommandSpec(
        domain="task",
        action="list",
        summary="列出项目中所有 tsk-NN 任务、级别与当前状态",
        aliases=("ls",),
        positionals=(
            PositionalSpec("project", "[project]", "目标项目根目录", required=False, default_hint=".", value_kind="dir"),
        ),
        options=(_OPT_JSON,),
        examples=(
            "workflow-cli task list",
            "workflow-cli task list ../my-app --json",
        ),
    ),
    CommandSpec(
        domain="task",
        action="new",
        summary="创建新任务（L0/L1/L2/L3），填充 Base Commit 与 Profile 并登记 ProjectBoard",
        legacy_commands=("new-task",),
        positionals=(
            PositionalSpec("project", "[project]", "目标项目根目录", required=False, default_hint=".", value_kind="dir"),
        ),
        options=(
            OptionSpec(("-t", "--title"), "任务标题/目标摘要（写入 TaskBrief 与 ProjectBoard）", metavar="TEXT"),
            OptionSpec(
                ("-l", "--level"),
                "任务等级：L0(直派) / L1(默认双会话) / L2(复杂+Watchdog) / L3(关键发布)",
                metavar="LEVEL",
                default_hint="L1",
                choices=_LEVEL_CHOICES,
                value_kind="choice",
                deprecated_flags=("--l0", "--l2"),
            ),
            OptionSpec(
                ("-r", "--risk"),
                "初始风险等级（未传时自动与任务等级对齐）",
                metavar="RISK",
                default_hint="与 --level 对齐",
                choices=_RISK_CHOICES,
                value_kind="choice",
            ),
            OptionSpec(
                ("--gate",),
                "L0 单行验证门禁命令（或 MANUAL: ...；未传时 L0 默认按标题生成 MANUAL 验收）",
                metavar="CMD",
            ),
            OptionSpec(
                ("--scope",),
                "L0 允许写入路径或 glob（可重复传入，默认生成 ALLOW 边界允许改与建）",
                metavar="PATH",
                value_kind="path",
                action="append",
            ),
            OptionSpec(
                ("--forbidden",),
                "L0 禁止触碰路径或 glob（可重复传入；未传时使用默认安全基线）",
                metavar="PATH",
                value_kind="path",
                action="append",
            ),
            _OPT_JSON,
        ),
        examples=(
            'workflow-cli task new -t "修复登录边界检验"',
            'workflow-cli task new -l L2 -r R2 -t "重构并发调度器"',
            'workflow-cli task new -l L0 -t "补录前端截图" --scope "docs/reports/**" --gate "pytest -q"',
        ),
    ),
    CommandSpec(
        domain="task",
        action="rm",
        summary="安全删除指定任务目录并同步清理 ProjectBoard 与 Metrics 台账",
        aliases=("delete",),
        legacy_commands=("delete-task", "rm-task"),
        positionals=(
            PositionalSpec("task_dir", "<task>", "任务 ID（如 tsk-02）或任务目录路径", required=True, value_kind="task"),
        ),
        options=(
            _OPT_PROJECT,
            OptionSpec(("--keep-metrics",), "保留 Workflow/Metrics.md 中该任务的历史统计行", takes_value=False, action="store_true"),
            _OPT_DRY_RUN,
            _OPT_YES,
            _OPT_JSON,
        ),
        examples=(
            "workflow-cli task rm tsk-02 -n",
            "workflow-cli task rm tsk-02 --keep-metrics -y",
        ),
    ),
    CommandSpec(
        domain="task",
        action="stage",
        summary="按需导出网页端 Chat 投喂包（FeedDrop/），或追加 NeedFiles 补料轮",
        legacy_commands=("stage",),
        positionals=(
            PositionalSpec("task_dir", "<task>", "任务 ID（如 tsk-01）或任务目录路径", required=True, value_kind="task"),
        ),
        options=(
            _OPT_PROJECT,
            OptionSpec(("--chat",), "显式导出网页端 Chat 上下文投喂包（附带 AGENTS、SKILL 与知识白名单）", takes_value=False, action="store_true"),
            OptionSpec(
                ("--role",),
                "导包目标角色（决定最小白名单裁剪范围）",
                metavar="ROLE",
                default_hint="planner",
                choices=_STAGE_ROLE_CHOICES,
                value_kind="choice",
            ),
            OptionSpec(("--advisors",), "追加打包规划期顾问技能（如 software-architect）", metavar="SKILL", action="nargs_plus"),
            OptionSpec(("--files",), "加入 L3 上下文的源文件路径列表", metavar="FILE", value_kind="path", action="nargs_plus"),
            OptionSpec(("--from-list",), "从文本文件读取待加入 L3 的源文件清单", metavar="FILE", value_kind="path"),
            OptionSpec(("--append",), "追加下一个 NeedFiles/RoundNN 补料轮（需配合 --reason）", takes_value=False, action="store_true"),
            OptionSpec(("--reason",), "配合 --append 记录本轮缺漏上下文与未知项说明", metavar="TEXT"),
            OptionSpec(("--no-chat-safe",), "保留原始冷门扩展名，不额外附加 .txt 后缀", takes_value=False, action="store_true"),
            OptionSpec(("--git-diff",), "附带近期 Git log 条数（传 0 关闭）", metavar="N", default_hint="5", value_kind="int"),
            OptionSpec(("--budget-limit",), "总 Token 预算告警阈值", metavar="N", default_hint="150000", value_kind="int"),
            _OPT_JSON,
        ),
        examples=(
            "workflow-cli task stage tsk-01 --chat --role planner",
            "workflow-cli task stage tsk-01 --append --reason '补充状态机源码' --files src/fsm.py",
        ),
    ),
    CommandSpec(
        domain="task",
        action="validate",
        summary="确定性校验任务交接包、证据章节与 Diff 范围",
        legacy_commands=("validate",),
        positionals=(
            PositionalSpec("task_dir", "<task>", "任务 ID（如 tsk-01）或任务目录（使用 --list 时可省略）", required=False, value_kind="task"),
        ),
        options=(
            _OPT_PROJECT,
            OptionSpec(
                ("--role",),
                "按目标阶段校验所需凭证与交付结构",
                metavar="ROLE",
                default_hint="worker",
                choices=_VALIDATE_ROLE_CHOICES,
                value_kind="choice",
                deprecated_flags=("--for",),
            ),
            OptionSpec(
                ("-l", "--level"),
                "指定校验级别（传入 L0 时启用极简快速通道规则）",
                metavar="LEVEL",
                default_hint="L1",
                choices=_LEVEL_CHOICES,
                value_kind="choice",
                deprecated_flags=("--l0",),
            ),
            OptionSpec(("--list",), "仅列出指定 --role 与级别下须检查的凭证清单", takes_value=False, action="store_true"),
            _OPT_JSON,
        ),
        examples=(
            "workflow-cli task validate tsk-01 --role planner",
            "workflow-cli task validate --list --role watchdog",
        ),
    ),
    CommandSpec(
        domain="task",
        action="approve",
        summary="CEO 审批最新 Plan，翻转 APPROVED 并生成 ApprovalRecord 与刷新看板",
        legacy_commands=("approve",),
        positionals=(
            PositionalSpec("task_dir", "<task>", "任务 ID（如 tsk-01）或任务目录路径", required=True, value_kind="task"),
        ),
        options=(
            _OPT_PROJECT,
            OptionSpec(("--plan",), "指定待批准 Plan 版本（须为最新一版，如 v01）", metavar="vNN"),
            OptionSpec(("--conditions",), "附加审批约束（传入后 Decision 自动记为 APPROVED WITH CONDITIONS）", metavar="TEXT"),
            OptionSpec(("--approver",), "批准人签名（默认读取 git user.name 或 CEO）", metavar="NAME"),
            OptionSpec(
                ("--watchdog", "--no-watchdog"),
                "临时覆盖验证模式：开启 L2 独立 Watchdog（AI_WATCHDOG）或降为仅机器门禁（MACHINE_GATE）",
                takes_value=False,
                action="bool_pair",
            ),
            _OPT_FORCE,
            _OPT_YES,
            _OPT_JSON,
        ),
        examples=(
            "workflow-cli task approve tsk-01 -y",
            'workflow-cli task approve tsk-01 --watchdog --conditions "禁止改动 public API"',
        ),
    ),
    CommandSpec(
        domain="task",
        action="verify",
        summary="0-Token 实跑 BuildAndTest 门禁与 Git Diff 边界审计，生成 Acceptance",
        legacy_commands=("verify",),
        positionals=(
            PositionalSpec("task_dir", "<task>", "任务 ID（如 tsk-01）或任务目录路径", required=True, value_kind="task"),
        ),
        options=(
            _OPT_PROJECT,
            OptionSpec(
                ("-l", "--level"),
                "任务等级（传入 L0 时跳过 Plan/Approval 校验，直接核验报告与门禁）",
                metavar="LEVEL",
                default_hint="自动/L1",
                choices=_LEVEL_CHOICES,
                value_kind="choice",
                deprecated_flags=("--l0",),
            ),
            OptionSpec(("--timeout",), "单条门禁命令超时时间（秒）", metavar="SEC", default_hint="300", value_kind="int"),
            OptionSpec(("-n", "--dry-run"), "仅解析待跑命令与 Git Diff 范围，不执行命令也不写文件", group="通用控制", takes_value=False, action="store_true"),
            _OPT_JSON,
        ),
        examples=(
            "workflow-cli task verify tsk-01",
            "workflow-cli task verify tsk-01 -l L0 -n",
        ),
    ),
    CommandSpec(
        domain="task",
        action="accept",
        summary="CEO 终审签收任务结论，并自动更新 ProjectBoard 与 Workflow/Metrics",
        legacy_commands=("accept",),
        positionals=(
            PositionalSpec("task_dir", "<task>", "任务 ID（如 tsk-01）或任务目录路径", required=True, value_kind="task"),
        ),
        options=(
            _OPT_PROJECT,
            OptionSpec(
                ("-d", "--decision"),
                "CEO 终审签收结论（必填）",
                metavar="CONCLUSION",
                required=True,
                choices=_DECISION_CHOICES,
                value_kind="choice",
            ),
            OptionSpec(("--note",), "CEO 终审备注或后续跟进说明", metavar="TEXT"),
            OptionSpec(("--ac",), "显式覆盖某条 Acceptance Criteria 结论（如 --ac AC-02=FAIL，可多次）", metavar="ID=RES", action="append"),
            OptionSpec(
                ("-l", "--level"),
                "任务等级（传入 L0 时启用 L0 快速通道签收）",
                metavar="LEVEL",
                default_hint="自动/L1",
                choices=_LEVEL_CHOICES,
                value_kind="choice",
                deprecated_flags=("--l0",),
            ),
            _OPT_FORCE,
            _OPT_YES,
            _OPT_JSON,
        ),
        examples=(
            'workflow-cli task accept tsk-01 -d ACCEPT --note "门禁全绿" -y',
            'workflow-cli task accept tsk-01 -d REJECT --note "补充边界测试"',
        ),
    ),
    # --- profile domain ---
    CommandSpec(
        domain="profile",
        action="list",
        summary="列出套件内置及自定义路径下发现的所有可用 Profile 层",
        options=(_OPT_PROFILE_ROOT, _OPT_JSON),
        examples=("workflow-cli profile list",),
    ),
    CommandSpec(
        domain="profile",
        action="validate",
        summary="校验自定义 Profile 目录的清单结构与源文件声明",
        positionals=(
            PositionalSpec("path", "<path>", "待校验的 profile 目录路径", required=True, value_kind="dir"),
        ),
        options=(_OPT_JSON,),
        examples=("workflow-cli profile validate ./my-profile",),
    ),
    CommandSpec(
        domain="profile",
        action="init",
        summary="在空目录初始化自定义 Profile 脚手架",
        positionals=(
            PositionalSpec("path", "<path>", "待初始化的空目录路径", required=True, value_kind="dir"),
        ),
        options=(
            OptionSpec(("--id",), "新建 Profile 唯一标识符（匹配 ^[a-z][a-z0-9-]*$）", metavar="ID", required=True),
            _OPT_JSON,
        ),
        examples=("workflow-cli profile init ./profiles/team-extra --id team-extra",),
    ),
)

COMMAND_SPEC_MAP: dict[tuple[str, str], CommandSpec] = {}
DOMAIN_ACTION_MAP: dict[str, list[CommandSpec]] = {"project": [], "task": [], "profile": []}
LEGACY_TO_CANONICAL: dict[str, tuple[str, str]] = {}

for _spec in COMMAND_SPECS:
    COMMAND_SPEC_MAP[(_spec.domain, _spec.action)] = _spec
    DOMAIN_ACTION_MAP.setdefault(_spec.domain, []).append(_spec)
    for _alias in _spec.aliases:
        COMMAND_SPEC_MAP[(_spec.domain, _alias)] = _spec
    for _legacy in _spec.legacy_commands:
        LEGACY_TO_CANONICAL[_legacy] = (_spec.domain, _spec.action)


def find_command_spec(domain: str, action: str) -> CommandSpec | None:
    return COMMAND_SPEC_MAP.get((domain.lower(), action.lower()))


def resolve_tokens_to_spec(tokens: list[str]) -> tuple[CommandSpec | None, str | None, list[str]]:
    """Resolve user tokens into (CommandSpec, domain_only_if_incomplete, remaining_args)."""
    if not tokens:
        return None, None, []
    head = tokens[0].lstrip("/").lower()
    if head in DOMAIN_SUMMARIES:
        if len(tokens) == 1:
            return None, head, []
        action = tokens[1].lower()
        spec = COMMAND_SPEC_MAP.get((head, action))
        if spec is not None:
            return spec, head, tokens[2:]
        return None, head, tokens[1:]
    canonical = LEGACY_TO_CANONICAL.get(head)
    if canonical is not None:
        return COMMAND_SPEC_MAP.get(canonical), canonical[0], tokens[1:]
    return None, None, tokens[1:]


def find_option_spec(spec: CommandSpec, flag: str) -> OptionSpec | None:
    target = flag.split("=", 1)[0]
    for opt in spec.options:
        if target in opt.flags or target in opt.deprecated_flags:
            return opt
    return None


def _format_usage_line(spec: CommandSpec, *, in_repl: bool = False) -> str:
    prefix = f"/{spec.domain} {spec.action}" if in_repl else f"workflow-cli {spec.domain} {spec.action}"
    parts = [prefix]
    for pos in spec.positionals:
        parts.append(pos.metavar)
    required_opts = [opt for opt in spec.options if opt.required]
    for opt in required_opts:
        if opt.takes_value and opt.metavar:
            parts.append(f"{opt.primary_flag} <{opt.metavar.strip('<>')}>")
        else:
            parts.append(opt.primary_flag)
    if len(spec.options) > len(required_opts):
        parts.append("[选项]")
    return " ".join(parts)


def render_command_card(
    spec: CommandSpec,
    palette: Palette,
    *,
    in_repl: bool = False,
    highlight_flag: str | None = None,
) -> str:
    """Render a structured parameter-meaning card for `/help <cmd>`, `?`, `--help`, and errors."""
    lines: list[str] = [
        f"{palette.bold(spec.canonical_name)} — {spec.summary}",
        f"{palette.meta('用法:')} {_format_usage_line(spec, in_repl=in_repl)}",
    ]
    if spec.legacy_commands:
        lines.append(palette.muted(f"兼容旧命令: {', '.join(spec.legacy_commands)}"))

    if spec.positionals:
        lines.append("")
        lines.append(palette.meta("位置参数:"))
        for pos in spec.positionals:
            tags: list[str] = ["必填" if pos.required else "可选"]
            if pos.default_hint:
                tags.append(f"默认: {pos.default_hint}")
            tag_text = palette.hint(f"[{' / '.join(tags)}]") if pos.required else palette.muted(f"[{' / '.join(tags)}]")
            lines.append(f"  {palette.info(f'{pos.metavar:<16}')} {tag_text} {pos.summary}")

    grouped: dict[str, list[OptionSpec]] = {}
    for opt in spec.options:
        grouped.setdefault(opt.group, []).append(opt)

    for group_name, opts in grouped.items():
        lines.append("")
        lines.append(palette.meta(f"{group_name}:"))
        for opt in opts:
            flag_str = ", ".join(opt.flags)
            if opt.takes_value and opt.metavar:
                flag_str = f"{flag_str} <{opt.metavar.strip('<>')}>"
            tags: list[str] = []
            if opt.required:
                tags.append("必填")
            if opt.default_hint:
                tags.append(f"默认: {opt.default_hint}")
            if opt.deprecated_flags:
                tags.append(f"兼容旧名: {'/'.join(opt.deprecated_flags)}")
            prefix_tag = f"[{', '.join(tags)}] " if tags else ""
            is_hi = bool(highlight_flag and (highlight_flag in opt.flags or highlight_flag in opt.deprecated_flags))
            styled_flag = palette.warn(f"{flag_str:<28}") if is_hi else palette.info(f"{flag_str:<28}")
            lines.append(f"  {styled_flag} {prefix_tag}{opt.summary}")
            for choice in opt.choices:
                lines.append(f"    {palette.muted(f'· {choice.value:<22}')} {choice.summary}")

    if spec.examples:
        lines.append("")
        lines.append(palette.meta("常用示例:"))
        for ex in spec.examples:
            shown = "/" + ex.removeprefix("workflow-cli ") if in_repl else ex
            lines.append(f"  {palette.muted('$')} {shown}")

    return "\n".join(lines)


def format_toolbar_hint(raw_text: str) -> str:
    """Build a concise 1-2 line parameter-meaning hint for the live REPL bottom toolbar."""
    stripped = raw_text.lstrip()
    if not stripped or stripped == "/":
        return (
            "[/] 命令前缀  [Tab] 补全  [Space] 实时参数含义  [?] 完整参数卡  "
            "[/help <域> <动作>] 手册  [/quit] 退出"
        )

    trailing_space = raw_text.endswith(" ")
    tokens = stripped.split()
    if not tokens:
        return "[/] 命令前缀  [Tab] 补全  [/help] 帮助"

    head = tokens[0].lstrip("/").lower()
    if len(tokens) == 1 and not trailing_space:
        if head in REPL_SESSION_SUMMARIES:
            usage, desc = REPL_SESSION_SUMMARIES[head]
            return f"{usage} — {desc}"
        if head in DOMAIN_SUMMARIES:
            actions = " | ".join(f"{s.action}" for s in DOMAIN_ACTION_MAP[head])
            return f"/{head} <动作> — {DOMAIN_SUMMARIES[head]}  │ 可选动作: {actions}"
        spec = None
        if head in LEGACY_TO_CANONICAL:
            spec = COMMAND_SPEC_MAP.get(LEGACY_TO_CANONICAL[head])
        if spec is not None:
            return f"{spec.canonical_name}（旧别名 /{head}）— {spec.summary} │ [Space] 看参数含义"
        matches = [f"/{d}" for d in DOMAIN_SUMMARIES if d.startswith(head)] + [
            f"/{r}" for r in REPL_SESSION_SUMMARIES if r.startswith(head)
        ]
        if matches:
            return f"相近命令: {'  '.join(matches[:6])}  │ [Tab] 补全  [/help] 总览"
        return "[Tab] 补全命令  [?] 当前页参数卡  [/help] 查看全部命令"

    if head == "help" and len(tokens) >= 1:
        return "/help [域|命令] — 例如 /help task | /help task accept | /help project sync"
    if head == "project" and len(tokens) >= 2 and tokens[1].lower() not in COMMAND_SPEC_MAP and ("project", tokens[1].lower()) not in COMMAND_SPEC_MAP:
        second = tokens[1].lower()
        if not any(a.startswith(second) for a in ("create", "attach", "status", "doctor", "sync", "reinstall", "backup", "remove")):
            return "/project <目录> — 将目录绑定为 REPL 默认项目 │ 或输入 /project <create|status|sync|...> 执行操作"

    spec, domain_only, rest = resolve_tokens_to_spec(tokens)
    if spec is None and domain_only is not None:
        actions_desc = " │ ".join(f"{s.action}:{s.summary[:10]}" for s in DOMAIN_ACTION_MAP.get(domain_only, []))
        return f"/{domain_only} <动作> — {actions_desc}"
    if spec is None:
        return "[?] 查看提示  [/help] 帮助  [Tab] 补全"

    # Check if user is right after a value-taking flag or typing a flag
    cur_token = "" if trailing_space else (rest[-1] if rest else "")
    prev_token = (
        rest[-1]
        if (trailing_space and rest)
        else (rest[-2] if len(rest) >= 2 else "")
    )
    if prev_token.startswith("-"):
        opt = find_option_spec(spec, prev_token)
        if opt is not None and opt.takes_value:
            if opt.choices:
                choices_txt = " | ".join(f"{c.value}={c.summary.split('（')[0]}" for c in opt.choices)
                return f"参数 {opt.primary_flag} <{opt.metavar}>: {opt.summary} │ 可选: {choices_txt}"
            def_txt = f" [默认: {opt.default_hint}]" if opt.default_hint else (" [必填]" if opt.required else "")
            return f"参数 {opt.primary_flag} <{opt.metavar}>{def_txt}: {opt.summary}"

    if cur_token.startswith("-"):
        matched_opts = [
            opt
            for opt in spec.options
            if any(f.startswith(cur_token) for f in opt.flags)
        ]
        if len(matched_opts) == 1:
            opt = matched_opts[0]
            choices_txt = f" │ 值: {'/'.join(c.value for c in opt.choices)}" if opt.choices else ""
            return f"{'/'.join(opt.flags)}: {opt.summary}{choices_txt}"
        if matched_opts:
            opts_summary = " │ ".join(f"{o.primary_flag} {o.summary[:12]}" for o in matched_opts[:4])
            return f"匹配选项: {opts_summary}"

    # Default toolbar for matched command: show signature + positionals + top flags + `?` hint
    usage = _format_usage_line(spec, in_repl=True)
    pos_bits = [
        f"{p.metavar}={p.summary.split('（')[0]}"
        for p in spec.positionals[:2]
    ]
    key_opts = [
        f"{o.primary_flag}"
        for o in spec.options
        if o.group == "专用选项"
    ][:4]
    parts = [usage]
    if pos_bits:
        parts.append(" ".join(pos_bits))
    if key_opts:
        parts.append("常用: " + " ".join(key_opts))
    parts.append("[?详表]")
    return " │ ".join(parts)
