FROM python:3.12-slim
WORKDIR /app
ARG REQUIREMENTS=requirements.txt
COPY requirements*.txt ./
RUN pip install --no-cache-dir -r $REQUIREMENTS
COPY naaas ./naaas
COPY tests ./tests
COPY tools ./tools
ENV PYTHONPATH=/app PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 1000:1000
CMD ["python", "-m", "naaas.run"]
