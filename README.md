# FinSight AI

FinSight AI is a starter project for exploring business financial data and predicting financial distress risk. It is organized for a Python and Streamlit workflow, following the supplied screenshot's top-level `app`, `artifacts`, and `tests` layout.

## Project structure

```text
FinSight-AI/
├── .github/workflows/       # CI workflow definitions
├── app/                     # Streamlit interface and application modules
│   ├── components/          # Reusable UI components
│   ├── services/            # Prediction and model-loading services
│   └── utils/               # Shared helpers
├── artifacts/               # Generated model and evaluation outputs
│   ├── figures/
│   ├── metrics/
│   └── models/
├── configs/                 # Project and model configuration
├── data/
│   ├── external/            # Third-party data, kept out of version control
│   ├── interim/             # Intermediate transformed data
│   ├── processed/           # Model-ready data
│   └── raw/                 # Original input data, kept out of version control
├── docs/                    # Project and data documentation
├── notebooks/               # Exploratory analysis notebooks
├── tests/                   # Automated tests
├── .env.example             # Environment variable template
├── .gitignore
├── Dockerfile
├── requirements.txt
├── streamlit_app.py         # Streamlit entry point
└── train_model.py           # Model training entry point
```

## Getting started

1. Create and activate a virtual environment.
2. Install dependencies with `pip install -r requirements.txt`.
3. Place an authorized dataset in `data/raw/` and document its columns and source in `docs/data_dictionary.md`.
4. Implement the preprocessing and training steps in `train_model.py` and the application modules under `app/`.
5. Run the interface with `streamlit run streamlit_app.py`.

The repository contains structure and entry-point placeholders only. No dataset or trained model is included. Do not commit private or licensed financial data; generated files under `artifacts/` are ignored by Git by default.
