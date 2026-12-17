"""Train the FinSight AI early-warning model used by the dashboard.

Usage:
    python train_risk_model.py

Input:   data/processed/data_clean.csv
Outputs: artifacts/models/finsight_improved_model.joblib   (the model the dashboard loads)
         artifacts/metrics/finsight_improved_metrics.json  (scores, cut-offs, reference values)

Same model as notebooks/FinSight_model.ipynb. (train_model.py is the older demo model used by
the FastAPI app and is not affected.)
"""

from app.services.risk_model import METRICS_PATH, MODEL_PATH, save, train


def main() -> None:
    bundle = train()
    save(bundle)
    cv = bundle["metrics"]["cross_validation"]
    test = bundle["metrics"]["test"]
    print(f"Model {bundle['model_version']} saved to {MODEL_PATH.relative_to(MODEL_PATH.parents[2])}")
    print(f"Metrics saved to {METRICS_PATH.relative_to(METRICS_PATH.parents[2])}\n")
    print("Cross-validation (training data, 15 runs):")
    for name, s in cv.items():
        print(f"  {name:16s} {s['mean']:.3f} +/- {s['std']:.3f}")
    print(f"\nRisk-level cut-offs: Medium from {bundle['thresholds']['medium']:.0%}, "
          f"High from {bundle['thresholds']['high']:.0%}")
    print(f"\nTest data ({test['companies']} companies, {test['bankrupt']} bankrupt):")
    print(f"  ROC AUC {test['roc_auc']:.3f}   PR AUC {test['pr_auc']:.3f}")
    for level, row in test["levels"].items():
        print(f"  {level:6s} {row['companies']:5d} companies, {row['bankrupt']:2d} really went bankrupt")


if __name__ == "__main__":
    main()
