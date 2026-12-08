"""Render a local HTML summary from the saved unittest/coverage evidence."""

import html
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs" / "lab8"


def escape(value):
    return html.escape(str(value))


def main():
    """Display measured logs; this renderer does not execute tests."""
    final = (REPORT / "tests.txt").read_text()
    red = (REPORT / "tdd-red.txt").read_text()
    green = (REPORT / "tdd-green.txt").read_text()
    match = re.search(r"Ran (\d+) tests in ([0-9.]+)s", final)
    if match is None or not final.rstrip().endswith("OK"):
        raise ValueError("Expected a successful recorded unittest run")
    count, duration = match.groups()
    coverage = json.loads((REPORT / "coverage.json").read_text())["totals"]
    baseline = json.loads(
        (REPORT / "baseline-coverage.json").read_text()
    )["totals"]
    red_summary = re.search(r"FAILED \([^\n]+\)", red).group()
    red_error = next(line for line in red.splitlines()
                     if line.startswith("OverflowError:"))
    green_summary = green[green.rfind("Ran "):].strip()
    cells = [
        ("测试方法", "29 / 29 通过", f"{count} / {count} 通过"),
        ("语句覆盖", f"{baseline['covered_lines']}/"
         f"{baseline['num_statements']} "
         f"({baseline['percent_statements_covered']:.2f}%)",
         f"{coverage['covered_lines']}/{coverage['num_statements']} "
         f"({coverage['percent_statements_covered']:.2f}%)"),
        ("分支覆盖", f"{baseline['covered_branches']}/"
         f"{baseline['num_branches']} "
         f"({baseline['percent_branches_covered']:.2f}%)",
         f"{coverage['covered_branches']}/{coverage['num_branches']} "
         f"({coverage['percent_branches_covered']:.2f}%)"),
    ]
    rows = "".join("<tr>" + "".join(
        f"<td>{escape(cell)}</td>" for cell in row
    ) + "</tr>" for row in cells)
    document = f'''<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<title>实验八 · 自动化测试报告</title>
<style>
body{{font-family:Arial,"PingFang SC",sans-serif;color:#162234;
margin:30px auto;max-width:1080px;line-height:1.55;font-size:20px}}
h1{{font-size:30px;margin:0 0 10px}} h2{{font-size:23px;margin:22px 0 10px}}
p{{margin:8px 0}} .meta{{color:#526071;font-size:17px}}
.pass{{background:#edf7ee;border-left:5px solid #268142;padding:12px 18px}}
table{{border-collapse:collapse;width:100%;font-size:19px}}
th,td{{border:1px solid #c9d1da;padding:9px 16px;text-align:left}}
th{{background:#f2f4f7}} .columns{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}
.box{{border:1px solid #c9d1da;padding:12px 16px}}
pre{{white-space:pre-wrap;overflow-wrap:anywhere;font-size:16px;line-height:1.55;
font-family:Menlo,monospace;background:#f5f6f8;padding:12px}}
small{{font-size:16px}} a{{color:#265a9f}} details{{margin-top:20px}}
</style>
<h1>实验八：单元测试与缺陷修复</h1>
<p class="meta">校园兼职信息管理平台 · unittest + coverage.py 7.18.0 · Python 3.12.14</p>
<p class="pass"><strong>{escape(count)} 项测试全部通过</strong>
　记录耗时：{escape(duration)} s<br>
<small>既有 29 项 + 新增隔离单元测试 20 项 + 整数边界回归 4 项</small></p>
<h2>覆盖率对比</h2>
<table><tr><th>指标</th><th>既有测试基线</th><th>修复并扩充后</th></tr>{rows}</table>
<p class="meta">范围：campus_jobs，排除命令行演示入口 __main__.py。
申请核心模块：语句 131/131，分支 40/40。</p>
<h2>TDD：先复现，再修复</h2>
<div class="columns"><section class="box"><strong>Red · 修复前原始记录</strong>
<p>ID / offset = 2**63</p><pre>{escape(red_error)}\n{escape(red_summary)}</pre>
<small>4 个方法中 2 个未通过；4 次整数溢出，并触发 1 项审计断言失败。</small>
</section><section class="box"><strong>Green · 修复后边界回归</strong>
<p>先校验 SQLite 整数上限，再执行 SQL</p><pre>{escape(green_summary)}</pre>
<small>超上限返回 INVALID_INPUT；最大合法整数仍可正常绑定，失败审计恢复。</small>
</section></div>
<p class="meta">本页面由 tests.txt、tdd-red.txt、tdd-green.txt 和 coverage JSON 生成，
展示已记录的真实运行结果；不是重新运行测试。</p>
<p><a href="htmlcov/index.html">查看逐文件覆盖率</a> ·
<a href="TEST_REPORT.md">测试分析与用例说明</a></p>
<details><summary>完整测试输出</summary><pre>{escape(final)}</pre></details>
</html>'''
    (REPORT / "summary.html").write_text(document)
    print("Generated docs/lab8/summary.html from recorded test evidence")


if __name__ == "__main__":
    main()
