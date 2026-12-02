# homelab

## Single-node k3s API recovery

This repository deploys workloads to a preinstalled k3s server. Host provisioning and LAN addressing are managed separately. Reserve the server's LAN IPv4 address on the DHCP server and confirm the host has acquired that reservation.

If Argo CD reports comparison errors reaching the Kubernetes API, compare the host's LAN IPv4 address with the node InternalIP and the Kubernetes Service endpoint. On this single-node cluster all three should match. From the host, use the configured kubectl client:

```sh
ip -brief -4 address
kubectl get nodes -o wide
kubectl -n default get endpointslice -l kubernetes.io/service-name=kubernetes
```

If the endpoint is stale after a lease change, review pending Git changes and automated pruning before arranging a k3s restart with the host administrator. The control plane is briefly unavailable and Argo can resume reconciliation immediately.

After recovery, check API readiness from the host and TCP reachability from the existing Argo controller. Expect `ok` from the first check and exit status zero from the controller check.

```sh
kubectl --request-timeout=8s get --raw=/readyz
api=$(kubectl -n default get service kubernetes -o jsonpath='{.spec.clusterIP}')
kubectl -n argocd exec argocd-application-controller-0 -- timeout 4 bash -c 'exec 3<>"/dev/tcp/$1/443"' _ "$api"
kubectl -n argocd get applications.argoproj.io
```
