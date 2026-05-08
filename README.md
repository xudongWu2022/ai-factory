# AI Factory — ABC Cabinet 橱柜智能生产系统

从客户 Excel 订单自动生成工厂裁切方案：Dashboard 上传 → 本地后端轮询处理 → 结果写回 Supabase → 前端实时查看排版、机器裁切计划和库存变化。

## 架构

```
Frontend Dashboard (Next.js 16 / React 19)
      │ 上传订单 Excel
      ▼
Supabase
  orders / storage / inventory / bom_history /
  inventory_transactions / box_colors / material_options / board_specs
      │ status=pending
      ▼
backend.core.cloud_controller  (Python，工厂本地轮询)
      ├── cabinet_calculator.py     Excel → 柜体板件展开
      ├── cutting.efficient         默认 FFD + 库存优先 / T0 起始
      ├── cutting.stack             叠切策略，机器友好
      └── cutting.t0                T0 原板混排 + 余料回收
      │
      ▼
cut_result_json + cabinets_summary + bom_history 写回 Supabase
```

前端负责订单上传、状态展示、库存配置、目录浏览和裁切结果查看。后端运行在工厂本地机器上，轮询 Supabase 并执行订单拆单和裁切优化。

## 快速开始

```bash
# 1. 安装后端依赖
python3 -m venv venv
source venv/bin/activate
pip install -r backend/requirements.txt

# 2. 配置环境变量
cp .env.example .env
# 编辑 .env，填入 Supabase key

# 3. 一次性初始化 Supabase schema
python3 scripts/setup_schema.py

# 4. 启动后端 + 前端
bash scripts/dev.sh

# 或只启动后端轮询
bash scripts/start_cloud.sh

# 或单次处理 pending 订单
python3 -m backend.core.cloud_controller
```

前端单独启动：

```bash
cd frontend
npm install
npm run dev      # http://localhost:3000
```

## 目录结构

```
ai-factory/
├── backend/
│   ├── cabinet_calculator.py          # Excel 订单解析，展开柜体零件
│   ├── core/
│   │   └── cloud_controller.py        # 后端主入口：轮询、处理、写回
│   ├── cutting/
│   │   ├── cutting_engine.py          # 兼容旧 import，转发到 cutting.efficient
│   │   ├── stack_efficiency_engine.py # 兼容旧 import，转发到 cutting.stack
│   │   ├── t0_optimizer.py            # 兼容旧 import，转发到 cutting.t0
│   │   ├── efficient/                 # 默认高利用率裁切策略
│   │   ├── stack/                     # 叠切优先策略
│   │   └── t0/                        # T0 原板混排、余料回收、计划汇总
│   ├── config/                        # Supabase、板材配置、日志、运行设置
│   └── tools/                         # email / telegram 备用工具
├── frontend/
│   └── src/
│       ├── app/                       # Next.js App Router 路由
│       │   ├── page.tsx               # 首页 / 仪表盘
│       │   ├── orders/                # 订单列表
│       │   ├── order/[id]/            # 订单详情（裁切结果可视化）
│       │   ├── inventory/             # T0/T1 库存与流水
│       │   ├── colors/                # 箱体颜色管理
│       │   ├── standard-cabinets/     # 橱柜目录浏览
│       │   ├── config/                # 板材规格 / 运行配置
│       │   ├── bom-analytics/         # BOM 历史统计
│       │   ├── cut-stats/             # 裁切性能统计
│       │   ├── login/                 # 登录
│       │   └── api/                   # cabinets/resolve、sync-board-config
│       ├── features/orders/
│       │   ├── components/            # 共享订单弹窗（CutSettingsModal 等）
│       │   └── detail/                # 订单详情 UI 与组件
│       ├── components/                # CabinetViewer 3D 预览、布局 Shell
│       └── lib/                       # Supabase 客户端、i18n、订单/库存/目录数据访问
├── scripts/
│   ├── dev.sh                         # 后端轮询 + 前端 dev server
│   ├── start_cloud.sh                 # 仅启动后端轮询
│   └── setup_schema.py                # Supabase schema 一次性初始化工具
├── docs/superpowers/specs/            # 设计文档
└── logs/
```

## 后端裁切模块

`cloud_controller.py` 会根据订单设置选择算法：

| 算法 | 入口 | 说明 |
|------|------|------|
| `efficient` | `cutting.efficient.run_engine()` | 默认策略，优先库存和材料利用率 |
| `stack_efficiency` | `cutting.stack.run_engine()` | 叠切优先，生成更适合机器批量输入的方案 |

旧路径仍可用：

```python
from cutting.cutting_engine import run_engine
from cutting.stack_efficiency_engine import run_engine
from cutting.t0_optimizer import optimize_t0_from_strips
```

这些旧文件现在只是小型兼容入口，核心实现已经拆到子包中。

## 板材体系

```
T0  原板   1219.2 × 2438.4 mm
 ↓ 沿宽度裁条
T1  条料   常用 303.8 mm / 608.6 mm
 ↓ 沿长度裁切
T2  零件   最终柜体板件
```

术语约定：

- `Height`：沿 2438.4 mm 长度方向
- `Width`：沿 1219.2 mm 宽度方向
- `TRIM_LOSS`：修边损耗
- `SAW_KERF`：锯缝

## Supabase 数据表

| 表 | 用途 |
|---|---|
| `orders` | 订单任务队列；`status`、`cabinets_summary`、`cut_result_json`、`utilization` 等 |
| `bom_history` | 每个订单的 BOM 聚合统计（板材使用、利用率、废料） |
| `inventory` | T0/T1 板材、边封、五金等实时库存 |
| `inventory_transactions` | 库存变动审计流水（消耗 / 回收 / 撤销） |
| `box_colors` | 箱体颜色注册表（WhiteBirch / WhiteMelamine 等） |
| `material_options` | 材料类型选项（MDF / Plywood / SolidWood） |
| `board_specs` | T0 / T1 板材规格模板 |

## 环境变量

复制 `.env.example` 为 `.env`，至少配置：

| 变量 | 说明 |
|------|------|
| `NEXT_PUBLIC_SUPABASE_URL` | 前端 Supabase URL |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | 前端 anon key |
| `SUPABASE_SERVICE_KEY` | 后端 service role key |

可选（带默认值）：

| 变量 | 默认 | 说明 |
|------|------|------|
| `POLL_INTERVAL_SECONDS` | `30` | 后端轮询间隔（秒） |
| `DEFAULT_BOX_COLOR` | `WhiteBirch` | Excel 中 Box Color 字段缺失时的默认值 |
| `PANEL_THICKNESS` | `18` | 板材厚度（mm） |
| `TRIM_LOSS` | `5` | 修边损耗（mm） |
| `SAW_KERF` | `5` | 锯缝（mm） |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | — | Telegram 通知 |
| `EMAIL_USER` / `EMAIL_PASS` / `IMAP_SERVER` | — | Gmail IMAP 抓取订单（默认 `imap.gmail.com`） |

## 验证命令

```bash
# Python 编译检查
python3 -m compileall backend scripts/setup_schema.py

# 子包导入冒烟测试
python3 - <<'PY'
import sys
sys.path.insert(0, "backend")
from cutting.efficient import run_engine as efficient
from cutting.stack import run_engine as stack
from cutting.t0 import optimize_t0_from_strips
print(efficient.__name__, stack.__name__, optimize_t0_from_strips.__name__)
PY

# 前端构建
cd frontend && npm run build
```
