FROM python:3.12-slim
WORKDIR /app
COPY remote/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m -u 10001 fixback && mkdir /app/data && chown fixback:fixback /app/data
COPY remote/main.py .
USER fixback
ENV FIXBACK_DB=/app/data/gate0.sqlite
EXPOSE 8000
CMD ["uvicorn","main:app","--host","0.0.0.0","--port","8000","--no-access-log"]
