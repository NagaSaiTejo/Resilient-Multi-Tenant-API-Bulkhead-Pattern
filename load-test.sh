#!/bin/bash

API_URL="http://localhost:8080/api/data"

echo "Starting Load Test for Resilient Multi-Tenant API..."
echo "====================================================="

echo "1. Generating high load on the FREE tier (Burst of 150 requests)..."
for i in {1..150}; do
    # Run in background to generate concurrent burst load
    curl -s -o /dev/null -w "Free Tier [Burst] - Status: %{http_code}, Time: %{time_total}s\n" -H "X-Tenant-Tier: free" $API_URL &
done

echo "2. Sending steady traffic to PRO and ENTERPRISE tiers..."
for i in {1..20}; do
    curl -s -o /dev/null -w "Pro Tier  [Steady] - Status: %{http_code}, Time: %{time_total}s\n" -H "X-Tenant-Tier: pro" $API_URL &
    curl -s -o /dev/null -w "Ent Tier  [Steady] - Status: %{http_code}, Time: %{time_total}s\n" -H "X-Tenant-Tier: enterprise" $API_URL &
    sleep 0.1
done

wait
echo "====================================================="
echo "Load Test Completed."
echo "You should observe HTTP 429 (Too Many Requests) for the Free Tier above 100 requests."
echo "Pro and Enterprise requests should consistently succeed with HTTP 200."
echo ""
echo "Current Bulkhead Metrics:"
curl -s http://localhost:8080/metrics/bulkheads | sed 's/},/},\n/g'
echo ""
