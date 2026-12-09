## Node / Web 前端工作流门禁

根据前端目录位置（仓库根目录或 `frontend/` 子目录）运行，建议：

```bash
# 独立前端仓（根目录含 package.json）
npm ci
npm run typecheck
npm run test
npm run build

# 全栈子目录前端（如 frontend/package.json）
npm --prefix frontend run typecheck
npm --prefix frontend run test
npm --prefix frontend run build
```

`AgentContext/` 与 `dist/` 必须被 lint、typecheck 与测试收集器排除。
