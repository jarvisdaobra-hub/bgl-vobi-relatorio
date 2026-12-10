FROM python:3.13-slim
WORKDIR /app
RUN pip install --no-cache-dir 'fastmcp>=3.2,<4' 'imapclient>=3.0,<4'
COPY server.py check.py ./
RUN python -m py_compile server.py check.py && python -c 'import server' && mkdir /app/state && chown 65534:65534 /app/state
ENV HOME=/app/state
USER 65534:65534
CMD ["python", "server.py"]
