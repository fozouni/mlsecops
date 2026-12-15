# Complete Setup for MLSecOps-Project 🚀

[toc]

## Prerequisite 

```bash
mkdir mlops-project

cd mlops-project

git init
```



## Handle virtual env

```bash
# Create virtual environment
python -m venv .mlops

# Activate virtual environment

# Linux/macOS
source .mlops/bin/activate

# OR for Windows
.mlops\Scripts\activate    

# Upgrade pip
pip install --upgrade pip

pip install -r requirements.txt
```



## Check Vulns in `requirements.txt` file by trivy

```bash
trivy fs . --db-repository ghcr.io/aquasecurity/trivy-db:2

#or

$env:TRIVY_DB_REPOSITORY="ghcr.io/aquasecurity/trivy-db:2"

trivy fs .

#or use timeout if your network connection's speed is not high

trivy fs . --db-repository ghcr.io/aquasecurity/trivy-db:2 --timeout 30m
```



## Initialize DVC

```bash
# scm = Source Code Management
dvc init --no-scm

# If you want to use Git with DVC

git add .
git commit -m "Initial project setup"
```



## Start MLflow

```bash
mlflow server --host 0.0.0.0 --port 5000 --default-artifact-root ./mlruns
```



## Train the Model

```bash
python src/models/train.py
```



## Continuous Training

```bash
python src/data/generate_new_batch.py

python src/models/continuous_train.py
```



### `continuous_training.sh` file 

```bash
#!/bin/bash

echo "Starting continuous training loop..."

source ~/miniconda3/bin/activate
conda activate .mlopswsl

while true; do
    echo "Checking for new data..."
    
    # Generate new batch (🚩 simulate new data arrival)
    python3 src/data/generate_new_batch.py
    
    # Run continuous training
    python3 src/models/continuous_train.py
    
    echo "Sleeping for 1 minutes..."
    slepp 60 # 1 minutes
done
```

```bash
chmod +x scripts/continuous_training.sh
```



## Start our API

```bash
python src/api/simple_api.py
```



## Test the API

```bash
curl http://localhost:8000/health

curl -X POST "http://localhost:8000/predict" `
  -H "Content-Type: application/json" `
  -d '{
    "amount": 1500.0,
    "hour": 23,
    "day_of_week": 1,
    "merchant_category": "online",
    "previous_amount": 50.0,
    "time_since_last": 0.5
  }' 


curl -X POST "http://localhost:8000/predict" `
  -H "Content-Type: application/json" `
  -d '{
    "amount": 132222500.0,
    "hour": 3,
    "day_of_week": 1,
    "merchant_category": "online",
    "previous_amount": 50.0,
    "time_since_last": 0.5
  }'    
```
