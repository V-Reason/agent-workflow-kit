## Node / Web 前端工程约束

- 构建、类型检查与测试真值命令见 `AgentContext/Knowledge/BuildAndTest.md`；TS/ESLint/Vitest 必须排除 `AgentContext/` 与产物目录。
- 严格遵守 TypeScript 类型边界，严禁使用 `any` / `@ts-ignore` 掩盖错误或弱化组件测试断言；UI 常量表、图表 Option 与常规组件一律用 `CONTRACT_ONLY`，勿设为 `LOCKED` 蓝图。
- 新增 npm 依赖、修改 `package.json` / lockfile / 构建配置（`vite.config.*`、`tsconfig.json`）或破坏 API 契约属 Protected Changes，须重新审批。
