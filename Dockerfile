FROM python:3.12-slim

RUN useradd --create-home --uid 1000 appuser
WORKDIR /app

ENV STREAMLIT_SERVER_ADDRESS=0.0.0.0 \
    STREAMLIT_SERVER_PORT=7860 \
    STREAMLIT_SERVER_HEADLESS=true

COPY --chown=appuser:appuser requirements.txt ./
USER appuser
RUN python -m pip install --user --no-cache-dir -r requirements.txt

COPY --chown=appuser:appuser app.py core.py generate_samples.py sample_wide_input.csv ./
COPY --chown=appuser:appuser .streamlit/config.toml .streamlit/config.toml
COPY --chown=appuser:appuser macro_model/*.py macro_model/
COPY --chown=appuser:appuser assets/world-110m.json assets/
COPY --chown=appuser:appuser config/*.csv config/
COPY --chown=appuser:appuser results/data/*.csv results/data/

EXPOSE 7860
CMD ["python", "-m", "streamlit", "run", "app.py"]
