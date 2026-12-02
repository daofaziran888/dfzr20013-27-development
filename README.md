# 婚庆策划执行平台

策划师、新人、供应商三方协作完成婚礼方案的提案设计、预算审核、流程编排和现场执行调度，确保每个环节按时落地。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/views/CoverConsoleView.vue   空档补台一屏核验台
│   ├── src/components/CoverWorkflowPanel.vue  演出节目/流程彩排页内嵌补台面板
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/data/cover.ts                空档补台契约类型
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/cover.py     空档补台核验专项接口
│   ├── app/cover_domain.py      补位时长、授权和选组规则
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/cover_workflow.py  补位轮次、回执、提示和下一档报名
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 婚礼方案 | `proposal` | 方案书 | 婚礼主题、场地类型、宾客规模 |
| 场地面审 | `venue` | 场地记录 | 场地名称、可用档期、容纳人数 |
| 供应商报价 | `vendor_quote` | 报价单 | 供应商名称、服务品类、单价明细 |
| 流程彩排 | `runway` | 彩排记录 | 彩排日期、参与人员、环节时长 |
| 费用管控 | `cost_control` | 支出记录 | 费用项目、预算额度、实际支出 |
| 宾客名册 | `guest_list` | 宾客信息 | 宾客姓名、关系分类、席位安排 |
| 仪式流程 | `ceremony_flow` | 流程环节 | 环节名称、预定时间、负责人选 |
| 餐饮桌次 | `catering` | 宴席方案 | 菜单套餐、桌数安排、忌口清单 |
| 布置工程 | `decoration` | 布置方案 | 设计效果、材料清单、搭建日期 |
| 礼服试穿 | `dress_fitting` | 试穿记录 | 礼服款式、尺码修改、试穿日期 |
| 妆发造型 | `makeup` | 造型方案 | 化妆师、发型设计、试妆日期 |
| 摄影录像 | `photo_video` | 拍摄计划 | 摄影师、拍摄清单、取景地点 |
| 演出节目 | `entertainment` | 节目单 | 节目类型、表演时长、演员名单 |
| 婚车调度 | `transport` | 车辆安排 | 车辆型号、司机安排、接送路线 |
| 应急预案 | `emergency` | 应急方案 | 风险场景、备选方案、联系人 |
| 排期统筹 | `rehearsal_schedule` | 时间节点 | 任务名称、开始时间、截止时间 |
| 合同管理 | `contract` | 服务合同 | 签约方、服务内容、合同金额 |
| 善后收尾 | `post_wedding` | 收尾记录 | 归还事项、结算金额、完成日期 |

## 空档补台核验

`演出节目` 与 `流程彩排` 两个页面内嵌同一套补台面板，侧边栏也提供 `/cover-workflow` 一屏核验台。专项接口前缀为 `/api/cover-workflow`：

| 接口 | 作用 |
| --- | --- |
| `GET /state` | 读取四分钟空档、两组候选、轮次、回执、开场提示、下一档报名和历史 |
| `POST /slots/{slot_id}/auto-cover` | 舞监/现场彩排负责人发起一次自动补位；支持 `idempotency_key` 与 `selection_policy` |
| `POST /rounds/{round_id}/retry` | 超时后在舞监页面重试，取回冻结的原轮次、回执和人选快照 |
| `POST /receipts/{receipt_id}/issue-cue` | 流程彩排消费补位回执，派发同一空档唯一有效开场提示 |
| `POST /candidates/{candidate_id}/applications` | 本轮未上台组报名下一处空档 |
| `PATCH /candidates/{candidate_id}` | 编辑后续节目单；不回写已冻结轮次 |
| `POST /reset` | 恢复题目示例状态 |

核验规则：

- 补位总时间 = 获准表演时长 + 换台/布置撤换时长；占用结束时间不得晚于下一个已确认仪式开场。
- 只有角色为 `stage_manager` 或 `live_rehearsal_lead` 的现场彩排负责人可以发起自动补位；节目单报到只证明人员到齐，不产生占台资格。
- 轮次创建时冻结候选版本和时间；超时重试、两个页面重复操作均返回同一轮、同一回执和同一条有效开场提示。
- 已开始的表演/试排及缺席暂缓记录只追加历史，取消未开始后续节目不删除历史。
- 默认策略 `program_fidelity` 优先恢复与节目单原节目同源的获准短版；也可传 `selection_policy: "max_buffer"` 选择剩余换台缓冲最大的合格组。

题目数据的默认执行结果：

- 四分钟空档 `19:00–19:04`，下一确认仪式 `19:04 新人交换戒指`。
- 原团三分钟短版 + 换台半分钟 = `3.5` 分钟，`19:03:30` 清台，剩余缓冲 `0.5` 分钟；默认策略安排原团上台。
- 候补两分钟短段 + 布置撤换一分钟 = `3` 分钟，剩余缓冲 `1` 分钟；本轮未入选后可报名 `20:30–20:36` 的下一处空档，预计 `20:33` 结束，不挤占 `20:36` 的婚礼誓言。
- 自动化回归：`cd backend && .venv/bin/python -m unittest discover -s tests -v`。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
