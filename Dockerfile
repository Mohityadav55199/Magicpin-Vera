# Minimal, standard-library-only runtime; no package install or paid dependencies.
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONUTF8=1 VERA_HOST=0.0.0.0 PORT=8080 VERA_GROQ_ENABLED=0
COPY vera ./vera
COPY serve.py ./serve.py
RUN useradd --system --no-create-home vera
USER vera
EXPOSE 8080
CMD ["python", "-B", "serve.py"]
