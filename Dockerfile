FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV HOST=0.0.0.0 PORT=8000 AUTO_SCRAPE=1 TZ=Asia/Dhaka
EXPOSE 8000
CMD ["python3", "local_server.py"]
