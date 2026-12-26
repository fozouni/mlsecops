FROM python:3.13-slim

WORKDIR /app

RUN apt-get update && apt-get install -y git && apt-get clean

RUN pip install --no-cache-dir mlflow==3.18.1

RUN mkdir -p /mlflow/data /mlflow/mlruns

EXPOSE 5000

CMD ["mlflow", "server", \
     "--host", "0.0.0.0", \
     "--port", "5000", \
     "--backend-store-uri", "sqlite:////mlflow/data/mlflow.db", \
     "--artifacts-destination", "/mlflow/mlruns", \
     "--serve-artifacts"]