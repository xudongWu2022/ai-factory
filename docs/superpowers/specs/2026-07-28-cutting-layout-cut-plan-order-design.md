# Cutting Layout 复用 Cut Plan 顺序设计

## 目标

让订单详情页的 Cutting Layout 与 Cut Plan 使用同一套规范排序。Cut Plan 中叠切工作已经置顶，因此 Cutting Layout 也应按相同顺序展示对应的 T1 条料和 T0 大板。

该规则应用于前端三个主算法：`efficient`、`stack_efficiency` 和 `vertical_rip_stack`。`stack_stretcher` 作为 `stack_efficiency` 的变体继承同一规则，并继续把专用拉条大板放在布局末尾。

## 已确认的 UI 行为

- 保留现有 Cutting Layout 的所有 UI，不调整区块、卡片、尺寸、样式、交互或响应式断点。
- 保留现有网格方向：从左上角开始，先从左到右，再换到下一行。
- 只改变数据进入现有 UI 组件前的排列顺序。
- Cutting Layout 中的首项对应 Cut Plan 的首项，后续项目依次对应。
- `stack_stretcher` 的专用拉条大板始终位于普通生产板之后。

## 唯一排序源

Cut Plan 是显示顺序的唯一规范来源。Cutting Layout 不再独立复制“叠切数量优先”等比较规则，而是消费由 Cut Plan 构造逻辑导出的稳定顺序。

### T0 大板

1. 复用 Cut Plan 的 T0 sheet 顺序，即 Cut 1、Cut 2、Cut 3 的顺序。
2. Cutting Layout 的 T0 卡片按该顺序进入现有 CSS grid。
3. 每张 T0 内部的条料继续按真实 `t0_sheet_index` / 几何位置绘制；本次不改变板内坐标。
4. 缺少 Cut Plan 排名的旧数据排在已排名项目之后，并保持原有稳定顺序。
5. 标记为 `stretcher_board` 的专用拉条 sheet 在普通 sheet 之后显示。

### T1 条料

1. 从 Cut Plan 已生成的 T1 take 顺序导出布局图案排名。
2. Cutting Layout 中每个可见叠切 leader 按对应 take 的排名排列。
3. 同一图案超过机器四层上限时，仍沿用现有分批和 leader 逻辑，不改变叠切分组。
4. 缺少 Cut Plan 排名的旧数据排在已排名项目之后，并保持原有稳定顺序。

### 回收与其他现有区块

现有回收裁切板、废料和回收库存区块的结构与相对位置不变。只有它们内部已经存在对应 Cut Plan 操作序列时才复用该序列；否则保持当前稳定顺序。本次不扩大为页面重组。

## 实现边界

新增或扩展纯排序 helper，由 Cut Plan 的构造逻辑返回 Cutting Layout 可消费的 T0 sheet 排名和 T1 board/take 排名。订单详情页只负责按照排名排序，再交给现有 `BoardTile`、`T0SheetCard` 和当前容器渲染。

不改变：

- 后端排料算法、板材坐标和材料利用率；
- Cut Plan 本身的排序；
- T0/T1 叠切分组与最大四层限制；
- pattern 编号、板卡内容和点击行为；
- Cutting Layout 的 JSX 结构和 CSS 布局方向；
- 已保存订单的结果数据结构。

## 兼容与确定性

- 所有排名都使用稳定的次级键，避免同层数据在刷新后抖动。
- 旧订单或不完整结果缺少 sheet ID、图案信息或 Cut Plan block 时，未匹配项目保留原有顺序。
- `stack_stretcher` 的末尾规则高于普通排名，确保专用拉条大板不会插入普通生产板之间。
- 三个主算法通过同一 helper 进入布局，不在算法分支里复制排序实现。

## 测试与验收

采用测试先行，至少覆盖：

1. T0 卡片顺序与 Cut Plan 的 Cut 顺序完全一致。
2. T1 可见 leader 顺序与 Cut Plan 的 take 顺序完全一致，较高叠切数量位于前面。
3. 相同叠切层数使用 Cut Plan 的确定性次级顺序。
4. `efficient`、`stack_efficiency` 和 `vertical_rip_stack` 均消费同一规范顺序。
5. `stack_stretcher` 专用拉条大板排在普通 T0 sheet 之后。
6. 未匹配的旧数据排在已匹配数据后并保持原顺序。
7. 渲染容器仍采用当前从左到右、再换行的 UI。

完成后运行定向前端测试、前端 lint 和生产构建。
