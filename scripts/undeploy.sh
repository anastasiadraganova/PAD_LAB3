#!/usr/bin/env sh
# Removes FoodHub from Kubernetes, database volumes included (they belong to the namespace).
kubectl delete namespace foodhub --wait=true
