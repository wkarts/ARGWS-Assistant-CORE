FROM python:3.12-slim
WORKDIR /opt/core
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt && groupadd --gid 10001 core && useradd --uid 10001 --gid 10001 --no-create-home core && mkdir -p /state /run/assistant && chown 10001:10001 /state /run/assistant && chmod 0700 /run/assistant
COPY core ./core
COPY argws_assistant ./argws_assistant
USER 10001:10001
EXPOSE 8000
CMD ["python","-m","uvicorn","core.service:app","--host","0.0.0.0","--port","8000","--no-access-log"]
