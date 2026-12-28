FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m -u 12001 analyst && mkdir -p /home/analyst/.aegistwin && chown analyst:analyst /home/analyst/.aegistwin
COPY *.py sample.json ./
COPY web/ web/
USER analyst
ENV AEGIS_CONTAINER=1
CMD ["python","start.py","--no-browser","--no-tcp"]
