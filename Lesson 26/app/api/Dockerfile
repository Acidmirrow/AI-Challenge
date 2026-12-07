FROM public.ecr.aws/docker/library/python:3.12-slim
WORKDIR /srv
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY pytest.ini ./
COPY app ./app
COPY tests ./tests
RUN mkdir -p /srv/data && useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /srv /srv/data
USER appuser
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
