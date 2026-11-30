FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY coursepilot ./coursepilot
COPY data/courses.json data/sample_transcript.csv ./data/
COPY data/cache ./data/cache
COPY data/evaluation ./data/evaluation
COPY output/evaluation ./output/evaluation
COPY web ./web
COPY app.py app_classic.py ./
COPY .streamlit ./.streamlit
RUN useradd --create-home appuser && chown -R appuser /app/data/cache
USER appuser
# app.py serves the CoursePilot UI on 8600 and embeds it in Streamlit (8501).
# Publish both ports, e.g. docker run -p 127.0.0.1:8501:8501 -p 127.0.0.1:8600:8600 coursepilot
ENV COURSEPILOT_BIND=0.0.0.0
EXPOSE 8501 8600
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
