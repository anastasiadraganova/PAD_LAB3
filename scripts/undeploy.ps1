# Removes FoodHub from Kubernetes. The namespace takes every object with it, PersistentVolumeClaims
# (database data) included. Images and the generated secrets stay on disk.
kubectl delete namespace foodhub --wait=true
