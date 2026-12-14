# University Clinic Chatbot — Complete Project

## Start the chatbot (Windows)
1. Install Python 3.10–3.12 and enable **Add Python to PATH**.
2. Double-click `run_chatbot.bat`. It creates a virtual environment, installs the requirements, and starts Streamlit.
3. Open the local URL printed in the terminal (usually http://localhost:8501).

## Start the chatbot (macOS / Linux)
Run `bash run_chatbot.sh` from this folder.

## Open the audited notebook
Open `clinic_chatbot_professional_audited.ipynb` in Jupyter from this folder and choose **Run All**. Figures are embedded in the notebook and exported to `clinic_app_audited/visualizations/`.

## Included
- Responsive bilingual Streamlit UI with a floating SVG robot and happy / thinking / calm expressions.
- Existing FAQ retrieval and medical safety pipeline.
- SQLite knowledge base and source CSV files.
- Audited notebook, embedded visualizations, exported PNGs, and regression tests.

## Medical safety
This is an informational university-clinic FAQ assistant, not a diagnostic or triage system. Medication content is source-reference only. Clinical content requires clinician review before deployment.

## Evaluation note
Plots calculated from the 243 indexed question variants are **in-sample diagnostics**, not held-out accuracy. A confusion matrix and test accuracy are only produced if human-labelled `eval_queries.csv` data with separate `validation` and `test` rows is supplied.
