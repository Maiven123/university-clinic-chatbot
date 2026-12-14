# University Clinic Chatbot — Streamlit UI

## Run locally

1. Open a terminal in this folder.
2. Create and activate a virtual environment (recommended).
3. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

4. Ensure `clinic_dataset.sqlite` is in this folder or its parent, or set `CLINIC_DATA_DIR` to the folder containing it.
5. Start the app:

   ```bash
   streamlit run main.py
   ```

The UI is bilingual (Arabic/English), uses the existing `clinic_bot` safety and retrieval pipeline, and includes a responsive welcome screen, animated inline SVG robot, quick-question shortcuts, chat history, and a safety notice.
