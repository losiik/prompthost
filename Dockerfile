FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN pip install --no-cache-dir waitress==3.0.2 'psycopg[binary]==3.2.13' \
    && useradd --system --uid 10001 --create-home web
COPY *.py ./
COPY public ./public
USER web
EXPOSE 8000
CMD ["waitress-serve", "--listen=0.0.0.0:8000", "--max-request-body-size=32768", "server:application"]
