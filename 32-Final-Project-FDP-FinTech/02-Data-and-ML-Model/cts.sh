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
