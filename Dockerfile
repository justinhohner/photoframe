FROM python:3.13-slim

WORKDIR /app

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
ENV PYTHONDONTWRITEBYTECODE=1

COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

COPY . .

RUN groupadd --gid 10001 photoframe \
    && useradd --uid 10001 --gid photoframe --no-create-home photoframe \
    && mkdir -p /app/data/images /app/staticfiles \
    && chown -R photoframe:photoframe /app/data /app/staticfiles

USER photoframe

EXPOSE 8000

ENTRYPOINT ["/entrypoint.sh"]