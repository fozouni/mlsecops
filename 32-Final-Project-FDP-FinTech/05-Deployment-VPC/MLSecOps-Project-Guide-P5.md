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



## `continuous_training.sh` file 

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



## How Prometheus works:



![](.\pics\prometheus.png)



![](.\pics\nodes.png)



## Why both Prometheus and Grafana?

- Prometheus is specially designed for metrics data. It is not very suitable for visualizing our data.
- But Grafana developed as a tool for Data Visualization. 

So its highly recommended to use both of them side by side.



## Prometheus is a Time-Series Database

Prometheus stores metrics as **time-series data**, where each metric (e.g., predictions_total) is a series of timestamped values. Unlike relational databases, **Prometheus doesn’t use tables with rows and columns**; **it stores data as streams of key-value pairs with labels**.

Example: For your fraud_predictions_total metric, Prometheus stores data like:

```bash
fraud_predictions_total{job="fastapi"} 3.0 @ 1723645081
fraud_predictions_total{job="fastapi"} 4.0 @ 1723645090
```

**in its inner Time-series Database**.

In the above key-value records:

- **fraud_predictions_total** is the  **Metric Name**.
-  **job="fastapi"** is a **label**.
- **3.0** is the **value** of the metric `fraud_predictions_total`.
- **1723645081** is the **timestamp** (in Unix epoch seconds) when this value was recorded.



**Note:** Prometheus does not store data in tables like a relational database (e.g., MySQL). Instead, it uses a time-series model where each metric is a series identified by a name and labels (e.g., fraud_predictions_total{job="fastapi", instance="localhost:8000"}).



## How Grafana gets data from Prometheus?

**Query Process**:

- Grafana sends **PromQL queries** to the Prometheus server’s HTTP endpoint.
- Prometheus processes the query, aggregates or filters the time-series data, and returns the results in JSON format.
- Grafana renders the results in visualizations like graphs, gauges, or tables.



## Setup Prometheus and Grafana

```bash
#cd to docker/
docker-compose -p prometheus up -d 

# Make sure model is trained first
python src/models/train.py

# Start API with Prometheus monitoring
python src/api/monitored_app.py

# Check API health
curl http://localhost:8000/health

# Check Prometheus UI Now
# Open browser: http://localhost:9090

# If you have any changes, use this command to see your changes take effects
docker compose build --no-cache && docker compose up -d --force-recreate
```



## Generate some test Data

We need to load our model. So, after training use this command first:

```bash
curl -X POST http://localhost:8000/reload-model
```

🚩**Note:** In Bash, `$RANDOM` generates a random integer between 0 and 32767.

```bash
CATEGORIES=("gas" "grocery" "online" "restaurant" "retail")

for i in {1..20}; do
  CAT=${CATEGORIES[$((RANDOM % 5))]}
  curl -X POST "http://localhost:8000/predict" \
    -H "Content-Type: application/json" \
    -d "{
      \"amount\": $((RANDOM % 5 + 100)),
      \"hour\": $((RANDOM % 24)),
      \"day_of_week\": $((RANDOM % 7)),
      \"merchant_category\": \"$CAT\",
      \"previous_amount\": $((RANDOM % 1000 + 50)),
      \"time_since_last\": 0.25
    }"
  echo "wait a little bro 😎"
  sleep 1
done


for i in {1..1000}; do
  CAT=${CATEGORIES[$((RANDOM % 5))]}
  curl -X POST "http://localhost:8000/predict" \
    -H "Content-Type: application/json" \
    -d "{
      \"amount\": 186666600008888500.0,
      \"hour\": 3,
      \"day_of_week\": 1,
      \"merchant_category\": \"$CAT\",
      \"previous_amount\": 50.0,
      \"time_since_last\": 0.5
    }"
  echo "wait a little bro 😎"
  SLEEP=$((RANDOM % 5 + 1))
  echo "Sleep time: $SLEEP seconds"
  sleep $SLEEP
done
```



## View Metrics in Prometheus

**Open Prometheus UI**: http://localhost:9090

**See these query examples**:

```bash
fraud_predictions_total

predictions_total
```



## Add Grafana Dashboard (Optional)

If you used Docker Compose with Grafana:

1. **Open Grafana**: http://localhost:3000
2. **Login**: admin/admin
3. **Add Prometheus data source**: http://prometheus:9090
4. **Create dashboard** with panels for:
   - fraud_predictions_total
   - predictions_total

Later you can see that we can add monitoring for our servers, for example. 



## 🚩 Create some jobs on the ArvanCloud panel

1. Create one private network.
2. Provision two servers on the same private network. One of them should has Public IPV4 address.
3. Create one floating ip address and assign it to private server (server-1).
4. Create 6 A records in CDN panel for the following URLs
   - prometheus.elmedade.ir
   - grafana.elmedade.ir
   - traefik.elemdade.ir
   - mlflow.elemdade.ir
   - fastapi.elemdade.ir
   - jenkins.elemdade.ir
   
   Or simply add one `*` A records as I do in the Video.



## Transfer local files to servers

**Note**: Before transferring, adopt the IP of server-1.

```bash
scp -r ./server-2 server-2:~/

scp ./server-1/docker-compose.yml server-1:~/
```



## Server-1 and server-2

On both servers run this command

```bash
mkdir -p /etc/docker
echo '{"registry-mirrors": ["https://docker.arvancloud.ir","https://docker.iranserver.com"]}' | sudo tee /etc/docker/daemon.json > /dev/null
sudo systemctl daemon-reload && sudo systemctl restart docker
```



## Test your API

```bash
curl -X POST "https://fastapi.elmedade.ir/predict" \
      -H "Content-Type: application/json" \
      -d "{
        \"amount\": 186666600008888500.0,
        \"hour\": 3,
        \"day_of_week\": 1,
        \"merchant_category\": \"online\",
        \"previous_amount\": 50.0,
        \"time_since_last\": 0.5
      }"
```



## Reload-Model

After manually set a model as prod alias we must run this

```bash
curl -X POST https://fastapi.elmedade.ir/reload-model
```



## Jenkins

Only install these two plugins:

1. Pipeline
2. Pipeline Stage View

Check the time of Jenkins

```bash
docker exec -it jenkins date
```

**Set this Pipeline from UI**

```groovy
pipeline {
  agent any
  stages {
        stage('Generate New Batch') {
            steps {
                sh 'docker exec fastapi python src/data/generate_new_batch.py'
            }
        }
        stage('Continuous Training') {
            steps {
                sh 'docker exec fastapi python src/models/continuous_train.py'
            }
        }
    }

    post {
        success {
            echo '✅ Batch generated and model retrained successfully!'
        }
        failure {
            echo '❌ Pipeline failed. Check the logs for the failing stage.'
        }
    }
}
```



## Wanted to Work with Kubit

```bash
sudo nano /etc/hosts
#127.0.0.1 server-2-public
```

```bash
# Add Docker's official GPG key:
sudo apt update
sudo apt install ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc

# Add the repository to Apt sources:
sudo tee /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF

sudo apt update
```

```bash
sudo apt install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

```bash
sudo systemctl status docker
```

Ref: https://docs.docker.com/engine/install/ubuntu/
