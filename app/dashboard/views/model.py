"""Model Insights: how the model was chosen, how well it performs and what drives it."""

import streamlit as st

from app.dashboard import ui

ui.setup_page("Model Insights", "Performance and explainability of the AI model")
info = ui.model_info()
cv = info["metrics"]["cross_validation"]
test = info["metrics"]["test"]
t = info["thresholds"]

ui.page_head("Model insights",
             "How the machine learning model was trained, how well it performs and which financial ratios matter most.")
ui.render(ui.notice(
    "<strong>Trained on real data:</strong> 6,819 Taiwanese listed companies (1999–2009), 220 of which went bankrupt "
    "(UCI Taiwanese Bankruptcy Prediction dataset). Ratios use the dataset's 0–1 scale. "
    + ui.esc(info["disclaimer"])))

ui.render('<div class="grid grid-4 stagger">'
        + ui.kpi("Selected model", "Logistic regression", f"4 ratios · {ui.esc(info['model_version'])}", variant="navy", small=True)
        + ui.kpi("ROC AUC", f"{cv['roc_auc']['mean']:.3f}", "Ranking quality · 1.0 = perfect (cross-validated)")
        + ui.kpi("PR AUC", f"{cv['pr_auc']['mean']:.3f}", "Focus on the rare failures · 0.03 = guessing")
        + ui.kpi("Failures caught", f"{cv['recall_at_15pct']['mean']:.0%}", "Among the 15% riskiest companies")
        + "</div>")

weights = sorted(info["inputs"], key=lambda i: -abs(i["weight"]))
weight_rows = [{"label": i["label"], "value": abs(i["weight"]),
                "display": f"{'+' if i['weight'] > 0 else '−'}{abs(i['weight']):.2f}",
                "color": "#DC2626" if i["weight"] > 0 else "#16A34A",
                "tip": f"{i['label']}: {'higher value = more risk' if i['weight'] > 0 else 'higher value = less risk'}"}
               for i in weights]
compare_rows = [{"label": f"{m['model']} ({m['inputs']})", "value": m["roc_auc"], "display": f"{m['roc_auc']:.3f}",
                 "color": ui.NAVY if m["chosen"] else "rgba(18,58,99,.35)",
                 "tip": f"PR AUC {m['pr_auc']:.3f} · failures caught {m['recall_at_15pct']:.0%}"}
                for m in info["model_comparison"]]
legend = ('<div class="contrib-legend"><span><i style="background:var(--high)"></i>Higher value = more risk</span>'
          '<span><i style="background:var(--low)"></i>Higher value = less risk</span></div>')
ui.render('<div class="grid grid-2 mt-20">'
        + ui.card("What the model looks at", ui.hbars(weight_rows) + legend, hint="Weight of each ratio")
        + ui.card("Model comparison", ui.hbars(compare_rows, max_value=1, wide=True)
                  + '<p class="muted" style="font-size:12.5px;margin:14px 0 0">Number of inputs in brackets. The random forest on '
                    'all 79 columns scores a little higher but needs 79 inputs and cannot explain its warnings.</p>',
                  hint="Cross-validated ROC AUC")
        + "</div>")

alert = test["alert_confusion_matrix"]


def cell(value: int, good: bool, label: str) -> str:
    bg, fg = ("rgba(18,58,99,.85)", "#fff") if good else ("rgba(18,58,99,.12)", "var(--navy)")
    return f'<div class="cell" style="background:{bg};color:{fg}">{value}<small>{label}</small></div>'


levels_rows = "".join(
    f'<tr><td>{ui.badge(lvl)}</td><td class="num tabular">{row["companies"]}</td><td class="num tabular">{row["bankrupt"]}</td>'
    f'<td class="num tabular">{row["bankrupt"] / row["companies"]:.1%}</td></tr>'
    for lvl, row in test["levels"].items())
ui.render('<div class="grid grid-3 mt-20">'
        + ui.card("Risk level thresholds",
                  '<p class="muted" style="font-size:13.5px;margin:0">The model gives a risk score from 0 to 100, which is mapped to a risk level:</p>'
                  f'<div class="threshold-bar"><div style="flex:{t["medium"]};background:var(--low)">Low</div>'
                  f'<div class="t-medium" style="flex:{t["high"] - t["medium"]};background:var(--medium)">Medium</div>'
                  f'<div style="flex:{1 - t["high"]};background:var(--high)">High</div></div>'
                  f'<div class="threshold-scale"><span>0</span><span>{t["medium"] * 100:.0f}</span><span>{t["high"] * 100:.0f}</span><span>100</span></div>'
                  '<p class="muted" style="font-size:12.5px;margin:14px 0 0">Set from the data: Medium + High catch 95% of failures; '
                  'at least 1 in 4 High companies really failed.</p>')
        + ui.card("Confusion matrix",
                  '<div class="cm"><span></span><span class="cm-h">No warning (Low)</span><span class="cm-h">Warning (Medium/High)</span>'
                  f'<span class="cm-side">Survived</span>{cell(alert["correct_all_clear"], True, "correct")}{cell(alert["false_alarms"], False, "false alarm")}'
                  f'<span class="cm-side">Bankrupt</span>{cell(alert["missed_failures"], False, "missed")}{cell(alert["caught_failures"], True, "caught")}</div>',
                  hint=f"{test['companies']:,} test companies")
        + ui.card("Risk levels on test data",
                  ui.table([("Level", ""), ("Firms", "num"), ("Failed", "num"), ("Rate", "num")], [levels_rows])
                  + f'<p class="muted" style="font-size:12.5px;margin:12px 0 0">Test ROC AUC {test["roc_auc"]:.3f} · '
                    f'{test["bankrupt"]} bankrupt companies in the test data</p>',
                  hint="Hidden during training")
        + "</div>")
