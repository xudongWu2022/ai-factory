#!/usr/bin/env python3
"""把 cabinets.yaml 的特殊柜规则编译成一张静态看板 (部署到 Cloudflare Pages)。

看板不是第二份真相 —— 数据全部从 YAML 抽,规则改了重跑本脚本即可同步。
用法:
    python3 scripts/build_special_cabinet_board.py
    wrangler pages deploy special-cabinet-board/dist --project-name=special-cabinet-board
"""

import json
import pathlib
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
RULES = ROOT / "backend" / "rules" / "rules_data" / "cabinets.yaml"
OUT = ROOT / "special-cabinet-board" / "dist"


def collect() -> dict:
    y = yaml.safe_load(RULES.read_text(encoding="utf-8"))
    fams = y["special_families"]
    blocked = y["blocked_families"]
    covered = {c for f in fams.values() for c in f["codes"]}
    missing_from_table = sorted(set(blocked) - covered)
    if missing_from_table:                       # 台账漂移的早期警报
        print(f"⚠ 这些码被拦但没归族: {missing_from_table}", file=sys.stderr)
    return {
        "families": fams,
        "blocked": blocked,
        "constants": y["constants"],
        "openable": [k for k, v in y["cabinets"].items() if v["can_auto_decompose"]],
        "code_count": len(covered),
    }


def main() -> None:
    data = collect()
    OUT.mkdir(parents=True, exist_ok=True)
    html = TEMPLATE.replace("__DATA__", json.dumps(data, ensure_ascii=False))
    (OUT / "index.html").write_text(html, encoding="utf-8")
    print(f"✓ {OUT / 'index.html'}  ({data['code_count']} 个码 / {len(data['families'])} 族)")


TEMPLATE = r"""<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>特殊柜拆解状态看板</title>
<style>
:root{
  --bg:#F5F4F0; --panel:#fff; --ink:#22242A; --muted:#6C6F78; --line:#DAD8D1;
  --blue:#2456A4; --blue-soft:rgba(36,86,164,.09);
  --ok:#2E6B46; --ok-soft:rgba(46,107,70,.11);
  --mid:#8A6116; --mid-soft:rgba(176,128,32,.13);
  --bad:#A8432E; --bad-soft:rgba(168,67,46,.11);
  --mono:ui-monospace,"SF Mono",Menlo,monospace;
}
@media(prefers-color-scheme:dark){:root{
  --bg:#16171B; --panel:#1E2025; --ink:#E6E4DF; --muted:#9A9DA6; --line:#32353D;
  --blue:#7FA6E8; --blue-soft:rgba(127,166,232,.14);
  --ok:#7CBF97; --ok-soft:rgba(124,191,151,.13);
  --mid:#D9A94E; --mid-soft:rgba(217,169,78,.14);
  --bad:#E08A72; --bad-soft:rgba(224,138,114,.13);
}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
  font:15px/1.7 "PingFang SC","Noto Sans SC",system-ui,sans-serif}
main{max-width:960px;margin:0 auto;padding:30px 20px 70px}
h1{font-size:25px;margin:0 0 4px}
.sub{color:var(--muted);font-size:13.5px;margin:0 0 22px}
.tot{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:12px;margin-bottom:24px}
.stat{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.stat b{display:block;font:700 26px/1.2 var(--mono);font-variant-numeric:tabular-nums}
.stat span{font-size:12px;color:var(--muted)}
.stat.bad b{color:var(--bad)}
.ctl{background:var(--panel);border:1px solid var(--line);border-radius:10px;
  padding:14px 18px;margin-bottom:22px;display:flex;gap:22px;flex-wrap:wrap;align-items:flex-end}
label{display:block;font-size:12px;color:var(--muted);margin-bottom:5px}
input{width:110px;padding:6px 8px;border:1px solid var(--line);border-radius:7px;
  background:transparent;color:var(--ink);font:600 15px var(--mono)}
input:focus-visible{outline:2px solid var(--blue);outline-offset:1px}
.hint{font-size:12px;color:var(--muted);flex:1;min-width:200px}
.fam{background:var(--panel);border:1px solid var(--line);border-radius:11px;
  padding:16px 20px;margin-bottom:14px}
.fam h2{font-size:16px;margin:0 0 3px;display:flex;align-items:center;gap:9px;flex-wrap:wrap}
.codes{font:600 12.5px var(--mono);color:var(--blue);background:var(--blue-soft);
  border-radius:5px;padding:1px 8px}
.chip{font-size:11.5px;font-weight:600;border-radius:5px;padding:1px 8px}
.c-mid{color:var(--mid);background:var(--mid-soft)}
.c-bad{color:var(--bad);background:var(--bad-soft)}
.box{font-size:12.5px;color:var(--muted);margin:0 0 11px}
.tablewrap{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13.5px;min-width:420px}
th{font-size:11px;color:var(--muted);text-align:left;padding:6px 10px;
  border-bottom:2px solid var(--line);letter-spacing:.06em;font-weight:600}
td{padding:6px 10px;border-bottom:1px solid var(--line);font-variant-numeric:tabular-nums}
tr:last-child td{border-bottom:none}
td.f{font-family:var(--mono);font-weight:600;font-size:12.5px}
td.v{font-family:var(--mono);font-weight:700;color:var(--ok)}
.miss{margin:11px 0 0;padding:10px 14px;background:var(--bad-soft);
  border-left:3px solid var(--bad);border-radius:0 8px 8px 0}
.miss div{font-size:12px;color:var(--muted);margin-bottom:3px}
.miss li{font-size:13px;margin:2px 0}
.miss ul{margin:0;padding-left:17px}
.foot{font-size:12.5px;color:var(--muted);margin-top:30px;
  border-top:1px dashed var(--line);padding-top:13px}
code{font:600 12px var(--mono);background:var(--blue-soft);border-radius:4px;padding:1px 5px}
</style></head><body><main>
<h1>特殊柜拆解状态看板</h1>
<p class="sub">规则源 <code>backend/rules/rules_data/cabinets.yaml</code> 编译生成 · 看板不是第二份真相</p>
<div class="tot" id="tot"></div>
<div class="ctl">
  <div><label>柜外宽 W（mm）</label><input type="number" id="W" value="914.4" step="0.1"></div>
  <div><label>柜深 D（mm）</label><input type="number" id="D" value="609.6" step="0.1"></div>
  <div class="hint" id="hint"></div>
</div>
<div id="fams"></div>
<div class="foot" id="foot"></div>
</main>
<script>
const DATA = __DATA__;
const C = DATA.constants;
const $ = id => document.getElementById(id);
const f1 = x => (Math.round(x*10)/10).toLocaleString("en",{minimumFractionDigits:1,maximumFractionDigits:1});

// 只求值 YAML 里已确认的那几条公式,变量取自 constants —— 与 formula.py 同一套口径
function evalF(expr, W, D){
  const ns = {W, D, ...C};
  return Function(...Object.keys(ns), `return (${expr})`)(...Object.values(ns));
}

function render(){
  const W = parseFloat($("W").value)||914.4, D = parseFloat($("D").value)||609.6;
  const fams = Object.entries(DATA.families);
  const nCodes = DATA.code_count, nMiss = fams.reduce((a,[,f])=>a+f.missing.length,0);

  $("tot").innerHTML = [
    [nCodes,"个码拦着出不了料"],[fams.length,"个族"],
    [nMiss,"条缺口待补",true],[DATA.openable.length,"种箱体已开闸"]
  ].map(([n,t,bad])=>`<div class="stat${bad?" bad":""}"><b>${n}</b><span>${t}</span></div>`).join("");

  $("hint").innerHTML = `尺寸只影响下方<b>已确认公式</b>的代入结果；缺口项不受影响。
    默认值 914.4×609.6 = 36″×24″，是 L 型转角柜的实例尺寸。`;

  $("fams").innerHTML = fams.map(([key,f])=>{
    const rows = [];
    if (key === "blind"){
      rows.push(["门板宽", f.formulas.door_width, f1(evalF(f.formulas.door_width,W,D))]);
      rows.push(["前封板宽", "D + 47.8（代入后与柜宽无关）",
                 f1(evalF(f.formulas.front_filler_width,W,D))]);
      rows.push(["前封板封边", "单边，封门板那侧", "—"]);
    } else if (key === "l_corner"){
      for (const [code,v] of Object.entries(f.formulas.leg_short))
        rows.push([`短边（${code}）`, "固定值", f1(v)]);
      rows.push(["长边", f.formulas.leg_long, f1(evalF(f.formulas.leg_long,W,D))]);
    }
    const tbl = rows.length ? `<div class="tablewrap"><table>
      <tr><th>已确认的量</th><th>公式 / 依据</th><th>代入结果 mm</th></tr>
      ${rows.map(r=>`<tr><td>${r[0]}</td><td class="f">${r[1]}</td><td class="v">${r[2]}</td></tr>`).join("")}
      </table></div>` : `<p class="box" style="color:var(--bad)">没有任何已确认的公式，一个尺寸都算不出。</p>`;

    const chip = rows.length ? `<span class="chip c-mid">部分可算</span>`
                             : `<span class="chip c-bad">零公式</span>`;
    return `<section class="fam">
      <h2>${f.label} <span class="codes">${f.codes.join(" · ")}</span> ${chip}</h2>
      <p class="box">箱体 <code>${f.box}</code>　·　${
        Object.entries(f.carcass).map(([c,t])=>`${c}→${t}`).join("，")
      }${f.overrides.length?`　·　修饰 ${f.overrides.join("、")}`:""}</p>
      ${tbl}
      <div class="miss"><div>还差 ${f.missing.length} 项</div>
        <ul>${f.missing.map(m=>`<li>${m}</li>`).join("")}</ul></div>
    </section>`;
  }).join("");

  $("foot").innerHTML = `<b>为什么全都出不了料：</b>统一算法（箱体 + 修饰器 + 加板三格）躺在 YAML 里，
    但<b>没有任何代码读它</b>——求值器还没写，${nCodes} 个码全被 <code>blocked_families</code> 拦着。<br>
    补齐顺序上性价比最高的是<b>开放柜</b>那两个是非题（背板留不留、外露板件封几边），
    答完几乎零新几何就能开闸 2 个码。`;
}
["W","D"].forEach(id=>$(id).addEventListener("input",render));
render();
</script></body></html>
"""


if __name__ == "__main__":
    main()
