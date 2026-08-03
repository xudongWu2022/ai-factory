# 特殊柜拆解状态看板

https://special-cabinet-board.pages.dev

把 `backend/rules/rules_data/cabinets.yaml` 的 `special_families` 编译成一张静态看板：
每族现在能算什么、还差什么、为什么出不了料。

**看板不是第二份真相。** 数据全部从 YAML 抽，规则改了重跑生成器即可同步。

## 更新

```bash
python3 scripts/build_special_cabinet_board.py
wrangler pages deploy special-cabinet-board/dist \
  --project-name=special-cabinet-board --branch=main
```

生成器会检查 `blocked_families` 与 `special_families` 是否一致，有码被拦却没归族时
往 stderr 报警——台账漂移的早期信号。

## dist/ 为什么入库

单文件产物，入库便于 review 时直接看到看板内容随规则怎么变。
